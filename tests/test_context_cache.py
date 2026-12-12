import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from fastapi.testclient import TestClient
from personal_agent.db import Database
from personal_agent.knowledge.cache import ContextCache,MISS,TTL_SECONDS
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.security import MemorySecurity
from personal_agent import config
from test_layered_memory import fact,edge


def kernel_with_fact(database,users):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    return KnowledgeService(database),uid,sid,fid


def test_context_saved_separately_and_reused_without_retrieval(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    original=kernel.retrieval.retrieve;kernel.retrieval.retrieve=Mock(wraps=original)
    first=kernel.call('retrieve',uid,('Marriott',sid))
    second=kernel.call('retrieve',uid,('Marriott',sid))
    assert first==second and kernel.retrieval.retrieve.call_count==1
    row=database.one("SELECT * FROM memory_context_cache WHERE kind='context'")
    assert json.loads(row['payload_json'])==first and row['expires_at']-row['created_at']==360
    assert row['hit_count']==1 and row['agent']=='harness' and row['session_id']==sid


def test_expiration_is_hard_and_hits_do_not_extend_it(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    clock=[time.time()];kernel.cache.clock=lambda:clock[0]
    kernel.call('retrieve',uid,('Marriott',sid));start=clock[0]
    clock[0]+=359;kernel.call('retrieve',uid,('Marriott',sid))
    row=database.one("SELECT * FROM memory_context_cache WHERE kind='context'")
    assert row['expires_at']==start+360 and row['created_at']==start
    rebuild=Mock(wraps=kernel.retrieval.retrieve);kernel.retrieval.retrieve=rebuild
    clock[0]+=1;kernel.call('retrieve',uid,('Marriott',sid))
    assert rebuild.call_count==1 and database.one("SELECT created_at FROM memory_context_cache WHERE kind='context'")['created_at']==clock[0]


def test_cache_scope_and_query_budget_isolation(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    original=Mock(wraps=kernel.retrieval.retrieve);kernel.retrieval.retrieve=original
    for role in ['harness','travel','dining']:kernel.call('retrieve',uid,('Marriott',sid),role=role)
    second_sid=database.new_session(uid);kernel.call('retrieve',uid,('hotel',second_sid))
    kernel.call('retrieve',users[1]['id'],('hotel',None))
    kernel.call('retrieve',uid,('different topic',sid))
    kernel.call('retrieve',uid,('Marriott',sid),{'budget':256})
    assert original.call_count==7
    assert {r['agent'] for r in database.rows('SELECT agent FROM memory_context_cache')}=={'harness','travel','dining'}
    with pytest.raises(LookupError):kernel.call('retrieve',users[1]['id'],('Marriott',sid))
    with pytest.raises(TypeError):kernel.call('retrieve',uid,('Marriott',sid),{'agent':'dining'})


@pytest.mark.parametrize('change',['forget','exclusion','clear','consent'])
def test_withdrawal_immediately_invalidates_warm_cache(database,users,change):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    result=kernel.call('retrieve',uid,('Marriott',sid));assert result['notes']
    source=result['notes'][0]['source_message']
    if change=='forget':database.forget(uid,str(fid))
    elif change=='exclusion':database.execute("INSERT INTO context_exclusions VALUES(?,'Withdrawn')",(source,))
    elif change=='clear':database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(source,sid))
    else:database.execute('UPDATE users SET memory_opt_in_after=? WHERE id=?',(source,uid))
    assert not database.rows('SELECT * FROM memory_context_cache WHERE user_id=?',(uid,))
    refreshed=kernel.call('retrieve',uid,('Marriott',sid))
    assert not refreshed['notes']


def test_name_correction_invalidates_context_facts_and_profile_caches(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    mid=database.message(uid,sid,'user','My name is abc');kernel.call('legacy.save_declared_name',uid,(sid,mid))
    kernel.call('retrieve',uid,('name',sid));kernel.call('legacy.context',uid,(sid,''));kernel.call('facts',uid,('name',))
    assert len(database.rows('SELECT * FROM memory_context_cache'))>=3
    correction=database.message(uid,sid,'user','ok my name is tiger');kernel.call('legacy.save_declared_name',uid,(sid,correction))
    assert not database.rows('SELECT * FROM memory_context_cache')
    context=kernel.call('legacy.context',uid,(sid,''))
    assert next(f['text'] for f in context['long_term_facts'] if f['memory_key']=='profile.name')=="User's name is tiger."


def test_graph_and_profile_changes_invalidate_without_user_memory_version_change(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users);store=kernel.repository.store
    kernel.call('retrieve',uid,('Marriott',sid));store.snapshot(uid,'D2','cache-graph')
    old=database.one('SELECT memory_version FROM users WHERE id=?',(uid,))['memory_version']
    store.save_edge(uid,'cache-graph',edge(['fact:'+str(fid)]))
    assert database.one('SELECT memory_version FROM users WHERE id=?',(uid,))['memory_version']==old
    assert not database.rows("SELECT * FROM memory_context_cache WHERE kind='context'")
    assert kernel.call('retrieve',uid,('Marriott',sid))['graph']
    store.save_profile(uid,'cache-graph','Prefers Marriott hotels',['fact:'+str(fid)])
    assert not database.rows("SELECT * FROM memory_context_cache WHERE kind='context'")
    assert kernel.call('retrieve',uid,('Marriott',sid))['profile']=='Prefers Marriott hotels'


def test_validity_boundary_shortens_ttl_even_without_a_write_at_expiration(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users);kernel.repository.store.sync_facts(uid)
    expiry=time.time()+30
    database.execute('UPDATE memory_l1_metadata SET valid_until=? WHERE note_id=?',(expiry,'fact:'+str(fid)))
    kernel.call('retrieve',uid,('Marriott',sid))
    assert database.one("SELECT expires_at FROM memory_context_cache WHERE kind='context'")['expires_at']==expiry


async def test_async_cache_skips_embeddings_and_builder_on_second_request(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    retrieve=AsyncMock(wraps=kernel.retrieval.aretrieve);kernel.retrieval.aretrieve=retrieve
    first=await kernel.acall('retrieve',uid,('Marriott',sid))
    second=await kernel.acall('retrieve',uid,('Marriott',sid))
    assert first==second and retrieve.await_count==1


async def test_identical_requests_share_one_inflight_build(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    original=kernel.retrieval.aretrieve
    async def delayed(*args,**kwargs):await asyncio.sleep(.03);return await original(*args,**kwargs)
    retrieve=AsyncMock(side_effect=delayed);kernel.retrieval.aretrieve=retrieve
    first,second=await asyncio.gather(kernel.acall('retrieve',uid,('Marriott',sid)),kernel.acall('retrieve',uid,('Marriott',sid)))
    assert first==second and retrieve.await_count==1
    first['notes'].clear();assert second['notes']


async def test_change_during_model_await_cannot_publish_stale_cache(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    original=kernel.retrieval.aretrieve;started=asyncio.Event();release=asyncio.Event()
    async def delayed(*args,**kwargs):
        result=await original(*args,**kwargs);started.set();await release.wait();return result
    kernel.retrieval.aretrieve=delayed
    pending=asyncio.create_task(kernel.acall('retrieve',uid,('Marriott',sid)))
    await started.wait();database.forget(uid,str(fid));release.set();await pending
    assert not database.rows("SELECT * FROM memory_context_cache WHERE kind='context'")


async def test_repeated_question_in_topic_suffix_reuses_same_context(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    wrapped=AsyncMock(wraps=kernel.retrieval.aretrieve);kernel.retrieval.aretrieve=wrapped
    first=await kernel.acall('retrieve',uid,('what is my name my name is abc',sid),{'current_request':'what is my name'})
    second=await kernel.acall('retrieve',uid,('what is my name my name is abc what is my name',sid),{'current_request':'what is my name'})
    assert first==second and wrapped.await_count==1


def test_reopen_retains_only_unexpired_cache_and_cleanup_removes_expired_rows(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users);kernel.call('retrieve',uid,('Marriott',sid))
    reopened=KnowledgeService(Database(database.path));retrieve=Mock(side_effect=AssertionError('Cache should survive restart'))
    reopened.retrieval.retrieve=retrieve;assert reopened.call('retrieve',uid,('Marriott',sid))['notes']
    database.execute('UPDATE memory_context_cache SET expires_at=0')
    assert reopened.cache.purge()==1 and not database.rows('SELECT * FROM memory_context_cache')


def test_startup_cleanup_and_http_cache_usage(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users);kernel.call('retrieve',uid,('expired',sid))
    database.execute('UPDATE memory_context_cache SET expires_at=0')
    security=MemorySecurity(config.RUNTIME);app=create_app(kernel)
    with TestClient(app,base_url='https://memory.test') as client:
        assert not database.rows('SELECT * FROM memory_context_cache')
        assert not app.state.context_cache_task.done()
        for _ in range(2):
            response=client.post('/v1/retrieve',headers=security.headers(uid),json={'args':['Marriott',sid]})
            assert response.status_code==200 and response.json()['notes']
        assert database.one("SELECT hit_count FROM memory_context_cache WHERE kind='context'")['hit_count']==1
        assert client.get('/health').json()['context_cache']['ttl_seconds']==360


def test_warm_legacy_context_uses_cached_facts_and_profile_without_long_term_reads(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users);first=kernel.call('legacy.context',uid,(sid,''))
    database.facts=Mock(side_effect=AssertionError('Facts should come from the hot-memory table'))
    second=kernel.call('legacy.context',uid,(sid,''))
    assert second['long_term_facts']==first['long_term_facts']
    assert {r['kind'] for r in database.rows('SELECT kind FROM memory_context_cache')}=={'facts','legacy_profile'}


async def test_new_generation_does_not_join_old_inflight_result(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    original=kernel.retrieval.aretrieve;started=asyncio.Event();release=asyncio.Event();calls=[0]
    async def build(*args,**kwargs):
        calls[0]+=1;number=calls[0];result=await original(*args,**kwargs)
        if number==1:started.set();await release.wait()
        return result
    kernel.retrieval.aretrieve=build
    first=asyncio.create_task(kernel.acall('retrieve',uid,('Marriott',sid)))
    await started.wait();database.forget(uid,str(fid))
    second=await kernel.acall('retrieve',uid,('Marriott',sid))
    assert second['notes']==[] and calls[0]==2
    release.set();await first
    cached=await kernel.acall('retrieve',uid,('Marriott',sid))
    assert cached['notes']==[] and calls[0]==2


def test_published_ontology_change_invalidates_every_user_cache(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    kernel.call('retrieve',uid,('Marriott',sid));kernel.call('retrieve',users[1]['id'],('hotel',None))
    schema=database.one('SELECT schema_json FROM ontology_versions WHERE id=1')['schema_json']
    database.execute('INSERT INTO ontology_versions(parent_id,schema_json,created,proposal_id) VALUES(1,?,?,NULL)',(schema,time.time()))
    assert not database.rows('SELECT * FROM memory_context_cache')
    assert kernel.call('retrieve',uid,('Marriott',sid))['ontology_version']==2


def test_corrupt_cache_row_is_discarded_and_rebuilt(database,users):
    kernel,uid,sid,fid=kernel_with_fact(database,users)
    expected=kernel.call('retrieve',uid,('Marriott',sid))
    database.execute("UPDATE memory_context_cache SET payload_json='invalid json'")
    assert kernel.call('retrieve',uid,('Marriott',sid))==expected
