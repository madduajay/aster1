import json
from unittest.mock import Mock
import pytest
from personal_agent import config
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.context import ContextBuilder
from personal_agent.knowledge.diagnostics import collector
from personal_agent.eval_capture import _workers,read_retrieval_trace
from personal_agent.memory_client import MemoryGateway
from test_memory_selection import seed,model_for,QUERY
from personal_agent.knowledge.selection import EvidenceSelection


def enable():
    (config.RUNTIME/'eval-observer-config.json').write_text('{"enabled":true}')


def trace(kernel,user,session):
    _workers[config.RUNTIME].queue.join()
    return read_retrieval_trace(config.RUNTIME,kernel.trace_reference.get(),user,session)


def test_ranking_trace_matches_rrf_and_builder_inputs_without_changing_context(database,users):
    uid=users[0]['id'];sid=seed(database,uid,12);kernel=KnowledgeService(database)
    original=kernel.retrieve(uid,'hotel',sid)
    enable();observed=kernel.retrieve(uid,'hotel',sid)
    assert original==observed
    captured=trace(kernel,uid,sid)
    assert captured['status']=='captured' and len(captured['retrieval']['candidate_pool'])==12
    rows=captured['retrieval']['ranking'];assert len(rows)==12
    for row in rows:assert row['fused_score']==pytest.approx(sum(row['contributions'].values()))
    assert captured['builder_inputs']['notes']==observed['notes']
    assert captured['builder_output']==observed
    assert len(captured['pre_builder_selection']['excluded_notes'])==4
    assert captured['llm_selection']['status']=='not_used'
    assert '_eval_trace_ref' not in observed and kernel.context.tokens(observed)==observed['token_count']
    assert read_retrieval_trace(config.RUNTIME,kernel.trace_reference.get(),users[1]['id'],sid)['status']!='captured'


async def test_selection_payload_and_reordering_are_recorded(database,users):
    uid=users[0]['id'];sid=seed(database,uid,12)
    model,_=model_for(EvidenceSelection(note_refs=['n10','n1'],edge_refs=[],include_profile=False))
    kernel=KnowledgeService(database,selector_model=model);enable()
    result=await kernel.aretrieve(uid,QUERY,sid)
    captured=trace(kernel,uid,sid)
    assert captured['llm_selection']['status']=='selected'
    assert len(captured['llm_selection']['payload']['notes'])==12
    assert captured['llm_selection']['selected_note_ids']==[n['id'] for n in result['notes']]
    assert captured['builder_inputs']['profile']=={'text':'','note_ids':[]}


def test_cache_hit_uses_original_trace_without_retrieval(database,users):
    uid=users[0]['id'];sid=seed(database,uid,4);kernel=KnowledgeService(database);enable()
    first=kernel.retrieve(uid,'hotel',sid);first_ref=kernel.trace_reference.get()['id']
    kernel.retrieval.retrieve=Mock(side_effect=AssertionError('Must not rerank cached context'))
    second=kernel.retrieve(uid,'hotel',sid)
    assert first==second and kernel.trace_reference.get()['id']==first_ref
    captured=trace(kernel,uid,sid);assert captured['cache_hit'] is True
    # A service restart also retains the cache's immutable trace reference.
    restarted=KnowledgeService(database);assert restarted.retrieve(uid,'hotel',sid)==first
    assert restarted.trace_reference.get()['id']==first_ref


def test_budget_and_duplicate_exclusions_have_explicit_reasons():
    builder=ContextBuilder();sink={};token=collector.set(sink)
    notes=[{'id':str(i),'text':'A long memory '+'word '*140} for i in range(3)]
    try:result=builder.build({'text':'Large profile '+'word '*400,'note_ids':[]},notes,[],1,budget=128)
    finally:collector.reset(token)
    assert result['token_count']<=128
    assert any(d['reason']=='token_budget' and d['layer']=='L3' for d in sink['builder_decisions'])
    assert any(d['reason']=='token_budget' and d['layer']=='L1' for d in sink['builder_decisions'])
    assert sink['builder_inputs']['notes']==notes and sink['builder_output']==result


def test_gateway_keeps_trace_reference_out_of_context(database,users):
    uid=users[0]['id'];sid=seed(database,uid,2);enable()
    gateway=MemoryGateway(database,url='')
    result=gateway.call('retrieve',uid,'hotel',sid)
    assert gateway.trace_reference.get()['id'] and '_eval_trace_ref' not in json.dumps(result)


async def test_private_http_headers_correlate_trace_without_changing_body(database,users):
    import httpx
    from personal_agent.knowledge.app import create_app
    uid=users[0]['id'];sid=seed(database,uid,3);enable()
    kernel=KnowledgeService(database);app=create_app(kernel);app.state.engine=kernel
    gateway=MemoryGateway(url='https://memory.test',transport=httpx.ASGITransport(app=app))
    first=await gateway.retrieve(uid,'hotel',sid)
    reference=gateway.trace_reference.get();assert reference['id'] and reference['cache_hit'] is False
    assert kernel.context.tokens(first)==first['token_count']
    kernel.retrieval.aretrieve=Mock(side_effect=AssertionError('Cache hit must not search'))
    second=await gateway.retrieve(uid,'hotel',sid)
    assert first==second and gateway.trace_reference.get()['cache_hit'] is True
    assert gateway.trace_reference.get()['id']==reference['id']


async def test_selector_fallback_is_visible_in_trace(database,users):
    uid=users[0]['id'];sid=seed(database,uid,12);enable()
    model,_=model_for(side_effect=TimeoutError())
    kernel=KnowledgeService(database,selector_model=model)
    result=await kernel.aretrieve(uid,QUERY,sid)
    captured=trace(kernel,uid,sid)
    assert captured['llm_selection']['status']=='fallback'
    assert captured['llm_selection']['reason']=='timeout'
    assert captured['pre_builder_selection']['method']=='top_8'
    assert captured['builder_output']==result


def test_semantic_scores_are_actual_cosines_and_zero_scores_are_not_fused(database,users):
    import struct
    from personal_agent.layered_memory import digest
    uid=users[0]['id'];sid=seed(database,uid,2);kernel=KnowledgeService(database)
    kernel.retrieve(uid,'hotel',sid)
    rows=database.rows('SELECT id,text FROM memory_l1 WHERE user_id=? ORDER BY id',(uid,))
    for note,vector in zip(rows,([1.,0.],[0.,1.])):
        database.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,?,?,?)',(note['id'],uid,config.MEMORY_EMBEDDING_MODEL,2,digest(note['text']),struct.pack('<2f',*vector)))
    enable();kernel.retrieve(uid,'hotel',sid,vector=[1.,0.]);captured=trace(kernel,uid,sid)
    by_id={row['id']:row for row in captured['retrieval']['ranking']}
    assert by_id[rows[0]['id']]['semantic_cosine']==pytest.approx(1.)
    assert by_id[rows[0]['id']]['semantic_rank']==1
    assert by_id[rows[1]['id']]['semantic_cosine']==pytest.approx(0.)
    assert by_id[rows[1]['id']]['semantic_rank'] is None
    assert by_id[rows[1]['id']]['contributions']['semantic']==0


def test_graph_signal_and_traversal_are_explained(database,users):
    from test_layered_memory import fact,edge
    from personal_agent.layered_memory import MemoryStore
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    store=MemoryStore(database);store.snapshot(uid,'D2','trace-graph')
    store.save_edge(uid,'trace-graph',edge(['fact:'+str(fid)]))
    enable();kernel=KnowledgeService(database);result=kernel.retrieve(uid,'Marriott',sid)
    captured=trace(kernel,uid,sid)
    assert captured['retrieval']['graph_pool'] and captured['retrieval']['matching_graph_edges']
    ranked=next(r for r in captured['retrieval']['ranking'] if r['id']=='fact:'+str(fid))
    assert ranked['graph_rank']==1 and ranked['contributions']['graph']==pytest.approx(.7/61)
    assert captured['graph_traversals'][-1]['returned_edge_ids']==[e['id'] for e in result['graph']]


async def test_candidates_never_sent_to_selector_are_not_blame_assigned_to_llm(database,users):
    uid=users[0]['id'];sid=seed(database,uid,36);enable()
    model,_=model_for(EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=False))
    kernel=KnowledgeService(database,selector_model=model);await kernel.aretrieve(uid,QUERY,sid)
    captured=trace(kernel,uid,sid)
    exclusions=captured['pre_builder_selection']['excluded_notes']
    assert sum(e['reason']=='outside_selector_candidate_limit' for e in exclusions)==4
    assert all(e['id'] not in captured['llm_selection']['note_refs'].values() for e in exclusions if e['reason']=='outside_selector_candidate_limit')
