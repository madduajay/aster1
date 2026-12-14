import json
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from personal_agent import config
from personal_agent.eval_capture import capture_context,capture_event,_workers,observed_tool
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.security import MemorySecurity
from personal_agent.knowledge.session_inspection import list_sessions,inspect_session,prompt_memory,session_activity
from personal_agent.knowledge.labels import session_resolution
from test_memory_inspector import client_for,unlock
from conftest import authenticate


def seed(db,user,text='Find Italian restaurants'):
    sid=db.new_session(user);mid=db.message(user,sid,'user',text)
    run='inspection:'+str(mid)
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'completed',?)",(run,user,sid,time.time()))
    db.event(run,'request_message',{'message_id':mid})
    db.message(user,sid,'assistant','Here are restaurant recommendations.')
    return sid,mid,run


def payload(text='Dining summary'):
    return {'profile':text,'notes':[],'graph':[],'dependency_note_ids':[],'ontology_version':1,'token_count':100}


def store_cache(kernel,user,session,text):
    key=kernel.cache.key(user,session,'harness','context',text)
    assert kernel.cache.put(key,user,session,'harness','context',payload(text),kernel.cache.generation(user))
    return key


def test_active_conversations_are_separate_searchable_and_paginated(database,users):
    uid=users[0]['id'];first,_,_=seed(database,uid);second,_,_=seed(database,uid,'Find hotels in Tokyo')
    old,_,run=seed(database,uid,'Old pending conversation')
    database.execute('UPDATE messages SET created=1 WHERE session_id=?',(old,));database.execute('UPDATE sessions SET created=1 WHERE id=?',(old,))
    assert old not in {s['id'] for s in list_sessions(database,uid)['items']}
    database.execute("UPDATE runs SET status='input' WHERE id=?",(run,))
    assert old in {s['id'] for s in list_sessions(database,uid)['items']}
    page=list_sessions(database,uid,limit=1);assert page['total']==3 and page['has_more']
    assert list_sessions(database,uid,query='Italian')['items'][0]['id']==first
    assert list_sessions(database,uid,query=second)['items'][0]['id']==second
    assert not list_sessions(database,users[1]['id'])['items']


def test_inspection_reads_cache_without_hits_refresh_or_retrieval(database,users):
    uid=users[0]['id'];sid,_,_=seed(database,uid);other,_,_=seed(database,uid,'Another chat')
    kernel=KnowledgeService(database);key=store_cache(kernel,uid,sid,'Dining snapshot')
    store_cache(kernel,uid,other,'Other session context');store_cache(kernel,uid,None,'User-wide context')
    kernel.retrieval.retrieve=Mock(side_effect=AssertionError('Inspection must not retrieve'))
    before=database.rows('SELECT * FROM memory_context_cache ORDER BY cache_key')
    result=kernel.call('inspect_session',uid,(sid,))
    assert [e['cache_key'] for e in result['cache_entries']]==[key]
    assert result['cache_entries'][0]['contents']['profile']=='Dining snapshot'
    assert result['user_wide_cache_entries'][0]['session_id'] is None
    assert result['messages'][0]['role']=='user'
    assert database.rows('SELECT * FROM memory_context_cache ORDER BY cache_key')==before
    database.execute('UPDATE memory_context_cache SET expires_at=1 WHERE cache_key=?',(key,))
    assert inspect_session(database,uid,sid)['cache_entries'][0]['state']=='expired'
    assert database.one('SELECT 1 FROM memory_context_cache WHERE cache_key=?',(key,))


def test_turn_pagination_and_visible_context_boundaries(database,users):
    uid=users[0]['id'];sid,mid,_=seed(database,uid)
    for i in range(6):database.message(uid,sid,'user','Follow-up '+str(i))
    first=inspect_session(database,uid,sid,limit=3)
    older=inspect_session(database,uid,sid,limit=3,before_message=first['next_before_message'])
    assert first['has_older_messages'] and older['messages'][-1]['id']<first['messages'][0]['id']
    database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(mid,sid))
    assert mid not in {m['id'] for m in inspect_session(database,uid,sid)['messages']}
    with pytest.raises(LookupError):prompt_memory(database,uid,sid,mid)


def test_turn_labels_survive_exclusion_pagination_and_restart_per_session(database,users):
    uid=users[0]['id'];sid,first,_=seed(database,uid)
    second=database.message(uid,sid,'user','More dining options')
    third=database.message(uid,sid,'user','Now travel')
    database.execute("INSERT INTO context_exclusions(message_id,reason) VALUES(?,'withdrawn')",(first,))
    page=inspect_session(database,uid,sid,limit=1)
    assert page['messages'][0]['turn_label']=='T3'
    older=inspect_session(database,uid,sid,limit=2,before_message=third)
    assert next(m for m in older['messages'] if m['id']==second)['turn_label']=='T2'
    other,mid,_=seed(database,uid,'New conversation')
    assert prompt_memory(database,uid,other,mid)['message']['turn_label']=='T1'


def test_legacy_session_labels_are_distinct_from_durable_labels_without_rewriting_capture(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    legacy={'context_id':'session-dining','context_label':'C2','durable_context_label':'C1',
        'durable_context_id':'user-dining','supporting_contexts':[
            {'context_id':'session-other','context_label':'C1','durable_context_label':'C3'}]}
    capture_context(uid,sid,run,mid,payload(),harness_context={'active_context':legacy},force=True)
    _workers[config.RUNTIME].queue.join()
    result=prompt_memory(database,uid,sid,mid)
    resolved=result['snapshots'][0]['resolved_context']
    assert resolved['context_label']=='SC2' and resolved['durable_context_label']=='C1'
    assert resolved['supporting_contexts'][0]['context_label']=='SC1'
    assert resolved['supporting_contexts'][0]['durable_context_label']=='C3'
    assert session_resolution(resolved)==resolved and legacy['context_label']=='C2'
    with sqlite3.connect(config.RUNTIME/'eval-context-capture.sqlite') as c:
        saved=json.loads(c.execute('SELECT payload FROM contexts WHERE run_id=?',(run,)).fetchone()[0])
    assert saved['resolved_context']['context_label']=='C2'


def test_original_prompt_memory_survives_cache_expiry_without_reconstruction(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    reference={'id':'original-trace','cache_hit':True,'cache_key':'original-key','expires_at':1}
    capture_context(uid,sid,run,mid,payload(),reference,harness_context={
        'current_user_message':{'id':mid,'role':'user','content':'Find Italian restaurants'},
        'summary':'Earlier chat summary','recent_messages':[],
        'long_term_facts':[{'text':'I prefer Italian cuisine'}]},force=True)
    _workers[config.RUNTIME].queue.join()
    assert not database.rows('SELECT * FROM memory_context_cache')
    result=prompt_memory(database,uid,sid,mid)
    assert result['status']=='captured' and result['snapshots'][0]['complete']
    assert result['snapshots'][0]['cache']==reference
    assert result['snapshots'][0]['short_term']['summary']=='Earlier chat summary'
    assert result['snapshots'][0]['legacy_facts'][0]['text']=='I prefer Italian cuisine'
    assert not database.rows('SELECT * FROM memory_context_cache')


def test_older_capture_and_missing_evidence_are_not_fabricated(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    assert prompt_memory(database,uid,sid,mid)['status']=='unavailable'
    capture_context(uid,sid,run,mid,{'_eval_capture_version':2,'shared_memory':payload(),
        'conversation':[],'_eval_trace':{'cache_hit':False}},force=True)
    _workers[config.RUNTIME].queue.join()
    result=prompt_memory(database,uid,sid,mid)['snapshots'][0]
    assert not result['complete'] and result['legacy_facts'] is None
    assert result['short_term']['summary'] is None


def test_captures_cannot_cross_users_sessions_or_nonexistent_runs(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    other,_,_=seed(database,users[1]['id'],'Private other conversation')
    with pytest.raises(LookupError):inspect_session(database,uid,other)
    with pytest.raises(LookupError):prompt_memory(database,users[1]['id'],sid,mid)
    capture_context(uid,sid,'nonexistent-run',mid,payload('Not an actual run'),force=True)
    _workers[config.RUNTIME].queue.join()
    assert prompt_memory(database,uid,sid,mid)['status']=='unavailable'


async def test_memory_handoffs_and_memory_tools_record_with_judges_disabled(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    (config.RUNTIME/'eval-observer-config.json').write_text('{"enabled":false}')
    capture_context(uid,sid,run,mid,payload(),harness_context={'current_user_message':{'id':mid},
        'summary':'password: private-secret'},force=True)
    async def handler(request):return SimpleNamespace(content='Retrieved dining memory',status='completed')
    await observed_tool(uid,run,SimpleNamespace(tool_call={'id':'memory-call','name':'retrieve_shared_memory','args':{'query':'dining'}}),handler)
    _workers[config.RUNTIME].queue.join()
    result=prompt_memory(database,uid,sid,mid)
    assert result['status']=='captured' and 'private-secret' not in json.dumps(result)
    assert result['additional_memory_calls'][0]['result']=='Retrieved dining memory'
    assert result['additional_memory_calls'][0]['scope']=='run'


def test_followup_capture_is_bound_to_all_prompts_supplied_together(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    next_id=database.message(uid,sid,'user','Also find Thai food')
    capture_context(uid,sid,run,next_id,payload(),harness_context={
        'current_user_message':{'id':next_id},'active_request_messages':[{'id':mid},{'id':next_id}]},
        force=True,delivery='followup_reusing_run_context')
    _workers[config.RUNTIME].queue.join()
    assert prompt_memory(database,uid,sid,mid)['snapshots'][0]['delivery']=='followup_reusing_run_context'


def test_http_inspection_preserves_regular_user_and_owner_permissions(database,users,credentials):
    uid,other=users[0]['id'],users[1]['id'];sid,mid,_=seed(database,uid);foreign,_,_=seed(database,other)
    with client_for(database) as client:
        url='/api/memory/inspection/users/'+uid+'/sessions'
        assert client.get(url).status_code==401
        authenticate(client,credentials)
        assert client.get(url).status_code==200 and client.get(url).headers['cache-control']=='no-store'
        assert client.get(url+'/'+sid).json()['session']['id']==sid
        assert client.get(url+'/'+sid+'/prompts/'+str(mid)).json()['status']=='unavailable'
        assert client.get('/api/memory/inspection/users/'+other+'/sessions').status_code==403
        assert client.get(url+'/'+foreign).status_code==404
        unlock(client)
        assert client.get('/api/memory/inspection/users/'+other+'/sessions').status_code==200


def test_remote_memory_inspection_forbids_subagents_and_preserves_cache_provenance(database,users):
    uid=users[0]['id'];sid,_,_=seed(database,uid);kernel=KnowledgeService(database)
    security=MemorySecurity(config.RUNTIME)
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        for operation,args in [('inspect_sessions',[]),('inspect_session',[sid]),('inspect_prompt_memory',[sid,1]),('inspect_session_activity',[])]:
            assert client.post('/v1/'+operation,headers=security.headers(uid,'dining'),json={'args':args}).status_code==403
        response=client.post('/v1/retrieve',headers=security.headers(uid),json={'args':['Italian',sid]})
        assert response.status_code==200
        assert response.headers['X-Aster-Memory-Cache-Key']
        assert float(response.headers['X-Aster-Memory-Cache-Expires-At'])-float(response.headers['X-Aster-Memory-Cache-Created-At'])==360


def test_activity_detects_new_conversation_and_turn_without_touching_memory_cache(database,users):
    uid=users[0]['id'];sid,_,_=seed(database,uid);kernel=KnowledgeService(database)
    store_cache(kernel,uid,sid,'Saved memory context')
    cache=database.rows('SELECT * FROM memory_context_cache')
    before=session_activity(database,uid,sid)
    mid=database.message(uid,sid,'user','Pick a hotel near it')
    after=session_activity(database,uid,sid)
    assert before['version']!=after['version'] and after['selected']['last_message_id']==mid
    second=database.new_session(uid)
    newest=session_activity(database,uid,sid)
    assert newest['latest']['id']==second and newest['version']!=after['version']
    assert database.rows('SELECT * FROM memory_context_cache')==cache
    assert session_activity(database,users[1]['id'])['latest'] is None
    with pytest.raises(LookupError):session_activity(database,users[1]['id'],sid)


def test_activity_http_is_private_and_excluded_turns_are_not_advertised(database,users,credentials):
    uid=users[0]['id'];sid,_,_=seed(database,uid)
    with client_for(database) as client:
        url='/api/memory/inspection/users/'+uid+'/conversation-activity?session_id='+sid
        assert client.get(url).status_code==401
        authenticate(client,credentials)
        before=client.get(url);assert before.status_code==200 and before.headers['cache-control']=='no-store'
        mid=database.message(uid,sid,'user','Invisible turn')
        database.execute("INSERT INTO context_exclusions VALUES(?,'not in context')",(mid,))
        assert client.get(url).json()['version']==before.json()['version']
        assert client.get('/api/memory/inspection/users/'+users[1]['id']+'/conversation-activity').status_code==403
