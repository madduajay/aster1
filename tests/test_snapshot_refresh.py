"""Ready D1 snapshots keep cache refills off the model path without losing coverage."""
import asyncio
import json
import time
from unittest.mock import AsyncMock,Mock

import fakeredis
import pytest

from personal_agent.harness_memory import HarnessCache,HarnessMemory
from personal_agent.memory_client import MemoryGateway
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.versions import view,build_payloads,build_learning_payloads,privacy_guard
from test_versioned_memory import broad,payload,publish


def defer(db,user,contexts):
    row=db.one('SELECT p.* FROM memory_publications p JOIN memory_publication_heads h ON h.user_id=p.user_id AND h.version=p.version WHERE p.user_id=?',(user,))
    guard=json.loads(row['guard_json']);guard['deferred_contexts']={cid:'invalid_selection' for cid in contexts}
    db.execute('UPDATE memory_publications SET guard_json=? WHERE user_id=? AND version=?',(json.dumps(guard),user,row['version']))


@pytest.mark.parametrize('redis_backend',[False,True])
@pytest.mark.parametrize('user_index',[0,-1])
async def test_ttl_refresh_keeps_every_ready_context_and_watermark_without_model_calls(database,users,redis_backend,user_index):
    user=users[user_index]['id'];rows=[broad(database,user,t) for t in ['Dining','Travel','Benefits']]
    publish(database,user,{r['id']:payload(r['state_json']) for r in rows})
    sid=database.new_session(user);mid=database.message(user,sid,'user','Dining')
    marks={sid:{'through_turn':1,'through_message_id':mid,'through_event_sequence':1}}
    database.execute('UPDATE memory_context_versions SET coverage_json=? WHERE user_id=?',(json.dumps(marks),user))
    kernel=KnowledgeService(database);kernel.retrieval.aretrieve=AsyncMock(side_effect=AssertionError('Published reads must not invoke models'))
    gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    clock=[time.time()];cache=HarnessCache(database,fakeredis.FakeRedis() if redis_backend else None)
    harness=HarnessMemory(database,gateway,cache,lambda:clock[0]);ids=[r['id'] for r in rows]
    first,_=await harness.refresh(user,ids)
    clock[0]=first['next_check_at']+1
    refreshed,hit=await harness.refresh(user,ids)
    assert not hit and refreshed['not_modified'] and refreshed['head_version']==1
    assert {r['context_id'] for r in refreshed['contexts']}==set(ids)
    assert all(r['watermarks']==marks for r in refreshed['contexts'])
    assert refreshed['refresh']['materialized_context_ids']==[]
    kernel.retrieval.aretrieve.assert_not_awaited()


async def test_legacy_failed_new_snapshot_does_not_revoke_previous_valid_payload(database,users):
    user=users[0]['id'];a=broad(database,user);b=broad(database,user,'Travel')
    publish(database,user,{a['id']:payload('Validated Dining'),b['id']:payload('Validated Travel')})
    defer(database,user,[a['id']])
    kernel=KnowledgeService(database);kernel.retrieval.aretrieve=AsyncMock(side_effect=AssertionError('Do not repeat a failed newer selection on a cache read'))
    gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    harness=HarnessMemory(database,gateway,HarnessCache(database,fakeredis.FakeRedis()))
    first,hit=await harness.refresh(user,[a['id']]);second,hit=await harness.refresh(user,[a['id']])
    assert hit and first==second and first['head_version']==1
    assert next(r for r in first['contexts'] if r['context_id']==a['id'])['memory']['profile']=='Validated Dining'
    assert first['deferred_contexts'][a['id']]=='invalid_selection'
    kernel.retrieval.aretrieve.assert_not_awaited()


async def test_first_encounter_builds_only_required_context_and_preserves_other_snapshots(database,users):
    user=users[0]['id'];a=broad(database,user);b=broad(database,user,'Travel');new=broad(database,user,'Benefits');other=broad(database,user,'Shopping')
    publish(database,user,{a['id']:payload('Dining'),b['id']:payload('Travel')})
    old=[dict(r) for r in database.rows('SELECT * FROM memory_context_versions WHERE user_id=?',(user,))]
    kernel=KnowledgeService(database);kernel.retrieval.aretrieve=AsyncMock(return_value=payload('Validated benefits'))
    result=await view(kernel,user,required_contexts=[new['id']])
    assert kernel.retrieval.aretrieve.await_count==1
    assert kernel.retrieval.aretrieve.call_args.args[1]==new['retrieval_query']
    assert set(result['manifest'])=={a['id'],b['id'],new['id']}
    assert other['id'] in result['unavailable_context_ids']
    assert result['manifest'][a['id']]==result['manifest'][b['id']]==1
    assert [r for r in database.rows('SELECT * FROM memory_context_versions WHERE user_id=? AND version=1',(user,))]==old
    foreign=broad(database,users[1]['id'])
    with pytest.raises(PermissionError):await view(kernel,user,required_contexts=[foreign['id']])


async def test_d1_prepares_all_contexts_and_retries_only_failed_contexts(database,users):
    user=users[0]['id'];rows=[broad(database,user,t) for t in ['Dining','Travel','Benefits']];calls=[]
    kernel=KnowledgeService(database)
    async def retrieve(owner,query,*args,**kwargs):
        calls.append(query)
        if query==rows[0]['retrieval_query'] and calls.count(query)==1:
            return {**payload(),'selection':{'reason':'invalid_selection'}}
        return payload('Validated '+query)
    kernel.retrieval.aretrieve=AsyncMock(side_effect=retrieve)
    values,deferred=await build_learning_payloads(kernel,user)
    assert not deferred and set(values)=={r['id'] for r in rows}
    assert calls.count(rows[0]['retrieval_query'])==2
    assert all(calls.count(r['retrieval_query'])==1 for r in rows[1:])


async def test_failed_d1_snapshot_validation_cannot_advance_head(database,users):
    user=users[0]['id'];a=broad(database,user);publish(database,user,{a['id']:payload('Prior validated snapshot')})
    kernel=KnowledgeService(database);kernel.retrieval.aretrieve=AsyncMock(return_value={**payload(),'selection':{'reason':'invalid_selection'}})
    with pytest.raises(ValueError,match='snapshots incomplete'):await build_learning_payloads(kernel,user)
    assert kernel.retrieval.aretrieve.await_count==2
    assert database.one('SELECT version FROM memory_publication_heads WHERE user_id=?',(user,))['version']==1


async def test_newer_d1_publication_wins_over_inflight_context_materialization(database,users):
    user=users[0]['id'];a=broad(database,user);new=broad(database,user,'Travel')
    publish(database,user,{a['id']:payload('Dining')})
    entered=asyncio.Event();release=asyncio.Event();kernel=KnowledgeService(database)
    async def retrieve(*args,**kwargs):
        entered.set();await release.wait();return payload('Reader result that must be discarded')
    kernel.retrieval.aretrieve=AsyncMock(side_effect=retrieve)
    task=asyncio.create_task(view(kernel,user,required_contexts=[new['id']]))
    await asyncio.wait_for(entered.wait(),1)
    publish(database,user,{new['id']:payload('New D1 result')});release.set()
    result=await task
    assert result['head_version']==2 and result['refresh']['publication_race_retries']==1
    assert kernel.retrieval.aretrieve.await_count==1
    assert next(r for r in result['contexts'] if r['context_id']==new['id'])['memory']['profile']=='New D1 result'
    assert not database.one("SELECT 1 FROM memory_publications WHERE user_id=? AND stage='context_refresh'",(user,))


async def test_preparation_settles_generation_before_network_work(database,users):
    user=users[0]['id'];a=broad(database,user);kernel=KnowledgeService(database);calls=[]
    original=kernel.prepare_contexts
    def prepare(owner,queries):
        calls.append(queries);original(owner,queries)
        database.execute('UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id=?',(owner,))
    kernel.prepare_contexts=prepare;kernel.retrieval.aretrieve=AsyncMock(return_value=payload('Validated memory'))
    result=await view(kernel,user,required_contexts=[a['id']])
    assert len(calls)==1 and kernel.retrieval.aretrieve.await_count==1
    assert result['refresh']['generation_retries']==0


async def test_context_builds_are_bounded_and_keep_request_scoped_diagnostics(database,users,monkeypatch):
    from personal_agent.knowledge.diagnostics import collector
    monkeypatch.setattr('personal_agent.knowledge.diagnostics.enabled',lambda:True)
    user=users[0]['id'];rows=[broad(database,user,'Topic '+str(i)) for i in range(5)]
    kernel=KnowledgeService(database);active=0;maximum=0
    async def retrieve(owner,query,*args,**kwargs):
        nonlocal active,maximum
        active+=1;maximum=max(maximum,active);collector.get()['query_marker']=query
        await asyncio.sleep(.01)
        assert collector.get()['query_marker']==query
        active-=1;return payload(query)
    kernel.retrieval.aretrieve=AsyncMock(side_effect=retrieve)
    result=await build_payloads(kernel,user)
    assert maximum==2 and len(result)==5 and kernel.retrieval.aretrieve.await_count==5
    assert all(result[r['id']]['_eval_trace_data']['query_marker']==r['retrieval_query'] for r in rows)


async def test_expiry_and_privacy_changes_still_require_fresh_validation(database,users):
    user=users[0]['id'];a=broad(database,user);b=broad(database,user,'Travel')
    publish(database,user,{a['id']:payload('Old Dining'),b['id']:payload('Old Travel')})
    database.execute('UPDATE memory_context_versions SET valid_until=0 WHERE user_id=? AND context_id=?',(user,a['id']))
    kernel=KnowledgeService(database);kernel.retrieval.aretrieve=AsyncMock(return_value=payload('Validated new memory'))
    result=await view(kernel,user,required_contexts=[a['id']]);assert kernel.retrieval.aretrieve.await_count==1
    assert next(r for r in result['contexts'] if r['context_id']==a['id'])['memory']['profile']=='Validated new memory'
    database.execute('UPDATE users SET memory_version=memory_version+1 WHERE id=?',(user,))
    result=await view(kernel,user,required_contexts=[a['id']])
    assert set(result['manifest'])=={a['id']} and b['id'] in result['unavailable_context_ids']
    assert kernel.retrieval.aretrieve.await_count==2


async def test_d1_snapshot_failure_keeps_live_l0_delta_and_prior_publication(database,users,monkeypatch):
    from personal_agent.dreaming_agents import DreamingAgent
    from personal_agent.layered_memory import MemoryStore
    from personal_agent.knowledge.storage import StorageDesign,worker_lease
    user=users[0]['id'];a=broad(database,user);publish(database,user,{a['id']:payload('Prior validated snapshot')})
    sid=database.new_session(user);mid=database.message(user,sid,'user','I like quiet dining')
    async def worker(self,owner,stage,job,episode_ids=None,note_ids=None):
        captured=self.store.snapshot(owner,stage,job,episode_ids,note_ids)
        storage=StorageDesign(self.db);lease=storage.acquire(owner,job);worker_lease.set((job,lease))
        for event in captured['episodes']:
            self.store.review_episode(owner,job,event['id'],category='reviewed',reason='No new persistent fact in this fixture.')
        with self.db.connect() as c:
            c.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job))
            storage.complete(c,owner,job)
        return {'status':'completed'}
    monkeypatch.setattr(DreamingAgent,'_run',worker)
    monkeypatch.setattr('personal_agent.knowledge.versions.build_learning_payloads',AsyncMock(side_effect=ValueError('Memory snapshots incomplete; retry learning publication')))
    with pytest.raises(ValueError,match='snapshots incomplete'):
        await DreamingAgent(database,object()).run(user,'D1','incomplete-snapshot')
    assert database.one('SELECT version FROM memory_publication_heads WHERE user_id=?',(user,))['version']==1
    assert mid in [r['source_id'] for r in MemoryStore(database).episodes(user)]
    assert database.one("SELECT error FROM memory_dream_runs WHERE id='incomplete-snapshot'")['error']=='snapshot_incomplete'
