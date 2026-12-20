"""Mixed-topic main turns must still deliver domain-scoped instructions/memory."""
import json,time
from unittest.mock import AsyncMock

import fakeredis
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from availability.contracts import Task,Query
from availability.delegation import focus
from availability.subagent import Agent
from personal_agent.harness_memory import HarnessCache,HarnessMemory
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.versions import register
from personal_agent.memory_client import MemoryGateway
from test_active_context import Router
from test_agent import ScriptedModel
from test_availability import service_for,H
from test_versioned_memory import broad,payload,publish,route


def travel_route(request):
    return {'context_ref':None,'topic':'Travel','scope':'topic','scope_kind':'topic','label':'Travel',
        'intent':'Hotel research','attributes':[],'memory_needs':['Travel preferences'],
        'source_message_ids':[request['current_message']['id']],'standalone':True,'confidence':1.,'reason':'Hotels.'}


async def prepared(db,user):
    kernel=KnowledgeService(db,context_model=Router(travel_route))
    gateway=MemoryGateway(db,url='');gateway.kernel=kernel
    harness=HarnessMemory(db,gateway,HarnessCache(db,fakeredis.FakeRedis()))
    dining=broad(db,user);travel=broad(db,user,'Travel')
    food={**payload('Indian cuisine and quiet restaurants.'),'notes':[{'id':'food-note',
        'text':'User prefers Indian cuisine and quiet restaurants.','kind':'preference',
        'memory_key':'preference.dining.cuisine','session_id':None,'scope':'durable'},
        {'id':'dietary-note','text':'User avoids shellfish.','kind':'preference',
        'memory_key':'preference.global.dietary','session_id':None,'scope':'durable'}]}
    publish(db,user,{dining['id']:food,travel['id']:payload('Travel preferences only.')})
    session=db.new_session(user)
    message,resolution=await route(kernel,user,session,'Find New York hotels, then dining around the first hotel.')
    await harness.resolve(user,session,message)
    assert resolution['topic']=='Travel' and not resolution.get('supporting_contexts')
    return harness,session,message,dining['id'],travel['id']


@pytest.mark.parametrize('user_index',[0,7,-1])
async def test_dining_gets_its_broad_preferences_even_when_main_routed_only_travel(database,users,user_index):
    user=users[user_index]['id'];h,sid,mid,dining,travel=await prepared(database,user)
    q=[Query(domain='dining',research_only=True,criteria={'location':'New York'})]
    result=await h.prepare_delegation(user,sid,mid,'dining',q)
    assert [r['context_id'] for r in result['contexts']]==[dining]
    assert result['payload']['notes'][0]['id']=='food-note'
    assert travel not in json.dumps(result) and result['selection']['policy']=='specialist_task_v1'
    assert result['head_version']==1 and result['contexts'][0]['version']==1
    assert 'watermarks' in result['contexts'][0] and result['next_check_at']>time.time()


def entity(db,user,name,city,mid):
    state={'topic':'Dining','scope':'specific','scope_kind':'entity','label':name,'focus_entities':[name],
        'entity_identities':[{'name':name,'qualifiers':[{'kind':'location','key':'city','value':city,
            'source_message':mid,'quote':city}]}]}
    with db.connect() as c:return register(c,user,state,name+' '+city)


async def test_named_entity_facts_do_not_borrow_user_preferences_or_other_city(database,users):
    user=users[0]['id'];h,sid,mid,dining,travel=await prepared(database,user)
    phoenix=entity(database,user,'Nadu','Phoenix',mid);chicago=entity(database,user,'Nadu','Chicago',mid)
    ids,_=h.delegation_contexts(user,sid,mid,'dining',[Query(domain='dining',research_only=True,
        criteria={'venue':'Nadu','location':'Phoenix'})])
    assert ids==[phoenix['id']] and dining not in ids and chicago['id'] not in ids
    for criteria in ({'venue':'Nadu'},{'venue':'Nadu','location':'London'}):
        ids,why=h.delegation_contexts(user,sid,mid,'dining',[Query(domain='dining',research_only=True,criteria=criteria)])
        assert ids==[] and why['unmatched_or_ambiguous_entities']==['Nadu']
    # Actual table checks also need the user's general constraints, in a
    # separately labelled context; they do not become entity facts.
    ids,_=h.delegation_contexts(user,sid,mid,'dining',[Query(domain='dining',criteria={'venue':'Nadu','location':'Phoenix'})])
    assert set(ids)=={phoenix['id'],dining}
    foreign=users[1]['id'];other=broad(database,foreign)
    ids,_=h.delegation_contexts(user,sid,mid,'dining',[Query(domain='dining',research_only=True,criteria={})])
    assert other['id'] not in ids
    # An unresolved named subject must not turn into a broad profile merely
    # because the query assembler failed to carry its venue parameter.
    database.execute('UPDATE memory_session_context_turns SET resolution_json=? WHERE message_id=?',
        (json.dumps({'topic':'Dining','scope':'specific','scope_kind':'entity','focus_entities':['Unknown Venue'],
            'routing_status':'isolated'}),mid))
    ids,_=h.delegation_contexts(user,sid,mid,'dining',[Query(domain='dining',research_only=True,criteria={'location':'Phoenix'})])
    assert ids==[]


async def test_task_memory_uses_refresh_hint_and_cannot_select_another_users_context(database,users):
    user=users[0]['id'];h,sid,mid,dining,travel=await prepared(database,user)
    newer={**payload('Updated Dining summary.'),'notes':[{'id':'new-dining-note','text':'User prefers quiet Indian dining.',
        'kind':'preference','memory_key':'preference.dining.cuisine','session_id':None,'scope':'durable'}]}
    publish(database,user,{dining:newer})
    cached=h.cache.get(user,'long_term_context');cached['next_check_at']=time.time()-1
    h.cache.put(user,'long_term_context',cached)
    h.gateway.acall=AsyncMock(wraps=h.gateway.acall)
    bundle=await h.prepare_delegation(user,sid,mid,'dining',[Query(domain='dining',research_only=True,criteria={})])
    assert bundle['contexts'][0]['version']==2 and bundle['head_version']==2
    assert bundle['payload']['notes'][0]['id']=='new-dining-note'
    h.gateway.acall.assert_awaited_once()
    assert h.gateway.acall.call_args.args[0]=='memory_view'
    with pytest.raises(LookupError):
        await h.prepare_delegation(users[1]['id'],sid,mid,'dining',[Query(domain='dining',research_only=True,criteria={})])


def test_focus_drops_original_prompt_other_domain_requests_and_full_source_quotes():
    original='Find five-star hotels in New York for two people, then restaurants around the first hotel.'
    task=Task(request_id='focused-task',user_id='owner',session_id='chat',source_message_id=1,
        prompt=original,queries=[{'domain':'hotels','criteria':H,'research_goal':original}],
        task_brief={'role_prompt':'Find suitable hotels and verify the supplied stay.',
            'field_evidence':[{'query_index':0,'field':'guests','sources':[{'message_id':1,'quote':original}]}],
            'requirements':[{'domains':['dining'],'sources':[{'message_id':1,'quote':'restaurants around the first hotel'}]},
                {'domains':['hotels'],'sources':[{'message_id':1,'quote':'quiet rooms'}]}],
            'hotel_dining':{'query_index':0,'placement':'nearby','source':{'message_id':1,'quote':'restaurants around the first hotel'}}})
    sent=focus(task,'travel');wire=json.dumps(sent.model_dump())
    assert original not in wire and 'restaurants around the first hotel' not in wire
    assert 'quiet rooms' in wire and sent.queries[0].criteria==H
    assert sent.queries[0].research_goal=='' and sent.task_brief['hotel_dining'] is None
    assert sent.task_brief['field_evidence'][0]['source_message_ids']==[1]
    assert original==task.prompt # Main's original audit is not rewritten.


@pytest.mark.parametrize('memory_unavailable',[False,True])
async def test_hotel_dependency_delivers_dining_preferences_to_actual_dining_research(database,users,tmp_path,monkeypatch,memory_unavailable):
    user=users[0]['id'];h,sid,mid,dining,travel=await prepared(database,user)
    service=service_for(database,[AIMessage(content='Hi')]);service.availability.harness_memory=h
    original_prepare=h.prepare_delegation
    async def prepare(user,session,message,role,queries):
        if memory_unavailable and role=='dining':raise ConnectionError('Memory service unavailable')
        return await original_prepare(user,session,message,role,queries)
    h.prepare_delegation=prepare
    seen=[];search_inputs=[]
    from test_response_completeness import dining_candidate
    candidate=dining_candidate('Garden Table');candidate['proximity_evidence']='Garden Table is near Harbor Hotel.'
    async def research(client,domain,c,*args,**kwargs):
        search_inputs.append((domain,c,kwargs))
        return {'status':'completed','sources':[{'url':candidate['source_urls'][0]}],'candidates':[candidate]}
    monkeypatch.setattr('availability.research.search',research)
    async def api(role,path,uid,body):
        sent=Task.model_validate(body);seen.append(sent)
        if role=='travel':
            from availability.contracts import digest
            c=sent.queries[0].criteria
            return {'request_id':sent.request_id,'results':[{'query_id':'av-'+digest([uid,sid,sent.request_id,'hotels',c])[:40],
                'domain':'hotels','criteria':c,'status':'completed','available':True,'options':[{'name':'Harbor Hotel'}]}]}
        assert role=='dining'
        return await Agent(role,tmp_path,ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'research_nearby_dining','args':{},'id':'nearby'}])]),InMemorySaver(),research_client=object()).query(sent)
    service.availability.api=api
    task=Task(request_id='targeted-memory-handoff',user_id=user,session_id=sid,source_message_id=mid,
        prompt='Find hotels and restaurants.',queries=[{'domain':'hotels','criteria':H}],
        task_brief={'role_prompt':'Research hotel options and verify the stay.',
            'hotel_dining':{'query_index':0,'placement':'nearby','source':{'message_id':mid,'quote':'dining around the first hotel'}}})
    try:
        result=await service.availability.check(task)
        if memory_unavailable:
            assert len(seen)==1 and result['results'][0]['available']
            assert result['results'][1]['status']=='error' and not search_inputs
            assert 'memory could not be loaded' in result['response_sections'][0]['message']
            return
        assert len(seen)==2
        assert 'restaurant' not in seen[0].prompt.lower() and 'dining around' not in json.dumps(seen[0].model_dump())
        child=seen[1]
        assert child.related_hotel['anchor']['name']=='Harbor Hotel'
        assert 'check_in' not in child.model_dump_json() and 'room_type' not in child.model_dump_json()
        assert [r['context_id'] for r in child.memory['contexts']]==[dining]
        assert child.memory['selection']['topic_memory_requested']
        brief=search_inputs[0][2]['preference_context']
        assert brief['preferences'][0]['id']=='food-note' and 'Indian cuisine' in brief['preferences'][0]['text']
        assert 'dietary-note' in {n['id'] for n in brief['preferences']}
        assert result['response_sections'][0]['items'][0]['name']=='Garden Table'
    finally:
        await service.close();await service.engine.client.close()
