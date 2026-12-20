"""Successful inventory must not erase other parts of the user's request."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from availability.contracts import Task
from availability.hotel_dining import complete
from availability.presentation import compose_response
from availability.research import extract
from availability.task_brief import build,wire
from personal_agent.agent import ResearchDecision
from dining_test_helpers import agent_service,submit_agent
from test_conversation_task_brief import BriefModel,message


@pytest.mark.parametrize('user_index,status',[(0,'completed'),(5,'completed'),(-1,'completed'),(0,'error')])
async def test_chat_preserves_other_requested_parts_and_dining_with_successful_hotel_checks(database,users,user_index,status):
    query={'domain':'hotels','criteria':{'destination':'Dublin','check_in':'2099-12-21',
        'check_out':'2099-12-30','guests':2,'rooms':1,'stars':5}}
    narrative='For your museum question, the gallery district is a separate sightseeing option.'
    service=agent_service(database,[AIMessage(content='',tool_calls=[{'name':'delegate_travel',
        'args':{'queries':[query]},'id':'hotels','type':'tool_call'}]),AIMessage(content=narrative)])
    service.engine.composition_model=SimpleNamespace(with_structured_output=lambda *a,**k:
        SimpleNamespace(ainvoke=AsyncMock(return_value={'parts':[{'block':0,'quote':narrative}]})))
    decision=ResearchDecision(requires_research=False,travel_availability=True,dining_availability=True,
        hotel_nearby_dining=True,travel_intent='check_availability',recommendation_domain='travel')
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:
        SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    source={'url':'https://restaurant.example/garden','title':'Garden Table'}
    async def delegate(user,run,*args,**kwargs):
        result={'results':[{**query,'status':status,'available':status=='completed','options':[
            {'name':'Harbor Hotel','check_in':'2099-12-21','check_out':'2099-12-30','stars':5,'room_type':'Suite'}
        ] if status=='completed' else []}], 'response_sections':[{'kind':'hotel_dining',
            'title':'Dining around Harbor Hotel','status':'completed','anchor':{'name':'Harbor Hotel'},
            'sources':[source],'items':[{'name':'Garden Table','placement':'nearby',
                'description':'An off-property restaurant in the hotel neighborhood.', 'source_urls':[source['url']]}]}]}
        database.event(run,'sources',[source]);database.event(run,'availability_result',result)
        return result
    service.availability.delegate=delegate
    try:
        uid=users[user_index]['id']
        result=await submit_agent(service,uid,database.new_session(uid),
            'Find five-star hotels in Dublin for two guests in one room December 21–30, 2099. '
            'Show dining around the first hotel and suggest a museum area.')
        assert narrative in result['reply']
        assert 'Garden Table' in result['reply'] and 'Off-property' in result['reply']
        assert 'table availability has not been checked' in result['reply']
        assert ('| Hotel |' in result['reply'])==(status=='completed')
        assert 'delegate_dining' not in service.engine.model.offered
    finally:
        await service.close();await service.engine.client.close()


@pytest.mark.parametrize('topic',['flights','dining','hotels'])
def test_successful_checks_preserve_requested_explanations_for_every_domain(topic):
    answer='Accessibility: step-free access was requested. Comparison: the quieter option better matches your needs.'
    assert answer in compose_response(answer,'Checked '+topic+' results.',[{'results':[{'domain':topic,'status':'completed'}]}])
    # An already rendered table is not duplicated.
    assert compose_response(answer+'\n\nChecked '+topic+' results.','Checked '+topic+' results.',[]).count('Checked '+topic+' results.')==1


def dining_candidate(name,placement='nearby',url='https://restaurant.example/garden'):
    quote=name+' is an off-property restaurant near Harbor Hotel.'
    return {'name':name,'placement':placement,'description':'Restaurant near the hotel.',
        'proximity_evidence':quote,'evidence_quote':quote,'source_urls':[url],
        'stars':None,'connections':[],'route_verified':False}


def hotel_task(placement='nearby',city='Dublin'):
    return Task(request_id='hotel-dining-request',user_id='fixture-user',session_id='fixture-session',source_message_id=1,
        prompt='Find hotels and restaurants around the first hotel.',
        task_brief={'hotel_dining':{'query_index':0,'placement':placement,
            'source':{'message_id':1,'quote':'restaurants around the first hotel'}}},
        queries=[{'domain':'hotels','criteria':{'destination':city}}])


@pytest.mark.parametrize('city',['Dublin','Kyoto','Lisbon'])
async def test_dining_is_anchored_to_first_returned_hotel_not_old_or_unavailable_candidate(monkeypatch,city):
    task=hotel_task(city=city)
    response={'results':[{'domain':'hotels','status':'completed','available':True,
        'options':[{'name':'Harbor Hotel','description':'Hotel in the harbor neighborhood.'},{'name':'Second Hotel'}]}],
        'research':[{'query_index':0,'candidates':[{'name':'Old Unavailable Hotel'}]}]}
    candidate=dining_candidate('Garden Table')
    search=AsyncMock(return_value={'status':'completed','sources':[{'url':candidate['source_urls'][0]}],
        'candidates':[candidate,dining_candidate('Hotel Lobby','onsite')]})
    monkeypatch.setattr('availability.research.search',search)
    await complete(object(),task,response)
    criteria=search.call_args.args[2]
    assert criteria['_hotel_anchor']['name']=='Harbor Hotel' and criteria['location']==city
    assert criteria['_placement']=='nearby' and 'date' not in criteria and 'party_size' not in criteria
    section=response['response_sections'][0]
    assert [i['name'] for i in section['items']]==['Garden Table']
    assert section['anchor']['name']=='Harbor Hotel'


async def test_no_verified_off_property_restaurants_is_an_explicit_gap_not_lobby_substitution(monkeypatch):
    response={'results':[{'available':True,'options':[{'name':'Harbor Hotel'}]}]}
    onsite=dining_candidate('Hotel Lobby','onsite')
    monkeypatch.setattr('availability.research.search',AsyncMock(return_value={
        'sources':[{'url':onsite['source_urls'][0]}],'candidates':[onsite]}))
    await complete(object(),hotel_task(),response)
    section=response['response_sections'][0]
    assert section['status']=='error' and not section['items']
    text=compose_response('Here are your hotels.','Hotel table',[response])
    assert 'could not verify' in text and 'Hotel Lobby' not in text


async def test_no_related_request_does_not_trigger_extra_research(monkeypatch):
    search=AsyncMock();monkeypatch.setattr('availability.research.search',search)
    task=hotel_task();task.task_brief={};response={'results':[]}
    await complete(object(),task,response)
    search.assert_not_called()


async def test_hotel_dining_recommendations_cannot_turn_into_unrequested_restaurant_checks(database,users):
    from test_availability import service_for
    from test_session_memory_inspection import seed
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    database.execute("UPDATE runs SET status='running' WHERE id=?",(run,))
    database.event(run,'availability_result',{'results':[],'response_sections':[
        {'kind':'hotel_dining','reservation_check_requested':False,'status':'completed','items':[]}]})
    service=service_for(database,[AIMessage(content='Hi')]);service.availability.check=AsyncMock()
    try:
        result=await service.availability.delegate(uid,run,[{'domain':'dining','criteria':{'date':'2099-12-21'}}],'dining')
        assert result['status']=='recommendations_handled'
        service.availability.check.assert_not_called()
        assert not service.availability.store.rows('SELECT * FROM subagent_calls')
    finally:
        await service.close();await service.engine.client.close()


async def test_nearby_extraction_requires_quoted_proximity_citations_and_off_property_placement():
    good=dining_candidate('Garden Table');onsite=dining_candidate('Lobby','onsite')
    ungrounded={**dining_candidate('Far Away'),'proximity_evidence':'Invented walking distance',
        'evidence_quote':'Far Away is a restaurant in another city.'}
    uncited=dining_candidate('No Source',url='https://unverified.example')
    data={'candidates':[good,onsite,ungrounded,uncited]}
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=SimpleNamespace(output_text=json.dumps(data)))))
    answer='\n'.join(i['evidence_quote'] for i in data['candidates'])
    result=await extract(client,'dining',answer,[{'url':good['source_urls'][0]}],
        {'_hotel_anchor':{'name':'Harbor Hotel'},'_placement':'nearby'})
    assert [r['name'] for r in result]==['Garden Table']


async def test_research_instructions_search_the_hotel_neighborhood_without_restricting_to_hotel_domain():
    from availability.research import search
    candidate=dining_candidate('Garden Table');quote=candidate['evidence_quote'];url=candidate['source_urls'][0]
    direct={k:v for k,v in candidate.items() if k not in {'stars','connections','route_verified','evidence_quote','proximity_evidence'}}
    direct['description']='Nearby dining.'
    direct['description']=quote+' Nearby dining. [Source]('+url+')'
    web=SimpleNamespace(output_text=json.dumps({'candidates':[direct]}),output=[SimpleNamespace(type='message',content=[
        SimpleNamespace(annotations=[SimpleNamespace(type='url_citation',url=url,title='Garden Table')])])])
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=web)))
    result=await search(client,'dining',{'location':'Dublin','_hotel_anchor':{'name':'Harbor Hotel'},'_placement':'nearby'})
    args=client.responses.create.call_args_list[0].kwargs
    assert 'OUTSIDE the hotel' in args['input'] and 'Harbor Hotel' in args['input']
    assert 'filters' not in args['tools'][0]
    assert [c['name'] for c in result['candidates']]==['Garden Table']


async def test_travel_returns_exact_hotel_handoff_without_doing_dining_research(tmp_path,monkeypatch):
    from availability.subagent import Agent
    from langgraph.checkpoint.memory import InMemorySaver
    from test_agent import ScriptedModel
    task=hotel_task();task.queries[0].criteria.update(check_in='2099-12-21',check_out='2099-12-30',guests=2,rooms=1)
    hotel={'name':'Harbor Hotel','stars':5,'source_urls':['https://hotel.example'],
        'evidence_quote':'Harbor Hotel','connections':[],'route_verified':False}
    restaurant=dining_candidate('Garden Table')
    searched=[]
    async def search(client,domain,*args,**kwargs):
        searched.append(domain)
        item=hotel if domain=='hotels' else restaurant
        return {'status':'completed','answer':item['evidence_quote'],'sources':[{'url':item['source_urls'][0]}],'candidates':[item]}
    inventory=[]
    async def company(security,domain,tool,args):
        inventory.append(domain)
        return {'domain':domain,'query_id':args['query_id'],'criteria':args['criteria'],'status':'completed',
            'available':True,'options':[{'name':'Harbor Hotel'}],'provenance':'Company hotels'}
    monkeypatch.setattr('availability.research.search',search)
    monkeypatch.setattr('availability.subagent.call_company',company)
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'web_search','args':{'query_index':0},'id':'research','type':'tool_call'}]),AIMessage(content='',tool_calls=[{'name':'search_hotels','args':{'query_index':0},'id':'inventory','type':'tool_call'}]),AIMessage(content='Done')])
    response=await Agent('travel',tmp_path,model,InMemorySaver(),research_client=object()).query(task)
    assert response['results'][0]['available'] and inventory==['hotels']
    assert response['dining_handoff']['anchor']['name']=='Harbor Hotel'
    assert 'dining' not in searched and not response.get('response_sections')


async def test_gateway_retains_secondary_sections_when_splitting_specialist_domains(database,users):
    from availability.contracts import digest,criteria
    from test_availability import service_for,D,H
    service=service_for(database,[AIMessage(content='Hi')]);gateway=service.availability
    task=Task.model_validate({**hotel_task().model_dump(),'queries':[{'domain':'dining','criteria':D},{'domain':'hotels','criteria':H}]})
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Check hotels and dining.')
    task=task.model_copy(update={'user_id':uid,'session_id':sid,'source_message_id':mid})
    task.task_brief['hotel_dining']['query_index']=1
    seen=[]
    async def api(role,path,user,body=None):
        scoped=Task.model_validate(body);seen.append(scoped)
        results=[]
        for q in scoped.queries:
            c,_=criteria(q.domain,q.criteria)
            qid='av-'+digest([scoped.user_id,scoped.session_id,scoped.request_id,q.domain,c])[:40]
            results.append({'domain':q.domain,'criteria':c,'query_id':qid,'status':'completed','available':True,'options':[]})
        return {'request_id':scoped.request_id,'results':results,
            'response_sections':[{'kind':'hotel_dining','title':'Dining around Harbor Hotel'}] if role=='travel' else []}
    gateway.api=api
    try:
        result=await gateway.check(task)
        assert len(result['results'])==2 and len(result['response_sections'])==1
        assert next(s for s in seen if s.queries[0].domain=='hotels').task_brief['hotel_dining'] is None
        assert task.task_brief['hotel_dining']['query_index']==1 # Main retains the dependency.
        assert next(s for s in seen if s.queries[0].domain=='dining').task_brief['hotel_dining'] is None
    finally:
        await service.close();await service.engine.client.close()


def test_preserve_other_requested_parts_while_rejecting_invented_inventory_promises_and_prices():
    groups=[{'results':[{'domain':'hotels','criteria':{},'status':'completed','available':True,
        'options':[{'name':'Harbor Hotel','room_type':'Deluxe room','nightly_rate':350}]}]}]
    answer='Guaranteed Presidential Suite at $1! Dining: Garden Table is nearby.\nMuseum area: the gallery district.\nHarbor Hotel costs $99 per night.'
    result=compose_response(answer,'Harbor Hotel — Deluxe room',groups)
    assert 'Presidential' not in result and '$1' not in result and '$99' not in result
    assert 'Garden Table' in result and 'gallery district' in result
    grounded='Harbor Hotel has a checked nightly rate of $350. Your budget is $500 per night. Availability is not guaranteed.'
    assert grounded in compose_response(grounded,'Harbor Hotel — Deluxe room',groups)
    other_parts='You spent $950 on hotels last month. Budget: up to $500 per night. Estimated transfers cost $40.'
    assert other_parts in compose_response(other_parts,'Harbor Hotel — Deluxe room',groups)


async def test_brief_preserves_explicit_nearby_request_and_rejects_invented_source(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    text='Find hotels in Kyoto and show dining around the first hotel you recommend.'
    mid=message(database,uid,sid,text)
    decision={'purpose':'Hotels with nearby dining.','hotel_dining':{'query_index':0,'placement':'nearby',
        'source':{'message_id':mid,'quote':'show dining around the first hotel you recommend.'}}}
    current=database.one('SELECT * FROM messages WHERE id=?',(mid,))
    brief=await build(database,uid,sid,current,[{'domain':'hotels','criteria':{}}],'travel',BriefModel(decision))
    assert wire(brief,[hotel_task().queries[0]])['hotel_dining']['placement']=='nearby'
    decision['hotel_dining']['source']['quote']='Something the user never requested.'
    brief=await build(database,uid,sid,current,[{'domain':'hotels','criteria':{}}],'travel',BriefModel(decision))
    assert brief['hotel_dining'] is None
