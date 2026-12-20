"""Version composition, exact coverage, isolation and per-user scheduling."""
import asyncio
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import fakeredis
import pytest
from langgraph.checkpoint.base import empty_checkpoint
from personal_agent.harness_memory import HarnessCache,HarnessMemory
from personal_agent.memory_client import MemoryGateway
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.versions import (
    register,commit,view,bind_resolution,coverage,processed_frontier,retain_baseline,restore_baseline,privacy_guard)
from personal_agent.knowledge.activity import ingest
from personal_agent.layered_memory import MemoryStore
from personal_agent.redis_checkpoints import RedisCheckpointSaver
from test_active_context import Router


def broad(db,user,topic='Dining'):
    with db.connect() as c:
        return register(c,user,{'topic':topic,'scope':'topic','scope_kind':'topic','label':topic,
            'focus_entities':[],'entity_identities':[]},topic+' preferences')


def payload(text=''):
    return {'profile':text,'notes':[],'graph':[],'dependency_note_ids':[],'ontology_version':1,'token_count':100}


def publish(db,user,rows,through=0):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE');return commit(c,db,user,rows,through,'test')


def routing(request):
    return {'context_ref':None,'topic':'Dining','scope':'topic','scope_kind':'topic','label':'Dining',
        'intent':'Dining request','attributes':[],'memory_needs':['Dining preferences'],
        'source_message_ids':[request['current_message']['id']],'standalone':True,'confidence':1.0,'reason':'Dining request.'}


async def route(kernel,user,session,text='Dining please'):
    mid=kernel.db.message(user,session,'user',text)
    kernel.repository.store.ingest_message(user,session,mid)
    result=await kernel.acall('resolve_context',user,(session,mid))
    return mid,result['resolved_context']


def test_sparse_versions_and_no_invented_initial_version(database,users):
    user=users[0]['id'];c1=broad(database,user);c2=broad(database,user,'Travel')
    assert publish(database,user,{c1['id']:payload()}) is None
    assert publish(database,user,{c1['id']:payload('Dining memory')})==1
    assert publish(database,user,{c2['id']:payload('Travel memory')})==2
    head=database.one('SELECT manifest_json FROM memory_publications WHERE user_id=? AND version=2',(user,))
    assert json.loads(head['manifest_json'])=={c1['id']:1,c2['id']:2}
    assert publish(database,user,{c1['id']:payload('Dining memory')})==2
    assert publish(database,user,{c1['id']:payload('Changed dining memory')})==3
    assert database.one('SELECT payload_json FROM memory_context_versions WHERE user_id=? AND version=1',(user,))


def test_durable_identity_is_user_scoped_and_qualified_entity_specific(database,users):
    first,second=[u['id'] for u in users[:2]]
    assert broad(database,first)['id']==broad(database,first)['id']
    assert broad(database,first)['id']!=broad(database,second)['id']
    def entity(city,mid):
        return {'topic':'Dining','scope':'specific','scope_kind':'entity','label':'Nadu','focus_entities':['Nadu'],
            'entity_identities':[{'name':'Nadu','qualifiers':[{'kind':'location','key':'city','value':city,'source_message':mid,'quote':city}]}]}
    with database.connect() as c:
        a=register(c,first,entity('Chicago',1),'Nadu Chicago')
        assert a['id']==register(c,first,entity('Chicago',99),'Nadu Chicago')['id']
        assert a['id']!=register(c,first,entity('Phoenix',2),'Nadu Phoenix')['id']
        state=entity('Chicago',1);state['entity_identities']=[]
        assert register(c,first,state,'Nadu') is None


async def test_context_ids_reused_across_chats_and_watermarks_separate(database,users):
    user=users[0]['id'];kernel=KnowledgeService(database,context_model=Router(routing))
    a=database.new_session(user);b=database.new_session(user)
    m1,r1=await route(kernel,user,a);m2,r2=await route(kernel,user,b)
    assert r1['durable_context_id']==r2['durable_context_id']
    assert r1['context_label']==r2['context_label']=='SC1'
    assert r1['durable_context_label']==r2['durable_context_label']=='C1'
    assert r1['turn_label']==r2['turn_label']=='T1'
    marks=coverage(database,user,r1['durable_context_id'],2)
    assert set(marks)=={a,b}
    assert marks[a]['through_event_sequence']==1 and marks[b]['through_event_sequence']==2
    # A late assistant result belongs to the SAME turn but remains a new event.
    answer=database.message(user,a,'assistant','Restaurant details')
    kernel.repository.store.ingest_message(user,a,answer)
    late=coverage(database,user,r1['durable_context_id'],3)
    assert late[a]['through_turn']==marks[a]['through_turn']==1
    assert late[a]['through_event_sequence']==3
    assert marks[a]['through_event_sequence']==1


def test_completed_coverage_never_skips_failed_or_unreviewed_hole(database,users):
    user=users[0]['id'];sid=database.new_session(user);store=MemoryStore(database)
    for text in ['First','Second']:database.message(user,sid,'user',text)
    store.drain();store.snapshot(user,'D1','later',[2]);store.review_episode(user,'later',2,category='reviewed',reason='No lasting facts.')
    database.execute("UPDATE memory_dream_runs SET state='completed' WHERE id='later'")
    with database.connect() as c:assert processed_frontier(c,user)==0
    store.snapshot(user,'D1','first',[1]);store.review_episode(user,'first',1,category='reviewed',reason='No lasting facts.')
    database.execute("UPDATE memory_dream_runs SET state='failed' WHERE id='first'")
    with database.connect() as c:assert processed_frontier(c,user)==0
    database.execute("UPDATE memory_dream_runs SET state='completed' WHERE id='first'")
    with database.connect() as c:assert processed_frontier(c,user)==2


async def test_cache_hit_keeps_new_turns_from_all_owned_chats_and_excludes_foreign(database,users):
    user,other=[u['id'] for u in users[:2]]
    kernel=KnowledgeService(database,context_model=Router(routing));gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    harness=HarnessMemory(database,gateway,cache=HarnessCache(database,fakeredis.FakeRedis()))
    a=database.new_session(user);b=database.new_session(user);foreign=database.new_session(other)
    m1,r1=await route(kernel,user,a,'I like quiet dining')
    publish(database,user,{r1['durable_context_id']:payload('Dining preferences')},1)
    first=await harness.resolve(user,a,m1);assert not first['cache']['cache_hit']
    await route(kernel,user,b,'Dining with friends')
    await route(kernel,other,foreign,'Private dining for another user')
    m3,_=await route(kernel,user,a,'Dining tonight')
    result=await harness.resolve(user,a,m3)
    assert result['cache']['cache_hit']
    assert {e['conversation_id'] for e in result['uncovered_events']}=={a,b}
    assert all(e['user_id']==user and e['message_id']!=m1 for e in result['uncovered_events'])
    assert next(e for e in result['uncovered_events'] if e['conversation_id']==b)['instruction_authority']=='historical_evidence_only'


@pytest.mark.parametrize('redis_backend',[False,True])
async def test_refresh_hint_and_revocation_bypass_cache(database,users,redis_backend):
    user=users[0]['id'];cid=broad(database,user)['id'];publish(database,user,{cid:payload('Original')})
    kernel=KnowledgeService(database);gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    now=[time.time()];harness=HarnessMemory(database,gateway,HarnessCache(database,fakeredis.FakeRedis() if redis_backend else None),lambda:now[0])
    first,hit=await harness.refresh(user);assert not hit
    publish(database,user,{cid:payload('New')})
    cached,hit=await harness.refresh(user);assert hit and cached['head_version']==1
    now[0]=first['next_check_at']+1
    refreshed,hit=await harness.refresh(user);assert not hit and refreshed['head_version']==2
    database.execute('UPDATE users SET memory_version=memory_version+1 WHERE id=?',(user,))
    revoked,hit=await harness.refresh(user);assert not hit
    assert all(c['memory']['profile']!='Original' for c in revoked['contexts'])


def test_external_activity_has_no_fabricated_session_and_is_idempotent(database,users):
    user=users[0]['id'];value={'source':'cards','source_key':'event-1','payload':{'category':'dining','status':'posted'}}
    first=ingest(database,user,**value);assert not first['duplicate']
    assert ingest(database,user,**value)['duplicate']
    assert database.one('SELECT session_id FROM memory_l0 WHERE id=?',(first['episode_id'],))['session_id'] is None
    assert MemoryStore(database).episodes(user)[0]['id']==first['episode_id']
    with pytest.raises(ValueError,match='Idempotency'):ingest(database,user,**{**value,'payload':{'different':True}})


def test_inactive_pending_users_get_d1_and_per_user_d2_lease_blocks_only_that_user(database,users):
    user,other=[u['id'] for u in users[:2]]
    from personal_agent.knowledge.storage import StorageDesign
    kernel=KnowledgeService(database)
    for owner in [user,other]:
        ingest(database,owner,source='cards',source_key='1',payload={'status':'posted'})
        database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',300,-1)",(owner,))
    database.execute('UPDATE memory_active_registry SET active_until=0')
    assert {j['user_id'] for j in kernel.due()}=={user,other}
    MemoryStore(database).snapshot(user,'D2','holding')
    StorageDesign(database).acquire(user,'holding')
    # Chat/L0 ingestion continues while the D2 lease excludes D1.
    ingest(database,user,source='cards',source_key='2',payload={'status':'posted'})
    assert {j['user_id'] for j in kernel.due()}=={other}


async def test_direct_d2_rejects_pending_d1(database,users):
    from personal_agent.dreaming_agents import DreamingAgent
    user=users[0]['id'];sid=database.new_session(user);database.message(user,sid,'user','I prefer quiet dining')
    with pytest.raises(ValueError,match='D1 catch-up'):await DreamingAgent(database,None).run(user,'D2','too-early')


def test_retained_baseline_is_separate_from_latest_d1_state(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer quiet dining')
    fid,_=database.put_fact(user,'I prefer quiet dining',mid,'preference.dining',evidence='I prefer quiet dining')
    MemoryStore(database).sync_facts(user)
    with database.connect() as c:retain_baseline(c,user,'old-D2',0)
    fresh=database.message(user,sid,'user','I prefer outdoor dining')
    database.put_fact(user,'I prefer outdoor dining',fresh,'preference.dining_new',evidence='I prefer outdoor dining')
    MemoryStore(database).sync_facts(user)
    assert len(database.rows('SELECT * FROM facts WHERE user_id=?',(user,)))==2
    restored=restore_baseline(database,user)
    assert restored['run_id']=='old-D2'
    assert database.one('SELECT COUNT(*) n FROM facts WHERE user_id=?',(user,))['n']==1
    assert database.one('SELECT COUNT(*) n FROM messages WHERE session_id=?',(sid,))['n']==2


async def test_redis_checkpoints_resume_after_saver_restart_and_keep_pending_writes():
    client=fakeredis.FakeRedis();saver=RedisCheckpointSaver(client)
    config={'configurable':{'thread_id':'user01:session:run','checkpoint_ns':''}}
    checkpoint=empty_checkpoint();checkpoint['channel_values']={'messages':['hello']};checkpoint['channel_versions']={'messages':1}
    saved=await saver.aput(config,checkpoint,{'source':'input','step':0},{'messages':1})
    await saver.aput_writes(saved,[('messages','result')],'task-1','path')
    await saver.aput_writes(saved,[('messages','duplicate')],'task-1','path')
    restarted=RedisCheckpointSaver(client);row=await restarted.aget_tuple(config)
    assert row.checkpoint['channel_values']=={'messages':['hello']}
    assert row.pending_writes==[('task-1','messages','result')]
    assert all(client.ttl(key)==-1 for key in client.scan_iter('aster:checkpoints:*'))
    assert await restarted.aget_tuple({'configurable':{'thread_id':'other:session:run'}}) is None


async def test_empty_user_view_has_no_version(database,users):
    result=await view(KnowledgeService(database),users[0]['id'])
    assert result['head_version'] is None and result['contexts']==[]


async def test_versioned_foreground_retains_scoped_shared_agent_memory(database,users):
    from personal_agent.knowledge.versions import build_payloads
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','I prefer quiet dining')
    database.put_fact(user,'I prefer quiet dining',mid,'preference.dining',evidence='I prefer quiet dining')
    kernel=KnowledgeService(database,context_model=Router(routing));broad(database,user)
    shared={'profile':'Aggregate lesson; not a preference of the current user.','notes':[],'graph':[]}
    kernel.add_agent_memory=lambda owner,query,value,budget=None:{**value,'agent_memory':shared}
    values=await build_payloads(kernel,user);assert all(v['agent_memory']==shared for v in values.values())
    publish(database,user,values)
    gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    result=await HarnessMemory(database,gateway).resolve(user,sid,mid)
    assert result['memory']['agent_memory']==shared


async def test_deferred_context_preserves_old_payload_without_blocking_other_contexts(database,users):
    user=users[0]['id'];a=broad(database,user);b=broad(database,user,'Travel')
    publish(database,user,{a['id']:payload('Dining'),b['id']:payload('Travel')})
    with database.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        assert commit(c,database,user,{a['id']:payload('New dining')},0,'D1',
            deferred={b['id']:'identity_verification_failed'})==2
    result=await view(KnowledgeService(database),user,materialize=False)
    assert result['manifest']=={a['id']:2,b['id']:1}
    assert result['deferred_contexts']=={b['id']:'identity_verification_failed'}
    assert len(result['contexts'])==2
    gateway=SimpleNamespace(acall=AsyncMock(return_value=result))
    memory=HarnessMemory(database,gateway);memory.cache.put(user,'long_term_context',result)
    assert (await memory.refresh(user,[a['id']]))[1]
    # Failed construction of a newer version does not invalidate the previous
    # validated snapshot. Its older watermark keeps uncovered turns visible.
    assert (await memory.refresh(user,[b['id']]))[1]
    assert (await memory.refresh(user,[b['id']]))[1]
    gateway.acall.assert_not_awaited()


async def test_entity_verifier_outage_does_not_abort_general_context_publication(database,users):
    from dataclasses import replace
    from personal_agent.knowledge.versions import build_payloads
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','I prefer quiet dining')
    database.put_fact(user,'I prefer quiet dining',mid,'preference.dining',evidence='I prefer quiet dining')
    general=broad(database,user)
    with database.connect() as c:
        entity=register(c,user,{'topic':'Dining','scope':'specific','scope_kind':'entity','label':'Venue',
            'focus_entities':['Venue'],'entity_identities':[{'name':'Venue','qualifiers':[
                {'kind':'location','key':'city','value':'New York','source_message':mid,'quote':'New York'}]}]},'Venue New York')
    kernel=KnowledgeService(database)
    kernel.identity_matcher.bind=AsyncMock(side_effect=lambda scope,*_:replace(scope,identity_status='identity_model_unavailable'))
    values,deferred=await build_payloads(kernel,user,with_status=True)
    assert values[general['id']]['notes']
    assert entity['id'] not in values and deferred[entity['id']]=='identity_model_unavailable'


@pytest.mark.parametrize('redis_backend',[False,True])
async def test_slow_preload_does_not_hold_foreground_lock_or_roll_cache_back(database,users,redis_backend):
    user=users[0]['id'];entered=asyncio.Event();release=asyncio.Event();calls=[]
    with database.connect() as c:epoch=privacy_guard(c,user)
    async def fetch(*args,**kwargs):
        calls.append(1);number=len(calls)
        if number==1:entered.set();await release.wait()
        return {'user_id':user,'head_version':number,'guard':epoch,'catalog_ids':[],
            'next_check_at':time.time()+360,'contexts':[]}
    gateway=SimpleNamespace(acall=AsyncMock(side_effect=fetch))
    memory=HarnessMemory(database,gateway,HarnessCache(database,fakeredis.FakeRedis() if redis_backend else None))
    preload=asyncio.create_task(memory.refresh(user,force=True,preload=True));await entered.wait()
    current,_=await asyncio.wait_for(memory.refresh(user,force=True),1)
    assert current['head_version']==2 and not preload.done()
    release.set();await preload
    assert memory.cache.get(user,'long_term_context')['head_version']==2


async def test_turn_numbers_are_stable_when_earlier_evidence_is_withdrawn(database,users):
    user=users[0]['id'];kernel=KnowledgeService(database,context_model=Router(routing));sid=database.new_session(user)
    first,r=await route(kernel,user,sid,'Dining first');second,_=await route(kernel,user,sid,'Dining again')
    database.execute("INSERT INTO context_exclusions VALUES(?,'withdrawn')",(first,))
    marks=coverage(database,user,r['durable_context_id'],2)
    assert marks[sid]['through_turn']==2 and marks[sid]['through_message_id']==second


async def test_d2_replays_its_delta_from_retained_baseline_and_next_d1_picks_late_chat(database,users,monkeypatch):
    from personal_agent.dreaming_agents import DreamingAgent
    from personal_agent.knowledge.storage import StorageDesign,worker_lease
    user=users[0]['id'];sid=database.new_session(user);seen=[];late=[]
    database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',300,-1)",(user,))
    async def bounded_worker(self,owner,stage,job,episode_ids=None,note_ids=None):
        seen.append((stage,job,len(self.db.rows('SELECT id FROM memory_l1 WHERE user_id=?',(owner,)))))
        batch=self.store.snapshot(owner,stage,job,episode_ids,note_ids)
        storage=StorageDesign(self.db);token=storage.acquire(owner,job);worker_lease.set((job,token))
        if stage=='D1':
            for event in batch['episodes']:
                text=json.loads(event['payload'])['text']
                nid=self.store.save_note(owner,job,{'text':text,'source_message':event['source_id'],
                    'evidence':text,'kind':'plan','memory_key':'plan.dining','durable':False,
                    'confidence':1.0,'subject':'user','sensitivity':'ordinary'})
                self.store.review_episode(owner,job,event['id'],[nid],category='fixture',reason='Exact source extraction.')
        elif not late:
            mid=database.message(user,sid,'user','Plan dinner tomorrow')
            MemoryStore(database).ingest_message(user,sid,mid);late.append(mid)
            assert not any(j['user_id']==user for j in KnowledgeService(database).due())
        for note in self.store.consolidation_notes(owner,limit=1000):
            self.store.review_graph_note(owner,job,note['id'],'skipped','Scoped task evidence does not assert a graph relationship.')
        with self.db.connect() as c:
            c.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job))
            storage.complete(c,owner,job)
        return {'status':'completed','stage':stage}
    monkeypatch.setattr(DreamingAgent,'_run',bounded_worker)
    mid=database.message(user,sid,'user','Plan dinner tonight')
    agent=DreamingAgent(database,object())
    await agent.run(user,'D1','first-light')
    await agent.run(user,'D2','first-deep')
    baseline=database.one('SELECT * FROM memory_stage_baselines WHERE user_id=?',(user,))
    assert baseline['kind']=='D2' and baseline['through_sequence']==1
    assert len(json.loads(baseline['snapshot_json'])['memory_l1'])==1
    assert [e['source_id'] for e in MemoryStore(database).episodes(user)]==late
    await agent.run(user,'D1','next-light')
    assert MemoryStore(database).episodes(user)==[]
    light=database.one("SELECT * FROM memory_run_inputs WHERE run_id='next-light'")
    assert light['from_sequence']==1 and light['through_sequence']==2
    assert light['baseline_kind']=='latest_working_state'
    await agent.run(user,'D2','next-deep')
    inputs=database.one("SELECT * FROM memory_run_inputs WHERE run_id='next-deep'")
    assert inputs['from_sequence']==1 and inputs['through_sequence']==2 and inputs['baseline_run_id']=='first-deep'
    replay=next(r for r in seen if r[1]=='next-deep:replay:0')
    assert replay[2]==1  # Latest D1 had TWO notes; prior D2 baseline had ONE.
    assert len(database.rows('SELECT id FROM memory_l1 WHERE user_id=?',(user,)))==2
    assert not database.one('SELECT 1 FROM memory_l0 WHERE user_id=? AND source_id=? AND session_id IS NULL',(user,mid))


def test_baseline_cannot_resurrect_forgotten_sources(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer quiet hotels')
    fid,_=database.put_fact(user,'I prefer quiet hotels',mid,'preference.hotel',evidence='I prefer quiet hotels')
    store=MemoryStore(database);store.sync_facts(user)
    with database.connect() as c:retain_baseline(c,user,'prior',0)
    database.forget(user,str(fid));restore_baseline(database,user);store.sync_facts(user)
    assert not database.facts(user,inspect=True)
    assert not database.rows("SELECT id FROM memory_l1 WHERE user_id=? AND status='active'",(user,))


async def test_checkpoint_migration_preserves_sqlite_interrupt_parent_chain(tmp_path):
    from typing import TypedDict
    from langgraph.graph import StateGraph,START,END
    from langgraph.types import interrupt,Command
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from personal_agent.redis_checkpoints import MigratingRedisCheckpointSaver
    class State(TypedDict):value:int
    def pause(state):return {'value':state['value']+int(interrupt('Continue?'))}
    builder=StateGraph(State);builder.add_node('pause',pause);builder.add_edge(START,'pause');builder.add_edge('pause',END)
    cfg={'configurable':{'thread_id':'test-user:session:run'}}
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'old.sqlite')) as legacy:
        original=builder.compile(checkpointer=legacy)
        result=await original.ainvoke({'value':4},cfg);assert result['__interrupt__']
        migrated=MigratingRedisCheckpointSaver(fakeredis.FakeRedis(),legacy)
        resumed=builder.compile(checkpointer=migrated)
        assert (await resumed.ainvoke(Command(resume=3),cfg))['value']==7
        rows=[r async for r in migrated.alist(cfg)]
        assert len(rows)>=3 and any(r.parent_config for r in rows)


@pytest.mark.skipif(not os.environ.get('ASTER_TEST_REDIS_URL'),reason='Set a dedicated local Redis test URL')
async def test_real_redis_graph_interrupt_survives_saver_restart():
    from redis import Redis
    from typing import TypedDict
    from uuid import uuid4
    from langgraph.graph import StateGraph,START,END
    from langgraph.types import interrupt,Command
    class State(TypedDict):value:int
    def pause(state):return {'value':state['value']+int(interrupt('Continue?'))}
    client=Redis.from_url(os.environ['ASTER_TEST_REDIS_URL']);thread='verification:'+uuid4().hex
    builder=StateGraph(State);builder.add_node('pause',pause);builder.add_edge(START,'pause');builder.add_edge('pause',END)
    cfg={'configurable':{'thread_id':thread}}
    try:
        initial=builder.compile(checkpointer=RedisCheckpointSaver(client))
        assert (await initial.ainvoke({'value':2},cfg))['__interrupt__']
        restarted=builder.compile(checkpointer=RedisCheckpointSaver(client))
        assert (await restarted.ainvoke(Command(resume=5),cfg))['value']==7
    finally:
        RedisCheckpointSaver(client).delete_thread(thread);client.close()
