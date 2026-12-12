"""Service contract tests: actual components, HTTP authorization and invalidation."""
import json
import struct
import time
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from personal_agent import config
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.context import ContextBuilder
from personal_agent.knowledge.ontology import OntologySchema
from personal_agent.knowledge.repository import BigtableRepository
from personal_agent.knowledge.security import MemorySecurity
from personal_agent.knowledge.semantic import SemanticSearch
from personal_agent.memory_client import MemoryGateway, MemoryUnavailable
from personal_agent.layered_memory import MemoryStore,digest
from test_layered_memory import fact, edge, note


@pytest.fixture
def kernel(database):return KnowledgeService(database)


def test_seven_real_components_and_compatibility(database,users,kernel):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    result=kernel.call('retrieve',uid,('Marriott',sid))
    assert result['notes'][0]['source_fact']==fid
    assert len(kernel.call('health')['components'])==7
    assert kernel.call('legacy.context',uid,(sid,''))['long_term_facts']
    assert kernel.call('inspect',uid,kwargs={'layer':'l1'})['user']['id']==uid
    assert kernel.call('ontology')['entities']['Hotel']
    assert kernel.call('ontology_inspect')['versions']


def test_role_credentials_cannot_be_overridden_by_headers(database,users,kernel):
    uid=users[0]['id'];other=users[1]['id'];sid,mid,fid=fact(database,uid)
    security=MemorySecurity(config.RUNTIME)
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        url='/v1/retrieve';payload={'args':['Marriott',sid]}
        assert client.post(url,json=payload).status_code==403
        headers=security.headers(uid,'travel')
        assert client.post(url,headers=headers,json=payload).json()['notes'][0]['source_fact']==fid
        assert client.post(url,headers=security.headers(other,'travel'),json=payload).status_code==404
        for operation in ['ontology','ontology_inspect','inspect','facts','forget','command','legacy.context','store.enqueue','seed_users']:
            headers['X-Aster-Agent']='harness'
            assert client.post('/v1/'+operation,headers=headers,json={}).status_code==403
        assert client.post('/v1/execute',headers=security.headers(uid),json={'args':['SELECT * FROM users']}).status_code==409
        assert client.post(url,headers=headers,json={'args':[],'user_id':other}).status_code==422
        assert client.get('/health').json()['service']=='aster-memory'


@pytest.mark.asyncio
async def test_subagent_proposes_through_http_with_bound_identity(database,users,kernel):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    app=create_app(kernel)
    async with app.router.lifespan_context(app):
        gateway=MemoryGateway(url='https://memory.test',role='dining',transport=httpx.ASGITransport(app=app))
        first=await gateway.acall('propose',uid,sid,note(mid))
        second=await gateway.acall('propose',uid,sid,note(mid))
        assert first==second
        assert database.one('SELECT agent FROM memory_note_inbox')['agent']=='dining'
        assert database.one('SELECT COUNT(*) n FROM memory_note_inbox')['n']==1
        assert not database.facts(uid)


@pytest.mark.parametrize('backend',['faiss','numpy'])
def test_semantic_knn_filters_before_index_and_matches_cosine(database,users,kernel,backend):
    uid=users[0]['id'];other=users[1]['id']
    sid,mid,fid=fact(database,uid)
    sid2,mid2,fid2=fact(database,other,text='I prefer private hotels')
    kernel.repository.store.sync_facts(uid);kernel.repository.store.sync_facts(other)
    for owner,fact_id,values in [(uid,fid,[1.,0.]),(other,fid2,[1.,0.])]:
        database.execute('INSERT INTO memory_l1_embeddings(note_id,user_id,model,dimensions,content_hash,vector) VALUES(?,?,?,?,?,?)',('fact:'+str(fact_id),owner,config.MEMORY_EMBEDDING_MODEL,2,digest(database.one('SELECT text FROM memory_l1 WHERE id=?',('fact:'+str(fact_id),))['text']),struct.pack('<2f',*values)))
    semantic=SemanticSearch(kernel.repository,backend)
    results=semantic.search(uid,kernel.repository.notes(uid),[0.9,0.1])
    assert len(results)==1 and results[0][0]=='fact:'+str(fid)
    assert results[0][1]==pytest.approx(0.9/(0.82**0.5),rel=1e-5)
    with pytest.raises(ValueError):semantic.search(uid,kernel.repository.notes(uid),[float('nan'),0])
    assert semantic.search(uid,[],[1.,0.])==[]


def test_networkx_traversal_temporal_and_session_evidence(database,users,kernel):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    store=kernel.repository.store;store.snapshot(uid,'D2','kg')
    nid='fact:'+str(fid);eid=store.save_edge(uid,'kg',edge([nid]))
    graph=kernel.graph.build(uid,[nid])
    assert graph.number_of_nodes()==2 and graph.number_of_edges()==1
    assert kernel.graph.traverse(uid,[nid],'Marriott')[0]['note_ids']==[nid]
    assert not kernel.graph.traverse(uid,[])
    database.execute('UPDATE memory_l2_edges SET valid_until=? WHERE id=?',(time.time()-1,eid))
    assert not kernel.graph.traverse(uid,[nid])
    database.execute('UPDATE memory_l2_edges SET valid_until=NULL,valid_from=? WHERE id=?',(time.time()+100,eid))
    assert not kernel.graph.traverse(uid,[nid])


@pytest.mark.parametrize('budget',[128,256,500,1000,4000])
def test_context_budget_keeps_evidence_complete(budget):
    builder=ContextBuilder()
    notes=[{'id':str(i),'text':'Hotel preference '+('words '*50)+str(i)} for i in range(20)]
    result=builder.build({'text':'Prefers Marriott','note_ids':['p1']},notes,[],1,budget)
    assert builder.tokens(result)<=budget
    assert result['token_count']==builder.tokens(result)
    assert {n['id'] for n in result['notes']}.issubset(result['dependency_note_ids'])
    assert all(n in notes for n in result['notes'])


def test_corrections_forgetting_and_withdrawal_clear_all_paths(database,users,kernel):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    store=kernel.repository.store;store.snapshot(uid,'D2','profile')
    store.save_edge(uid,'profile',edge(['fact:'+str(fid)]))
    store.save_profile(uid,'profile','Prefers Marriott',['fact:'+str(fid)])
    assert kernel.call('retrieve',uid,('Marriott',sid))['graph']
    command=f'/correct {fid} I prefer Hyatt hotels'
    source=database.message(uid,sid,'user',command)
    kernel.call('command',uid,(sid,source,command))
    result=kernel.call('retrieve',uid,('Hyatt',sid))
    assert 'Marriott' not in json.dumps(result) and 'Hyatt' in json.dumps(result)
    kernel.call('forget',uid,('all',))
    assert not kernel.call('retrieve',uid,('Marriott',sid))['notes']
    assert not kernel.call('retrieve',uid,('Marriott',sid))['graph']
    assert kernel.call('retrieve',uid,('Marriott',sid))['profile']==''


def test_exact_owned_command_source_is_required(database,users,kernel):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    with pytest.raises(ValueError):kernel.call('command',uid,(sid,mid,'/remember I prefer Hyatt hotels'))
    with pytest.raises(LookupError):kernel.call('command',users[1]['id'],(sid,mid,'/memory'))


def test_remote_error_never_uses_local_db(database,users):
    def unavailable(request):raise httpx.ConnectError('offline')
    gateway=MemoryGateway(database,url='https://memory.test',transport=httpx.MockTransport(unavailable))
    assert gateway.kernel is None
    with pytest.raises(MemoryUnavailable):gateway.call('facts',users[0]['id'])


def test_typed_ontology_rejects_invalid_references_and_cycles(kernel):
    schema=kernel.ontology.schema();schema={k:schema[k] for k in ('entities','relationships')}
    schema['entities']['Hotel']['parent']='Hotel'
    with pytest.raises(ValueError):OntologySchema.model_validate(schema)


def test_bigtable_sdk_adapter_round_trip_tenant_identity_and_delete():
    records={}
    class Row:
        def __init__(self,key):self.key=key
        def set_cell(self,family,qualifier,value):records[self.key]=value
        def commit(self):pass
        def delete(self):records.pop(self.key,None)
    class Table:
        def direct_row(self,key):return Row(key)
        def read_row(self,key):return SimpleNamespace(cells={'memory':{b'json':[SimpleNamespace(value=records[key])]}}) if key in records else None
    table=Table();client=SimpleNamespace(instance=lambda _:SimpleNamespace(table=lambda _:table))
    repo=BigtableRepository(instance='test',table='test',client=client)
    repo.put('a|b','l1','c',{'text':'Marriott'})
    assert repo.get('a|b','l1','c')=={'text':'Marriott'}
    assert repo.get('a','l1','b|c') is None
    repo.delete('a|b','l1','c');assert repo.get('a|b','l1','c') is None
    with pytest.raises(ValueError):repo.put('a','users','x',{})


def test_new_service_cadence_preserves_existing_user_settings(database,users):
    uid=users[0]['id'];other=users[1]['id']
    database.execute('INSERT INTO memory_user_settings(user_id,timezone,d1_idle_seconds) VALUES(?,?,?)',(uid,'Asia/Dubai',2400))
    service=KnowledgeService(database,default_idle_seconds=900)
    assert service.call('settings',other)['d1_idle_seconds']==900
    assert service.call('settings',uid)['d1_idle_seconds']==2400


def test_benchmark_importers_preserve_evidence(tmp_path):
    from personal_agent.knowledge.evaluation import normalize_benchmark
    path=tmp_path/'fixture.json'
    path.write_text(json.dumps([{'question_id':'q1','question':'Favorite hotel?','answer':'Marriott','haystack_sessions':[[{'role':'user','content':'Marriott'}]],'answer_session_ids':['s1']}]))
    assert normalize_benchmark(path,'longmemeval')[0]['evidence']==['s1']
    path.write_text(json.dumps([{'sample_id':'x','conversation':{'session_1':[{'speaker':'A','text':'Marriott'}]},'qa':[{'question':'Hotel?','answer':'Marriott','evidence':['D1:1']}]}]))
    assert normalize_benchmark(path,'locomo')[0]['evidence']==['D1:1']


def test_bigtable_snapshot_publish_keeps_old_version_on_failure():
    repo=object.__new__(BigtableRepository);records={}
    repo.put=lambda u,l,k,v:records.__setitem__((u,l,k),v)
    repo.get=lambda u,l,k:records.get((u,l,k))
    repo.put_snapshot('u',{'l1':[{'text':'Marriott'}]})
    assert repo.get_snapshot('u')['l1'][0]['text']=='Marriott'
    original=repo.put
    def failed(user,layer,key,value):
        if key=='current':raise ConnectionError('write failed')
        original(user,layer,key,value)
    repo.put=failed
    with pytest.raises(ConnectionError):repo.put_snapshot('u',{'l1':[{'text':'Hyatt'}]})
    assert repo.get_snapshot('u')['l1'][0]['text']=='Marriott'


def test_service_call_sites_do_not_bypass_the_memory_boundary():
    from pathlib import Path
    for name in ['personal_agent/agent.py','personal_agent/service.py','personal_agent/app.py','availability/gateway.py','personal_agent/background.py','personal_agent/memory_backfill.py']:
        source=Path(name).read_text()
        for pattern in ['MemoryStore(','.put_fact(','.forget(','.facts(','FROM memory_l','FROM facts','FROM ontology_','INTO memory_user_settings']:
            assert pattern not in source,(name,pattern)


@pytest.mark.asyncio
async def test_compound_assertion_coverage_reopens_partially_extracted_sources(database,users,kernel):
    from unittest.mock import AsyncMock
    from personal_agent.knowledge.writer import ExtractionCoverage,MissingAssertions
    uid=users[0]['id'];sid=database.new_session(uid)
    mid=database.message(uid,sid,'user','I prefer Marriott hotels and beachfront properties.')
    store=kernel.repository.store;batch=store.snapshot(uid,'D1','coverage')
    nid=store.save_note(uid,'coverage',note(mid))
    episode=next(e for e in batch['episodes'] if e['source_id']==mid)
    store.review_episode(uid,'coverage',episode['id'],[nid],reason='First preference saved')
    audit=ExtractionCoverage(missing=[MissingAssertions(source_message=mid,assertions=['Beachfront hotel preference'])])
    kernel.writer.model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=AsyncMock(return_value=audit)))
    result=await kernel.writer.audit_light_batch(uid,'coverage',batch)
    assert result[0]['source_message']==mid
    assert not database.one('SELECT episode_id FROM memory_episode_reviews WHERE episode_id=?',(episode['id'],))
    assert mid in {e['source_id'] for e in store.episodes(uid)}
    assert database.one('SELECT id FROM memory_l1 WHERE id=?',(nid,))


@pytest.mark.asyncio
async def test_failed_service_d1_never_leaves_sources_marked_completed(database,users,kernel,monkeypatch):
    uid=users[0]['id'];sid=database.new_session(uid)
    mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    import personal_agent.dreaming_agents as module
    async def interrupted(staged,user,stage,job,*args):
        episode=staged.store.episodes(uid)[0]
        staged.db.execute("INSERT INTO memory_episode_reviews VALUES(?,?,?,'skipped','test','Partial review','[]',?,0)",
            (episode['id'],uid,job,episode['payload']))
        raise RuntimeError('Coverage provider unavailable')
    monkeypatch.setattr(module.DreamingAgent,'_run',interrupted)
    with pytest.raises(RuntimeError):await kernel.agents.run(uid,'D1','coverage-failure')
    assert not database.one('SELECT episode_id FROM memory_episode_reviews WHERE run_id=?',('coverage-failure',))
    assert database.one('SELECT state FROM memory_dream_runs WHERE id=?',('coverage-failure',))['state']=='failed'


@pytest.mark.asyncio
async def test_remote_permission_denial_is_not_a_transport_outage(database):
    gateway=MemoryGateway(url='https://memory.test',role='travel',transport=httpx.MockTransport(lambda request:httpx.Response(403,json={'detail':'denied'})))
    with pytest.raises(PermissionError):gateway.call('ontology')
    with pytest.raises(PermissionError):await gateway.acall('ontology')


@pytest.mark.asyncio
async def test_transactions_inspection_through_memory_service_is_user_scoped(database,users,kernel):
    uid,other=users[0]['id'],users[1]['id']
    database.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,1,1)',('http-owned',uid,'2026-12-09','Owned Merchant',123,'USD','dining'))
    database.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,1,1)',('http-other',other,'2026-12-09','Foreign Merchant',987,'USD','hotel'))
    app=create_app(kernel)
    async with app.router.lifespan_context(app):
        gateway=MemoryGateway(url='https://memory.test',transport=httpx.ASGITransport(app=app))
        result=await gateway.acall('inspect',uid,layer='transactions')
    data=result['layers']['transactions']
    assert data['total']==1 and data['items'][0]['id']=='http-owned'
    assert data['totals']==[{'currency':'USD','count':1,'amount_minor':123}]
    assert 'Foreign Merchant' not in json.dumps(result)
