"""A–C SQLite design: migration, evidence, tenant boundaries and fenced processing."""
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from personal_agent.db import Database
from personal_agent.knowledge.storage import StorageDesign, migrate, customer_prefix, worker_lease, publish_summaries
from personal_agent.knowledge.repository import SQLiteRepository
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.security import MemorySecurity
from personal_agent.layered_memory import MemoryStore
from test_layered_memory import fact, edge


def graph_fixture(db,user,run='graph'):
    _,_,fid=fact(db,user)
    store=MemoryStore(db);store.snapshot(user,'D2',run)
    nid='fact:'+str(fid);eid=store.save_edge(user,run,edge([nid]))
    return store,nid,eid


def test_logical_tables_and_excluded_scope(database):
    tables={r['name'] for r in database.rows("SELECT name FROM sqlite_master WHERE name LIKE 'aster_%'")}
    assert len(tables)==14
    assert {'aster_l0_raw_memory','aster_l3_curated_summary','aster_dreaming_execution','aster_ontology_rules'}<=tables
    assert not any(any(word in name for word in ('enterprise','world','proactive','governance','audit')) for name in tables)


def test_durable_per_user_sequences_and_restart(database,users):
    a,b=[u['id'] for u in users[:2]]
    for uid in (a,b,a):
        sid=database.new_session(uid);database.message(uid,sid,'user','Hello')
    store=MemoryStore(database);store.drain();store.drain()
    assert [r['ingest_sequence'] for r in database.rows('SELECT * FROM aster_l0_raw_memory WHERE user_id=? ORDER BY ingest_sequence',(a,))]==[1,2]
    Database(database.path)
    sid=database.new_session(a);database.message(a,sid,'user','Another prompt');store.drain()
    assert database.one('SELECT latest_committed_sequence FROM memory_active_registry WHERE user_id=?',(a,))['latest_committed_sequence']==3
    assert database.one('SELECT latest_committed_sequence FROM memory_active_registry WHERE user_id=?',(b,))['latest_committed_sequence']==1
    assert customer_prefix(a)==customer_prefix(a) and customer_prefix('a#b')!=customer_prefix('a')+'#b'


def test_sequence_allocation_serializes_concurrent_drains(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    for i in range(15):database.message(uid,sid,'user','Prompt '+str(i))
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lambda _:MemoryStore(database).drain(),range(3)))
    seq=[r['ingest_sequence'] for r in database.rows('SELECT ingest_sequence FROM memory_l0_records WHERE user_id=? ORDER BY ingest_sequence',(uid,))]
    assert seq==list(range(1,16))


def test_reverse_alias_indexes_are_transactional_and_private(database,users):
    a,b=[u['id'] for u in users[:2]]
    store,nid,eid=graph_fixture(database,a)
    design=StorageDesign(database)
    marriott=design.resolve(a,'HotelBrand',' MARRIOTT ')[0]
    assert design.resolve(b,'HotelBrand','Marriott')==[]
    assert design.incoming(a,marriott['id'],[nid])[0]['id']==eid
    assert design.incoming(b,marriott['id'],[nid])==[]
    assert design.incoming(a,marriott['id'],[])==[]
    database.execute('UPDATE memory_l2_edges SET valid_until=? WHERE id=?',(time.time()-1,eid))
    assert not design.incoming(a,marriott['id'],[nid])
    database.execute('DELETE FROM memory_l2_edges WHERE id=?',(eid,))
    assert not database.rows('SELECT * FROM memory_l2_reverse_edges')
    assert not design.resolve(a,'HotelBrand','Marriott')


def test_migration_preserves_populated_old_database_and_is_repeatable(database,users):
    uid=users[0]['id'];store,nid,eid=graph_fixture(database,uid)
    store.save_profile(uid,'graph','Prefers Marriott hotels',[nid])
    with database.connect() as c:
        core={t:[tuple(r) for r in c.execute('SELECT * FROM '+t)] for t in ('users','messages','facts','memory_l0','memory_l1','memory_l2_entities','memory_l2_edges','memory_l3','ontology_versions')}
        # Reconstruct the actual pre-upgrade database by dropping only new storage objects.
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='view' AND name LIKE 'aster_%'").fetchall():c.execute('DROP VIEW '+r[0])
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'storage_%'").fetchall():c.execute('DROP TRIGGER '+r[0])
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'context_cache_%'").fetchall():c.execute('DROP TRIGGER '+r[0])
        c.execute('DROP TABLE memory_context_cache')
        c.execute('DELETE FROM memory_migrations WHERE version=3')
        names=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in ('memory_entity_references','memory_shared_entities','memory_ontology_current','memory_ontology_registry','memory_ontology_rules','memory_ontology_relationships','memory_ontology_entities','memory_dreaming_execution','memory_schedule_dirty','memory_dreaming_due_index','memory_l3_summaries','memory_l2_entity_index','memory_l2_reverse_edges','memory_l2_node_metadata','memory_l1_metadata','memory_l0_records','memory_active_registry'):
            if table in names:c.execute('DROP TABLE '+table)
        c.execute('DELETE FROM memory_migrations WHERE version=2')
    migrate(database);migrate(database)
    from personal_agent.knowledge.cache import migrate as migrate_cache
    migrate_cache(database);migrate_cache(database)
    with database.connect() as c:
        for t,rows in core.items():assert [tuple(r) for r in c.execute('SELECT * FROM '+t)]==rows
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert SQLiteRepository(database).profile(uid)['text']=='Prefers Marriott hotels'
    assert len(StorageDesign(database).resolve(uid,'HotelBrand','Marriott'))==1


def test_domain_profiles_have_exact_dependencies_and_forgetting_invalidates(database,users):
    uid=users[0]['id'];_,_,hotel=fact(database,uid)
    _,_,food=fact(database,uid,'I prefer Italian cuisine','preference.cuisine')
    store=MemoryStore(database);store.snapshot(uid,'D2','profiles')
    ids=['fact:'+str(hotel),'fact:'+str(food)]
    store.save_profile(uid,'profiles','',ids,insights=[{'kind':'explicit_fact','text':text,'confidence':0.99,'note_ids':[nid]}
        for nid,text in zip(ids,['User prefers Marriott hotels','User prefers Italian cuisine'])])
    repository=SQLiteRepository(database)
    assert repository.profile(uid,'travel')=={'text':'User prefers Marriott hotels','note_ids':[ids[0]]}
    assert repository.profile(uid,'dining')['note_ids']==[ids[1]]
    assert set(repository.profile(uid)['note_ids'])==set(ids)
    database.forget(uid,str(hotel))
    assert repository.profile(uid,'travel')['text']==''
    assert not database.rows('SELECT * FROM memory_l3_summaries WHERE user_id=?',(uid,))


def test_ontology_normalization_and_current_pointers(database):
    kernel=KnowledgeService(database)
    schema=kernel.call('ontology')
    assert len(database.rows('SELECT * FROM memory_ontology_entities'))==len(schema['entities'])
    assert len(database.rows('SELECT * FROM memory_ontology_relationships'))==len(schema['relationships'])
    assert kernel.call('ontology_inspect')['namespaces']
    assert all(r['rule_type']=='validation' for r in database.rows('SELECT * FROM memory_ontology_rules'))


def test_leases_exclude_overlap_and_reject_stale_attempt_even_same_run(database,users):
    uid=users[0]['id'];store=MemoryStore(database);store.snapshot(uid,'D1','lease')
    design=StorageDesign(database);now=time.time();old=design.acquire(uid,'lease',now)
    with pytest.raises(ValueError,match='lease'):design.acquire(uid,'lease',now+1)
    new=design.acquire(uid,'lease',now+301)
    assert new>old
    context=worker_lease.set(('lease',old))
    try:
        with database.connect() as c:
            with pytest.raises(ValueError,match='fencing'):design.guard(c,uid,'lease',now+302)
        design.release_failed(uid,'lease',old,'stale')
        assert database.one('SELECT lease_owner FROM memory_active_registry WHERE user_id=?',(uid,))['lease_owner']=='lease'
    finally:worker_lease.reset(context)


def test_contiguous_review_frontier_cannot_jump_over_a_gap(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    for _ in range(3):database.message(uid,sid,'user','Hello there')
    store=MemoryStore(database);store.drain();episodes=store.episodes(uid)
    store.snapshot(uid,'D1','later',episode_ids=[episodes[-1]['id']])
    design=StorageDesign(database);design.acquire(uid,'later')
    store.review_episode(uid,'later',episodes[-1]['id'],category='no_memory',reason='Greeting')
    with database.connect() as c:
        c.execute("UPDATE memory_dream_runs SET state='completed' WHERE id='later'")
        design.complete(c,uid,'later')
    assert design.status(uid)['registry']['light_processed_sequence']==0
    store.snapshot(uid,'D1','earlier',episode_ids=[e['id'] for e in episodes[:2]])
    design.acquire(uid,'earlier')
    for e in episodes[:2]:store.review_episode(uid,'earlier',e['id'],category='no_memory',reason='Greeting')
    with database.connect() as c:
        c.execute("UPDATE memory_dream_runs SET state='completed' WHERE id='earlier'")
        design.complete(c,uid,'earlier')
    assert design.status(uid)['registry']['light_processed_sequence']==3


def test_due_index_tokens_and_settings_are_enforced(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);database.message(uid,sid,'user','Hi')
    MemoryStore(database).drain();now=time.time()+4000
    database.execute("INSERT INTO memory_user_settings VALUES(?,1,'America/Phoenix',900,2)",(uid,))
    design=StorageDesign(database)
    assert uid in {r['id'] for r in design.candidates(now)}
    database.execute("UPDATE memory_dreaming_due_index SET schedule_token='stale' WHERE user_id=?",(uid,))
    assert uid not in {r['id'] for r in design.candidates(now)}
    database.execute('UPDATE memory_user_settings SET enabled=0 WHERE user_id=?',(uid,))
    assert uid not in {r['id'] for r in design.candidates(now)}


def test_authenticated_new_operations_cannot_escape_tenant_or_client_role(database,users):
    uid,other=[u['id'] for u in users[:2]]
    graph_fixture(database,uid)
    kernel=KnowledgeService(database);security=MemorySecurity(database.path.parent)
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        response=client.post('/v1/storage_status',headers=security.headers(uid),json={})
        assert response.status_code==200 and response.json()['registry']['user_id']==uid
        assert client.post('/v1/resolve_entity',headers=security.headers(other),json={'args':['HotelBrand','Marriott']}).json()==[]
        assert client.post('/v1/storage_status',headers=security.headers(uid,'travel'),json={}).status_code==403
        assert client.post('/v1/enterprise',headers=security.headers(uid),json={}).status_code==409


def test_l3_watermark_cites_evidence_not_uncited_later_experiences(database,users):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    database.message(uid,sid,'user','An unrelated later message')
    store=MemoryStore(database);store.snapshot(uid,'D2','watermark')
    store.save_profile(uid,'watermark','User prefers Marriott hotels',['fact:'+str(fid)])
    summary=database.one('SELECT * FROM memory_l3_summaries WHERE user_id=?',(uid,))
    assert summary['source_watermark']==1
    assert StorageDesign(database).status(uid)['registry']['latest_committed_sequence']==2


def test_expired_l1_metadata_cannot_leak_via_l3_fallback(database,users):
    uid=users[0]['id'];store,nid,eid=graph_fixture(database,uid)
    store.save_profile(uid,'graph','User prefers Marriott hotels',[nid])
    database.execute('UPDATE memory_l1_metadata SET valid_until=? WHERE note_id=?',(time.time()-1,nid))
    repository=SQLiteRepository(database)
    assert repository.notes(uid)==[]
    assert repository.profile(uid)['text']==''


def test_shared_public_reference_never_shares_personal_edges(database,users):
    a,b=[u['id'] for u in users[:2]]
    _,note_a,edge_a=graph_fixture(database,a,'a')
    _,note_b,edge_b=graph_fixture(database,b,'b')
    references=database.rows('SELECT * FROM memory_entity_references')
    assert len(references)==2 and len({r['shared_entity_id'] for r in references})==1
    design=StorageDesign(database)
    target_a=design.resolve(a,'HotelBrand','Marriott')[0]['id']
    assert [e['id'] for e in design.incoming(a,target_a,[note_a])]==[edge_a]
    assert design.incoming(b,target_a,[note_b])==[]


def test_service_default_schedule_initialization_uses_only_dirty_users(database,users):
    uid=users[0]['id'];other=users[1]['id']
    database.execute('DELETE FROM memory_schedule_dirty')
    database.execute('INSERT INTO memory_schedule_dirty VALUES(?)',(uid,))
    kernel=KnowledgeService(database,default_idle_seconds=900)
    kernel.due()
    assert database.one('SELECT d1_idle_seconds FROM memory_user_settings WHERE user_id=?',(uid,))['d1_idle_seconds']==900
    assert not database.one('SELECT user_id FROM memory_user_settings WHERE user_id=?',(other,))
