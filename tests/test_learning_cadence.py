"""Snapshot consistency, cadence, cache freshness and shared-memory isolation."""
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from personal_agent.dreaming_agents import DreamingAgent,MemoryService
from personal_agent.layered_memory import MemoryStore
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.cadence import INTERVAL,pending_through
from personal_agent.knowledge.agent_memory import contribute,retrieve
from test_layered_memory import DreamModel,call,note,edge,fact


def script(mid):
    return [call('read_memory_batch',{},'read'),call('review_experiences',{'reviews':[{'episode_id':1,'notes':[note(mid)]}]},'notes'),
        call('read_memory_batch',{},'incremental'),call('propose_relationship',{'edge':edge(['fact:1'])},'edge'),
        call('propose_profile',{'summary':'User prefers Marriott hotels','note_ids':['fact:1']},'profile'),
        call('finish_dream',{},'finish'),AIMessage(content='Complete')]


def test_prompt_is_l0_before_any_dream_and_is_idempotent(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','My name is Rowan')
    kernel=KnowledgeService(database)
    kernel.call('legacy.save_declared_name',uid,(sid,mid))
    row=database.one("SELECT * FROM memory_l0 WHERE source_id=? AND kind='message'",(mid,))
    assert json.loads(row['payload'])['text']=='My name is Rowan'
    kernel.call('legacy.save_declared_name',uid,(sid,mid))
    assert len(database.rows("SELECT id FROM memory_l0 WHERE source_id=? AND kind='message'",(mid,)))==1
    assert not database.one("SELECT * FROM memory_outbox WHERE source_id=? AND kind='message'",(mid,))
    foreign=database.new_session(users[1]['id'])
    with pytest.raises(LookupError):kernel.call('legacy.save_declared_name',uid,(foreign,mid))


def test_active_run_does_not_block_d1_and_daily_target_is_frozen(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    now=time.time();database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',300,0)",(uid,))
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('active',?,?,'running',?)",(uid,sid,now))
    service=MemoryService(database,None);job=service.due(now)[0]
    assert job['stage']=='D1';target=job['through_sequence']
    database.message(uid,sid,'user','Add breakfast')
    assert service.due(now+1)[0]['through_sequence']==target
    assert pending_through(database,uid,target)
    database.execute('UPDATE memory_learning_cycles SET next_light_at=? WHERE user_id=?',(now+300,uid))
    # Daily catch-up continues even though the ordinary five-minute timer is later.
    assert service.due(now+1)[0]['stage']=='D1'


def test_active_d1_interval_does_not_reset_on_each_message(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);database.message(uid,sid,'user','I like quiet hotels')
    now=time.time();database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',300,-1)",(uid,))
    database.execute('UPDATE memory_learning_cycles SET next_light_at=? WHERE user_id=?',(now+300,uid))
    service=MemoryService(database,None)
    assert service.due(now)==[]
    database.message(uid,sid,'user','And a gym')
    assert service.due(now+299)==[]
    assert service.due(now+300)[0]['stage']=='D1'
    assert INTERVAL==300


@pytest.mark.parametrize('correction',[False,True])
async def test_atomic_d1_handles_foreground_turns_and_rejects_newer_corrections(database,users,correction):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    observed=[]
    class ConcurrentModel(DreamModel):
        def _generate(self,messages,stop=None,run_manager=None,**kwargs):
            if self.i==3:
                # Extraction happened in the private snapshot, not the live DB.
                observed.append(database.rows('SELECT * FROM memory_l1 WHERE user_id=?',(uid,)))
                fresh=database.message(uid,sid,'user','Actually I prefer Hilton hotels' if correction else 'Two rooms please')
                if correction:database.put_fact(uid,'User prefers Hilton hotels',fresh,'preference.hotel_brand',evidence='I prefer Hilton hotels')
                if not correction:database.execute('UPDATE memory_active_registry SET context_version=context_version+1')
                # Concurrent fact IDs allocated for another user must not collide.
                other=users[1]['id'];osid=database.new_session(other);omid=database.message(other,osid,'user','My favorite color is green')
                database.put_fact(other,'Favorite color is green',omid,'preference.color',evidence='My favorite color is green')
            return super()._generate(messages,stop=stop,run_manager=run_manager,**kwargs)
    model=ConcurrentModel(responses=script(mid));agent=DreamingAgent(database,model)
    if correction:
        with pytest.raises(ValueError,match='correction|memory changed'):await agent.run(uid,'D1','atomic')
        assert not database.rows('SELECT * FROM memory_l2_edges WHERE user_id=?',(uid,))
        assert not database.rows('SELECT * FROM memory_episode_reviews WHERE run_id=?',('atomic',))
        assert 'Hilton' in database.facts(uid,inspect=True)[0]['text']
    else:
        result=await agent.run(uid,'D1','atomic')
        assert result['published']
        assert database.one('SELECT summary FROM memory_l3 WHERE user_id=?',(uid,))
        edges=database.rows('SELECT * FROM memory_l2_edges WHERE user_id=?',(uid,));assert edges
        n=database.one('SELECT * FROM memory_l1 WHERE user_id=?',(uid,))
        assert n['id']=='fact:2' and n['source_fact']==2
        assert json.loads(database.one('SELECT note_ids FROM memory_l3 WHERE user_id=?',(uid,))['note_ids'])==['fact:2']
        assert database.one("SELECT state FROM memory_dream_runs WHERE id='atomic'")['state']=='completed'
    assert observed==[[]]
    assert database.one('SELECT COUNT(*) n FROM messages WHERE session_id=?',(sid,))['n']==2


def test_agent_memory_contains_only_supported_thresholded_categories(database,users):
    for index,owner in enumerate(users[:3]):
        uid=owner['id'];_,mid,fid=fact(database,uid)
        store=MemoryStore(database);job='shared-'+str(index);store.snapshot(uid,'D2',job)
        store.save_edge(uid,job,edge(['fact:'+str(fid)]))
        store.save_profile(uid,job,'User prefers Marriott hotels',['fact:'+str(fid)])
        database.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job))
        contribute(database,uid,job)
        shared=retrieve(database,uid,'Find a hotel')
        if index<2:assert shared is None
    assert shared and shared['notes'] and shared['graph'] and shared['profile']
    encoded=json.dumps(shared)
    assert 'Marriott' not in encoded and all(u['id'] not in encoded for u in users)
    assert 'not a preference of the current user' in encoded
    other=users[3]['id']
    database.execute("UPDATE memory_active_registry SET tenant_id='other-tenant' WHERE user_id=?",(other,))
    assert retrieve(database,other,'Find a hotel') is None
    uid=users[0]['id'];database.forget(uid,'all')
    assert retrieve(database,users[1]['id'],'Find a hotel') is None


async def test_daily_d2_finishes_all_graph_batches_before_marking_day_complete(database,users):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    uid=users[0]['id'];sid=database.new_session(uid)
    text='; '.join('Find hotel option '+str(i) for i in range(15))
    mid=database.message(uid,sid,'user',text);store=MemoryStore(database)
    store.snapshot(uid,'D1','extract')
    ids=[store.save_note(uid,'extract',note(mid,text='User requests hotel option '+str(i),evidence='Find hotel option '+str(i),kind='plan',durable=False,memory_key='plan.option_'+str(i))) for i in range(15)]
    store.review_episode(uid,'extract',1,note_ids=ids)
    database.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id='extract'",(time.time(),))
    database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',300,0)",(uid,))
    service=MemoryService(database,None)
    job=service.due()[0];assert job['stage']=='D2'
    responses=[]
    for count in [12,3]:
        reviews=[{'note_id':'n'+str(i+1),'reason':'This is a scoped request without a supported graph assertion.','relationships':[]} for i in range(count)]
        responses += [call('read_memory_batch',{},'read'),call('review_graph_notes',{'reviews':reviews},'review'),
            call('explain_profile_skip',{'reason':'Only current-session tasks exist; no durable facts or cross-chat patterns qualify.'},'skip'),call('finish_dream',{},'finish'),AIMessage(content='Done')]
    service.agents.model=DreamModel(responses=responses)
    await service.agents.run(uid,'D2',job['job_id'])
    row=database.one('SELECT deep_day FROM memory_learning_cycles WHERE user_id=?',(uid,))
    assert row['deep_day']
    assert service.due()==[]


def test_exhausted_d1_recovery_is_per_user_bounded_and_preserves_pending_sources(database,users):
    from personal_agent.knowledge.cadence import retry_job
    from personal_agent.knowledge.storage import StorageDesign
    now=time.time();service=MemoryService(database,None)
    for index,owner in enumerate(users[:3]):
        uid=owner['id'];sid=database.new_session(uid)
        database.message(uid,sid,'user','I prefer quiet hotels')
        database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',300,-1)",(uid,))
        database.execute('UPDATE memory_learning_cycles SET next_light_at=? WHERE user_id=?',(now-1,uid))
    original=service.due(now);assert len(original)==3
    for job in original:
        service.store.snapshot(job['user_id'],'D1',job['job_id'])
        database.execute("UPDATE memory_dream_runs SET state='failed',attempts=3,completed=?,error='model_call_budget' WHERE id=?",(now-301,job['job_id']))
    recovered=service.due(now);assert len(recovered)==3
    for old,new in zip(original,recovered):
        assert new['job_id']==old['job_id']+':retry:1'
        assert pending_through(database,new['user_id'],new['through_sequence'])
        assert database.one('SELECT attempts FROM memory_dream_runs WHERE id=?',(old['job_id'],))['attempts']==3
    first=recovered[0];uid=first['user_id']
    service.store.snapshot(uid,'D1',first['job_id'])
    database.execute("UPDATE memory_dream_runs SET state='failed',attempts=3,completed=? WHERE id=?",(now-301,first['job_id']))
    assert retry_job(database,original[0]['job_id'],now) is None  # 10-minute recovery cooldown
    assert retry_job(database,original[0]['job_id'],now+300)==original[0]['job_id']+':retry:2'
    # A D2/user lease still excludes that user while everyone else can proceed.
    lease=StorageDesign(database).acquire(uid,first['job_id'],now)
    assert lease
    assert all(j['user_id']!=uid for j in service.due(now+1))


def test_completed_job_identity_does_not_consume_newly_pending_replay(database,users):
    from personal_agent.knowledge.cadence import retry_job
    uid=users[0]['id'];sid=database.new_session(uid);database.message(uid,sid,'user','I prefer quiet hotels')
    # A new user's first D1 becomes due five minutes after activity.
    service=MemoryService(database,None);job=service.due(time.time()+301)[0]
    service.store.snapshot(uid,'D1',job['job_id'])
    database.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job['job_id']))
    assert pending_through(database,uid,job['through_sequence'])
    assert retry_job(database,job['job_id'],time.time())==job['job_id']+':retry:1'


def test_graceful_shutdown_resumes_without_model_failure_cooldown(database,users):
    from personal_agent.knowledge.cadence import retry_job
    uid=users[0]['id'];sid=database.new_session(uid);database.message(uid,sid,'user','I prefer quiet hotels')
    service=MemoryService(database,None);job=service.due(time.time()+301)[0]
    service.store.snapshot(uid,'D1',job['job_id']);now=time.time()
    database.execute("UPDATE memory_dream_runs SET state='failed',attempts=1,error='CancelledError',completed=? WHERE id=?",(now,job['job_id']))
    assert retry_job(database,job['job_id'],now+1)==job['job_id']


async def test_context_only_d1_completes_without_asking_model_to_review_assistant_output(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'assistant','An assistant suggestion is not a user preference')
    model=DreamModel(responses=[]);agent=DreamingAgent(database,model)
    result=await agent.run(uid,'D1','context-only')
    assert result['published'] and result['model_calls']==0
    assert not database.rows('SELECT * FROM memory_l1 WHERE user_id=?',(uid,))
    assert not agent.store.episodes(uid)
    assert database.one('SELECT light_processed_sequence n FROM memory_active_registry WHERE user_id=?',(uid,))['n']>0
    assert database.one("SELECT state FROM memory_dream_runs WHERE id='context-only'")['state']=='completed'


async def test_extraction_input_is_scoped_and_repeated_context_review_does_not_block_user_notes(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    assistant=database.message(uid,sid,'assistant','Consider a different hotel brand')
    store=MemoryStore(database);episodes=store.episodes(uid)
    other_sid=database.new_session(uid);other_mid=database.message(uid,other_sid,'user','I prefer Marriott hotels')
    store.enqueue(uid,other_sid,'travel',note(other_mid))
    store.enqueue(uid,sid,'travel',note(mid))
    user_episode=next(e for e in episodes if e['source_id']==mid);assistant_episode=next(e for e in episodes if e['source_id']==assistant)
    responses=script(mid)
    responses[1]=call('review_experiences',{'reviews':[
        {'episode_id':assistant_episode['id'],'notes':[],'category':'assistant_context','reason':'Assistant suggestions are not user evidence.'},
        {'episode_id':user_episode['id'],'notes':[note(mid)]}]},'notes')
    class InspectBatch(DreamModel):
        def _generate(self,messages,stop=None,run_manager=None,**kwargs):
            if self.i==1:
                payload=json.loads(next(m.content for m in reversed(messages) if getattr(m,'name',None)=='read_memory_batch'))
                assert [e['id'] for e in payload['episodes']]==[user_episode['id']]
                assert [n['source_message'] for n in payload['candidate_notes']]==[mid]
            return super()._generate(messages,stop=stop,run_manager=run_manager,**kwargs)
    agent=DreamingAgent(database,InspectBatch(responses=responses))
    result=await agent.run(uid,'D1','idempotent-context',episode_ids=[e['id'] for e in episodes])
    assert result['published'] and [e['source_id'] for e in store.episodes(uid)]==[other_mid]
    assert database.one('SELECT * FROM memory_l1 WHERE user_id=? AND source_message=?',(uid,mid))
    assert not database.one('SELECT * FROM memory_l1 WHERE user_id=? AND source_message=?',(uid,assistant))


async def test_wrong_source_feedback_supplies_canonical_evidence_for_repair(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    responses=script(mid)
    responses.insert(1,call('review_experiences',{'reviews':[{'episode_id':1,'notes':[note(mid+1,source_episode=1)]}]},'wrong-source'))
    class InspectRepair(DreamModel):
        def _generate(self,messages,stop=None,run_manager=None,**kwargs):
            if self.i==2:
                result=json.loads(next(m.content for m in reversed(messages) if getattr(m,'name',None)=='review_experiences'))
                assert result['results'][0]['status']=='rejected'
                assert result['results'][0]['source']['source_id']==mid
                assert json.loads(result['unreviewed_episodes'][0]['payload'])['text']=='I prefer Marriott hotels'
            return super()._generate(messages,stop=stop,run_manager=run_manager,**kwargs)
    result=await DreamingAgent(database,InspectRepair(responses=responses)).run(uid,'D1','repair-citation')
    assert result['published']
    assert database.one('SELECT source_message FROM memory_l1 WHERE user_id=?',(uid,))['source_message']==mid


async def test_legacy_failed_reviews_cannot_hide_pending_l0_from_recovery(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    store=MemoryStore(database);store.snapshot(uid,'D1','legacy-failure')
    store.review_episode(uid,'legacy-failure',1,category='temporary',reason='Uncommitted legacy review')
    database.execute("UPDATE memory_dream_runs SET state='failed',attempts=3,error='CancelledError',completed=? WHERE id='legacy-failure'",(time.time()-1000,))
    assert pending_through(database,uid,1)
    assert [e['id'] for e in store.episodes(uid)]==[1]
    result=await DreamingAgent(database,DreamModel(responses=script(mid))).run(uid,'D1','recover-legacy-review')
    assert result['published']
    assert not pending_through(database,uid,1)
    assert database.one('SELECT run_id FROM memory_episode_reviews WHERE episode_id=1')['run_id']=='recover-legacy-review'


def test_review_replacement_still_rejects_foreign_owner_collisions():
    import sqlite3
    from personal_agent.knowledge.publication import _sync
    with sqlite3.connect(':memory:') as live,sqlite3.connect(':memory:') as shadow:
        for connection in (live,shadow):
            connection.row_factory=sqlite3.Row
            connection.execute('CREATE TABLE reviews(id INTEGER PRIMARY KEY,user_id TEXT,run_id TEXT,value TEXT)')
        live.execute("INSERT INTO reviews VALUES(1,'other-user','old','unrelated private review')")
        shadow.execute("INSERT INTO reviews VALUES(1,'owner','new','validated replacement')")
        with pytest.raises(ValueError,match='Foreign publication ID collision'):
            _sync(live,shadow,'reviews','user_id=? AND run_id=?',('owner','new'),replace_owned=True)
        assert live.execute('SELECT value FROM reviews').fetchone()[0]=='unrelated private review'
        live.execute("UPDATE reviews SET user_id='owner'")
        _sync(live,shadow,'reviews','user_id=? AND run_id=?',('owner','new'),replace_owned=True)
        assert live.execute('SELECT run_id,value FROM reviews').fetchone()[:]==('new','validated replacement')
