"""Research belongs to the specialist; main supplies the complete known task."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from availability.contracts import Task
from availability.presentation import compose_response,grouped_options
from availability.subagent import Agent
from personal_agent.agent import ResearchDecision
from personal_agent.research_ownership import ownership
from test_agent import ScriptedModel
from test_availability import service_for,H
from dining_test_helpers import submit_agent


def call(name,args):
    return AIMessage(content='',tool_calls=[{'name':name,'args':args,'id':name,'type':'tool_call'}])


@pytest.mark.parametrize('domain,known',[
    ('dining',{'location':'Dublin'}),
    ('dining',{'location':'Dublin','date':'2099-12-21','party_size':4,'preferred_time':'19:00'}),
    ('hotels',{'destination':'Kyoto','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1}),
    ('hotels',{}),
])
async def test_research_preserves_known_fields_but_never_demands_missing_reservation_fields(tmp_path,monkeypatch,domain,known):
    source='https://venue.example/details';search=AsyncMock(return_value={
        'status':'completed','answer':'A sourced recommendation.',
        'sources':[{'url':source}], 'candidates':[{'name':'Recommended Place','description':'A sourced recommendation.','source_urls':[source]}]})
    company=AsyncMock(side_effect=AssertionError('Research cannot check inventory'))
    monkeypatch.setattr('availability.research.search',search)
    monkeypatch.setattr('availability.subagent.call_company',company)
    model=ScriptedModel(responses=[call('web_search',{'query_index':0}),AIMessage(content='Done')])
    task=Task(request_id='research-only-task',user_id='fixture',session_id='chat',source_message_id=1,
        prompt='Recommend suitable options.',queries=[{'domain':domain,'criteria':known,
            'research_only':True,'research_goal':'Recommend suitable options for the supplied request.'}])
    response=await Agent('dining' if domain=='dining' else 'travel',tmp_path,model,InMemorySaver(),research_client=object()).query(task)
    result=response['results'][0]
    assert result['status']=='researched' and result['criteria']==known
    assert 'missing_fields' not in result and 'available' not in result
    company.assert_not_called();search.assert_awaited_once()
    assert all(search.call_args.args[2][k]==v for k,v in known.items())
    assert search.call_args.args[2]['_research_goal']==task.queries[0].research_goal
    assert grouped_options(response['results'])==''
    rendered=compose_response('Done','',[response])
    assert rendered.count('A sourced recommendation.')==1 and 'provide' not in rendered.lower()


@pytest.mark.parametrize('domain,role',[('dining','dining'),('hotels','travel')])
async def test_main_delegates_domain_research_without_its_own_web_search(database,users,domain,role):
    query={'domain':domain,'criteria':{'location':'Dublin'} if domain=='dining' else {'destination':'Dublin'},
        'research_only':True,'research_goal':'Find suitable options in Dublin.'}
    service=service_for(database,[call('delegate_'+role,{'queries':[query]}),AIMessage(content='Done')])
    decision=ResearchDecision(requires_research=True,recommendation_domain='dining' if role=='dining' else 'travel',
        specialist_research=[{'domain':domain,'goal':'Find suitable options in Dublin.'}],availability_domains=[])
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    sent=[]
    async def delegate(user,run,queries,*args,**kwargs):
        sent.extend(queries)
        result={'results':[{**query,'status':'researched','research_only':True}],
            'response_sections':[{'kind':'domain_research','title':'Recommendations','body':'Sourced options.',
                'sources':[{'url':'https://venue.example'}]}]}
        database.event(run,'availability_result',result)
        return result
    service.availability.delegate=delegate
    service.engine.client.responses.create=AsyncMock(side_effect=AssertionError('Main must not repeat domain research'))
    from model_analysis_helpers import model_prediction
    service.engine.model.analysis_factory=lambda current:model_prediction(current['id'],current['content'],
        action='planning_or_reasoning',topics=['Dining' if domain=='dining' else 'Travel'],intents=['recommend'],complexity='high')
    try:
        uid=users[0]['id'];await submit_agent(service,uid,database.new_session(uid),'Recommend '+domain+' in Dublin.')
        assert sent[0]['research_only'] and sent[0]['research_goal']=='Find suitable options in Dublin.'
        assert sent[0]['criteria']==query['criteria']
        service.engine.client.responses.create.assert_not_called()
        assert 'web_search' not in service.engine.model.offered
    finally:
        await service.close();await service.engine.client.close()


def test_mixed_request_assigns_each_research_topic_once():
    d=ResearchDecision(requires_research=True,specialist_research=[
        {'domain':'hotels','goal':'Research hotels in Kyoto.'},
        {'domain':'dining','goal':'Research Kyoto restaurants.'}],
        main_research_topics=['Research Kyoto museums and shopping.'],availability_domains=['hotels'])
    goals,main,inventory=ownership(d)
    assert set(goals)=={'hotels','dining'}
    assert main==['Research Kyoto museums and shopping.'] and inventory=={'hotels'}


def test_specialist_research_is_not_repeated_by_main_final_list():
    groups=[{'results':[{'domain':'dining','criteria':{},'status':'researched','research_only':True}],
        'research':[{'candidates':[{'name':'Garden Table'}]}],
        'response_sections':[{'kind':'domain_research','domain':'dining','title':'Restaurants',
            'items':[{'name':'Garden Table','description':'A sourced recommendation.','source_urls':['https://restaurant.example']}],
            'body':'Garden Table is a sourced recommendation.','sources':[{'url':'https://restaurant.example'}]}]}]
    result=compose_response('- Garden Table is a good choice.','',groups)
    assert result.count('Garden Table')==1


async def test_mixed_request_main_search_is_scoped_to_other_topics_and_reused(database,users):
    query={'domain':'hotels','criteria':{'destination':'Kyoto'},'research_only':True,'research_goal':'Find Kyoto hotels.'}
    request=call('web_search',{'query':'Research Kyoto museums.','official_domains':['museum.example']})
    # A model retry with a different query cannot restart the same assigned research.
    again=call('web_search',{'query':'Research Kyoto museums.','official_domains':['museum.example']})
    service=service_for(database,[request,again,call('delegate_travel',{'queries':[query]}),AIMessage(content='Done')])
    decision=ResearchDecision(requires_research=True,specialist_research=[{'domain':'hotels','goal':'Find Kyoto hotels.'}],
        main_research_topics=['Research Kyoto museums.'],availability_domains=[])
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    source='https://museum.example/details'
    web=SimpleNamespace(output_text='A sourced museum.',output=[SimpleNamespace(type='message',content=[
        SimpleNamespace(annotations=[SimpleNamespace(type='url_citation',url=source,title='Museum')])])])
    service.engine.client.responses.create=AsyncMock(return_value=web)
    async def delegate(user,run,queries,*args,**kwargs):
        assert queries[0]['research_only']
        result={'results':[{**query,'status':'researched','research_only':True}]}
        database.event(run,'availability_result',result);return result
    service.availability.delegate=delegate
    try:
        uid=users[0]['id'];await submit_agent(service,uid,database.new_session(uid),'Find Kyoto hotels and museums.')
        service.engine.client.responses.create.assert_awaited_once()
        actual=service.engine.client.responses.create.call_args.kwargs['input']
        assert 'Research Kyoto museums.' in actual and 'HOTEL_DISCOVERY' not in actual and 'REPEATED_HOTEL' not in actual
        assert database.one('SELECT searches FROM run_usage')['searches']==1
    finally:
        await service.close();await service.engine.client.close()


async def test_gateway_research_only_payload_keeps_resolved_date_and_party_size(database,users):
    import time
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'user','Recommend restaurants in Dublin on December 21, 2099 for four people at 7pm.')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('known-dining-details',?,?,'running',?)",(uid,sid,time.time()))
    service=service_for(database,[AIMessage(content='Hi')])
    try:
        q={'domain':'dining','research_only':True,'research_goal':'Recommend Dublin restaurants.',
            'criteria':{'location':'Dublin','date':'2099-12-21','party_size':4,'preferred_time':'19:00'}}
        task=service.availability.envelope(uid,'known-dining-details',[q],'dining')
        assert task.queries[0].research_only
        assert task.queries[0].criteria==q['criteria']
        assert not task.task_brief['unknown_fields']
    finally:
        await service.close();await service.engine.client.close()


async def test_gateway_calls_travel_then_dining_with_first_hotel_and_separate_audit(database,users,tmp_path,monkeypatch):
    from test_session_memory_inspection import seed
    from test_response_completeness import dining_candidate
    from personal_agent.thread_ids import main_thread_id
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    service=service_for(database,[AIMessage(content='Hi')]);calls=[];research=[];inventory=[]
    hotel={'name':'First Hotel','stars':5,'source_urls':['https://hotel.example'],
        'evidence_quote':'First Hotel','connections':[],'route_verified':False}
    dining=dining_candidate('Garden Table');dining['proximity_evidence']='Garden Table is near First Hotel.'
    async def search(client,domain,*args,**kwargs):
        research.append(domain);item=hotel if domain=='hotels' else dining
        return {'status':'completed','answer':item['evidence_quote'],'sources':[{'url':item['source_urls'][0]}],'candidates':[item]}
    async def company(security,domain,tool,args):
        inventory.append(domain)
        return {'domain':domain,'query_id':args['query_id'],'criteria':args['criteria'],'status':'completed',
            'available':True,'options':[{'name':'First Hotel'}],'provenance':'Company hotels'}
    monkeypatch.setattr('availability.research.search',search);monkeypatch.setattr('availability.subagent.call_company',company)
    async def api(role,path,user,body):
        calls.append((role,body))
        model=ScriptedModel(responses=([call('web_search',{'query_index':0}),call('search_hotels',{'query_index':0})] if role=='travel' else [call('research_nearby_dining',{})]))
        return await Agent(role,tmp_path,model,InMemorySaver(),research_client=object()).query(Task.model_validate(body))
    service.availability.api=api
    task=Task(request_id='hotel-dining-owner-test',user_id=uid,session_id=sid,source_message_id=mid,
        parent_run_id=run,parent_thread_id=main_thread_id(uid,sid,run),
        prompt='Find hotels and nearby dining.',queries=[{'domain':'hotels','criteria':H,'research':True}],
        task_brief={'hotel_dining':{'query_index':0,'placement':'nearby','source':{'message_id':mid,'quote':'nearby dining'}}})
    try:
        response=await service.availability.check(task)
        assert [role for role,_ in calls]==['travel','dining'] and inventory==['hotels']
        assert set(research)=={'hotels','dining'} and research.count('dining')==1
        child=calls[1][1]
        assert child['related_hotel']['anchor']['name']=='First Hotel'
        assert child['parent_run_id']==run and child['parent_thread_id']==task.parent_thread_id
        assert child['queries'][0]['research_only']
        assert response['response_sections'][0]['items'][0]['name']=='Garden Table'
        audit=service.availability.store.rows('SELECT role,execution FROM subagent_calls ORDER BY started')
        assert [r['role'] for r in audit]==['travel','dining']
        assert all(json.loads(r['execution'])['memory_trace']['parent_run_id']==run for r in audit)
    finally:
        await service.close();await service.engine.client.close()
