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
