"""Specialists consume one scoped snapshot; extra cache reads are explicit."""
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import fakeredis
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from availability.company import Stock
from availability.contracts import Task
from availability.gateway import Gateway
from availability.security import Security
from availability.subagent import Agent
from personal_agent.harness_memory import HarnessCache,HarnessMemory,read_cached_contexts
from personal_agent.memory_client import MemoryGateway
from personal_agent.knowledge.engine import KnowledgeService
from test_agent import ScriptedModel
from test_active_context import Router
from test_availability import D
from test_recommendation_memory import memory_context
from test_versioned_memory import broad,payload,publish,route,routing


def call(name,args,ident):
    return AIMessage(content='',tool_calls=[{'name':name,'args':args,'id':ident,'type':'tool_call'}])


def task_for(user='user1'):
    return Task(request_id='compact-request',user_id=user,session_id='session1',source_message_id=1,
        prompt='Check this restaurant for dinner.',queries=[{'domain':'dining','criteria':D}],
        memory={'payload':memory_context()['shared_memory'],'head_version':3,
            'contexts':[{'context_id':'context-dining','version':1,'context_label':'C1','watermarks':{'session1':{'through_turn':2}}}]})


def test_saved_legacy_tasks_normalize_without_repeated_memory_or_preferences():
    original=task_for().model_dump();original.pop('prompt');original.pop('memory');original.pop('options')
    original['preferences']={'shared_memory':{'profile':'only-once','notes':[],'graph':[]},
        'recommendation_brief':{'profile_context':'only-once','current_request':'Dinner tonight'},
        'preference.dining.cuisine':'only-once','monitor_interval_seconds':600}
    restored=Task.model_validate(original);wire=restored.model_dump()
    assert wire['prompt']=='Dinner tonight'
    assert wire['options']=={'monitor_interval_seconds':600}
    assert 'preferences' not in wire and 'shared_memory' not in wire
    assert json.dumps(wire).count('only-once')==1
    assert Task.model_validate_json(restored.model_dump_json())==restored


async def prepared(database,user):
    kernel=KnowledgeService(database,context_model=Router(routing))
    gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    cache=HarnessCache(database,fakeredis.FakeRedis())
    harness=HarnessMemory(database,gateway,cache)
    session=database.new_session(user)
    message,resolution=await route(kernel,user,session,'Dining in New York tonight for two')
    cid=resolution['durable_context_id']
    other=broad(database,user,'Travel')['id']
    publish(database,user,{cid:payload('Quiet Indian restaurants'),other:payload('Beachfront hotels')})
    await harness.resolve(user,session,message)
    return kernel,gateway,harness,session,message,cid,other


async def test_gateway_uses_resolved_cache_without_legacy_retrieval(database,users,monkeypatch):
    user=users[0]['id']
    kernel,gateway,harness,session,message,cid,other=await prepared(database,user)
    service=SimpleNamespace(db=database,memory_gateway=gateway,harness_memory=harness)
    main=Gateway(service)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('handoff-run',?,?,'running',?)",(user,session,time.time()))
    def forbidden(*args,**kwargs):raise AssertionError('Delegation must not retrieve memory again')
    monkeypatch.setattr(kernel,'retrieve',forbidden)
    task=main.envelope(user,'handoff-run',[{'domain':'dining','criteria':D}],'dining')
    wire=task.model_dump()
    assert task.prompt=='Dining in New York tonight for two'
    assert [r['context_id'] for r in task.memory['contexts']]==[cid]
    assert task.memory['head_version']==1
    assert 'Quiet Indian restaurants' in json.dumps(task.memory)
    assert 'Beachfront hotels' not in json.dumps(task.memory)
    cached=harness.cache.get(user,'long_term_context')
    row=next(r for r in cached['contexts'] if r['context_id']==cid)
    assert task.memory['contexts'][0]['watermarks']==row['watermarks']
    assert not any(e['message_id']==message for e in task.memory['uncovered_events'])
    assert 'preferences' not in wire and 'shared_memory' not in wire


async def test_cache_lookup_enforces_owner_domain_expiry_and_privacy(database,users,monkeypatch):
    user,foreign=[u['id'] for u in users[:2]]
    kernel,gateway,harness,session,message,cid,travel=await prepared(database,user)
    monkeypatch.setattr('personal_agent.harness_memory.HarnessCache',lambda db:harness.cache)
    result=await kernel.acall('cached_contexts',user,([cid],),role='dining')
    assert result['status']=='hit' and result['contexts'][0]['context_id']==cid
    with pytest.raises(PermissionError):await kernel.acall('cached_contexts',foreign,([cid],),role='dining')
    with pytest.raises(PermissionError):await kernel.acall('cached_contexts',user,([travel],),role='dining')
    view=harness.cache.get(user,'long_term_context')
    expired=read_cached_contexts(database,user,[cid],'dining',cache=harness.cache,clock=lambda:view['next_check_at']+1)
    assert expired['status']=='refresh_required' and not expired['contexts']
    database.execute('UPDATE users SET memory_version=memory_version+1 WHERE id=?',(user,))
    revoked=await kernel.acall('cached_contexts',user,([cid],),role='dining')
    assert revoked['status']=='invalidated' and not revoked['contexts']


async def test_unresolved_entity_does_not_fall_back_to_known_user_topic(database,users):
    user=users[0]['id']
    kernel,gateway,harness,session,message,cid,other=await prepared(database,user)
    database.execute('UPDATE memory_session_context_turns SET resolution_json=? WHERE user_id=? AND session_id=? AND message_id=?',
        (json.dumps({'routing_status':'isolated','supporting_contexts':[]}),user,session,message))
    bundle=harness.delegation_bundle(user,session,message,'dining')
    assert bundle['payload']=={} and bundle['contexts']==[] and bundle['uncovered_events']==[]


async def test_unpublished_venue_context_stays_empty_instead_of_using_user_preferences(database,users):
    from personal_agent.knowledge.versions import register
    user=users[0]['id']
    kernel,gateway,harness,session,message,cid,other=await prepared(database,user)
    with database.connect() as c:
        venue=register(c,user,{'topic':'Dining','scope':'specific','scope_kind':'entity','label':'Venue',
            'focus_entities':['Venue'],'entity_identities':[{'name':'Venue','qualifiers':[
                {'kind':'location','key':'city','value':'New York','source_message':message,'quote':'New York'}]}]},'Venue in New York')
    database.execute('UPDATE memory_session_context_turns SET resolution_json=? WHERE user_id=? AND message_id=?',
        (json.dumps({'durable_context_id':venue['id'],'supporting_contexts':[]}),user,message))
    bundle=harness.delegation_bundle(user,session,message,'dining')
    assert bundle['payload']=={}
    assert [r['context_id'] for r in bundle['contexts']]==[venue['id']]
    assert 'Quiet Indian restaurants' not in json.dumps(bundle)


async def test_main_refreshes_expired_cache_before_dispatching_task(database,users):
    user=users[0]['id']
    kernel,gateway,harness,session,message,cid,other=await prepared(database,user)
    view=harness.cache.get(user,'long_term_context');view['next_check_at']=time.time()-1
    harness.cache.put(user,'long_term_context',view)
    harness.refresh=AsyncMock(wraps=harness.refresh)
    main=Gateway(SimpleNamespace(db=database,memory_gateway=gateway,harness_memory=harness))
    main.check=AsyncMock(return_value={'results':[]});main.prepare_watches=AsyncMock()
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('refresh-run',?,?,'running',?)",(user,session,time.time()))
    await main.delegate(user,'refresh-run',[{'domain':'dining','criteria':D}],'dining')
    harness.refresh.assert_awaited_once_with(user,[cid])
    task=main.check.call_args.args[0]
    assert task.memory['status']=='hit' and task.memory['head_version']==1
    assert 'Quiet Indian restaurants' in json.dumps(task.memory['payload'])


async def test_specialist_receives_single_bundle_and_does_not_fetch_automatically(tmp_path,monkeypatch):
    stock=Stock(tmp_path/'dining.sqlite','dining',Security(tmp_path))
    async def company(security,domain,tool,args):return stock.search(args['query_id'],args['criteria'])
    monkeypatch.setattr('availability.subagent.call_company',company)
    model=ScriptedModel(responses=[call('search_dining',{'query_index':0},'check'),AIMessage(content='Checked')])
    specialist=Agent('dining',tmp_path,model,InMemorySaver())
    specialist.shared_memory.call=AsyncMock(side_effect=AssertionError('Unexpected memory retrieval'))
    task=task_for()
    task.parent_run_id='main-run-1';task.parent_thread_id='user1:session1:main-run-1'
    result=await specialist.query(task)
    specialist.shared_memory.call.assert_not_called()
    assert result['results'][0]['status']=='completed'
    supplied=json.loads(next(m.content for m in model.seen[0] if m.type=='human'))
    assert supplied['prompt']==task.prompt and supplied['memory']==task.memory
    assert 'preferences' not in supplied and 'shared_memory' not in supplied
    assert json.dumps(supplied).count('Private identity.')==1
    assert result['memory_trace']['initial_bundle_supplied']
    assert result['memory_trace']['model_calls_attempted']>=1
    assert not result['memory_trace']['additional_lookups']
    assert result['memory_trace']['parent_run_id']=='main-run-1'
    assert result['memory_trace']['parent_thread_id']=='user1:session1:main-run-1'
    assert result['memory_trace']['checkpoint_thread_id'].startswith('dining:user1:session1:')
    assert result['memory_trace']['checkpoint_thread_id']!=task.parent_thread_id


async def test_specialist_reports_preference_notes_actually_passed_to_research(tmp_path,monkeypatch):
    stock=Stock(tmp_path/'dining.sqlite','dining',Security(tmp_path))
    async def company(security,domain,tool,args):return stock.search(args['query_id'],args['criteria'])
    monkeypatch.setattr('availability.subagent.call_company',company)
    monkeypatch.setattr('availability.research.search',AsyncMock(return_value={'status':'completed',
        'answer':'Carbone is a restaurant.','sources':[{'url':'https://restaurant.example/carbone'}],
        'candidates':[{'name':'Carbone','source_urls':['https://restaurant.example/carbone'],
            'evidence_quote':'Carbone is a restaurant.','connections':[],'stars':None}]}))
    model=ScriptedModel(responses=[call('web_search',{'query_index':0},'research'),
        call('search_dining',{'query_index':0},'check'),AIMessage(content='Checked')])
    specialist=Agent('dining',tmp_path,model,InMemorySaver(),research_client=object())
    task=task_for();task.queries[0].research=True
    result=await specialist.query(task)
    uses=result['memory_trace']['research_uses']
    assert uses and 'food' in uses[0]['note_ids']
    assert 'Indian' in json.dumps(uses[0]['input']) and 'Private identity' not in json.dumps(uses[0]['input'])
    assert uses[0]['domain']=='dining' and uses[0]['stage']=='discovery'


@pytest.mark.parametrize('context_id,newer', [('foreign-context',False),('context-dining',False),('context-dining',True)])
async def test_specialist_optional_read_is_scoped_and_never_mixes_versions(tmp_path,monkeypatch,context_id,newer):
    stock=Stock(tmp_path/'dining.sqlite','dining',Security(tmp_path))
    async def company(security,domain,tool,args):return stock.search(args['query_id'],args['criteria'])
    monkeypatch.setattr('availability.subagent.call_company',company)
    model=ScriptedModel(responses=[call('retrieve_shared_memory',{'context_id':context_id,'reason':'Need omitted venue evidence'},'memory'),
        call('search_dining',{'query_index':0},'check'),AIMessage(content='Checked')])
    specialist=Agent('dining',tmp_path,model,InMemorySaver())
    specialist.shared_memory.call=AsyncMock(return_value={'status':'hit','head_version':4 if newer else 3,
        'contexts':[{'user_id':'user1','context_id':'context-dining','version':2 if newer else 1,'memory':payload('venue-only-detail')}]})
    result=await specialist.query(task_for())
    assert result['results'][0]['status']=='completed'
    reads=result['memory_trace']['additional_lookups']
    assert len(reads)==1 and reads[0]['arguments']['context_id']==context_id
    assert reads[0]['result']['status']==('denied' if context_id=='foreign-context' else 'refresh_required' if newer else 'hit')
    outputs=[json.loads(m.content) for messages in model.seen for m in messages if m.type=='tool' and m.tool_call_id=='memory']
    if context_id=='foreign-context':
        specialist.shared_memory.call.assert_not_called()
        assert outputs[0]['status']=='denied'
    else:
        specialist.shared_memory.call.assert_awaited_once_with('cached_contexts','user1',{'context_ids':['context-dining']})
        assert outputs[0]['status']==('refresh_required' if newer else 'hit')
        assert ('venue-only-detail' in json.dumps(outputs)) is not newer
