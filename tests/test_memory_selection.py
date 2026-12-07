"""Optional evidence selection: broad candidates, strict references, safe fallback."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from personal_agent import config
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.context import ContextBuilder
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.selection import EvidenceSelection,EvidenceSelector
from personal_agent.memory_client import MemoryGateway
from test_layered_memory import fact,note,edge

QUERY='Please compare the best hotel choices for our family trip considering hotel brand location budget dietary preferences and our previous travel requests and explain which preferences apply now.'


def model_for(result=None,side_effect=None):
    invoke=AsyncMock(return_value=result,side_effect=side_effect)
    return SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=invoke)),invoke


def candidates(count=12):
    return [dict(id='id'+str(i),text='User prefers hotel '+str(i),kind='preference',session_id=None,
                 source_message=i,source_fact=i,confidence=1.0,source_at='2026-12-01T00:00:00+00:00') for i in range(count)]


def seed(db,user,count=12):
    sid=db.new_session(user)
    for i in range(count):
        text='I prefer hotel option '+str(i)
        mid=db.message(user,sid,'user',text)
        db.put_fact(user,text,mid,'preference.hotel_'+str(i),evidence=text)
    return sid


@pytest.mark.asyncio
async def test_selector_selects_beyond_eight_preserving_original_text(database,users):
    uid=users[0]['id'];sid=seed(database,uid)
    model,invoke=model_for(EvidenceSelection(note_refs=['n10','n1'],edge_refs=[],include_profile=False))
    service=KnowledgeService(database,selector_model=model)
    before=service.retrieval.snapshot(uid,QUERY,sid)
    expected=before.notes[10]
    result=await service.acall('retrieve',uid,(QUERY,sid))
    assert result['selection']['mode']=='llm'
    assert result['selection']['candidate_notes']==12
    assert result['notes'][0]['id']==expected['id']
    assert result['notes'][0]['text']==expected['text']
    assert result['dependency_note_ids']==sorted(n['id'] for n in result['notes'])
    assert result['profile']=='' and result['token_count']<=4000
    invoke.assert_awaited_once()
    request=json.loads(invoke.call_args.args[0][1].content)
    assert len(request['notes'])==12
    assert request['notes'][10]['source_at']


@pytest.mark.parametrize('reason,query,count,budget',[
    (None,'Favorite hotel?',2,4000),
    ('complex_request',QUERY,4,4000),
    ('complex_request','What do you know about me?',12,4000),
    ('context_pressure','Hotels?',12,128),
    (None,QUERY,1,4000),
])
def test_selective_activation(reason,query,count,budget):
    selector=EvidenceSelector(object(),ContextBuilder())
    assert selector.trigger(query,candidates(count),{'text':''},budget)==reason


@pytest.mark.asyncio
async def test_simple_lookup_and_flag_disable_do_not_call_llm(database,users,monkeypatch):
    uid=users[0]['id'];sid=seed(database,uid,4)
    model,invoke=model_for()
    service=KnowledgeService(database,selector_model=model)
    result=await service.acall('retrieve',uid,('Favorite hotel?',sid))
    assert result['selection']['reason']=='not_needed'
    monkeypatch.setattr(config,'MEMORY_EVIDENCE_SELECTION_ENABLED',False)
    await service.acall('retrieve',uid,(QUERY,sid))
    invoke.assert_not_awaited()


@pytest.mark.parametrize('output',[
    {'note_refs':['foreign-id'],'edge_refs':[],'include_profile':False},
    {'note_refs':['n0','n0'],'edge_refs':[],'include_profile':False},
    {'note_refs':['n0'],'edge_refs':['e99'],'include_profile':False},
    {'note_refs':['n0'],'edge_refs':[],'include_profile':False,'new_fact':'Invented fact'},
    {'note_refs':['n'+str(i) for i in range(9)],'edge_refs':[],'include_profile':False},
])
@pytest.mark.asyncio
async def test_invalid_references_or_generated_facts_fall_back(database,users,output):
    uid=users[0]['id'];sid=seed(database,uid)
    model,invoke=model_for(output)
    service=KnowledgeService(database,selector_model=model)
    baseline=service.retrieval.retrieve(uid,QUERY,sid)
    result=await service.acall('retrieve',uid,(QUERY,sid))
    assert result['notes']==baseline['notes']
    assert result['selection']['mode']=='deterministic'
    assert result['selection']['reason']=='invalid_selection'
    assert 'Invented fact' not in json.dumps(result)


@pytest.mark.asyncio
async def test_provider_failure_and_timeout_use_deterministic_fallback(database,users):
    uid=users[0]['id'];sid=seed(database,uid)
    model,invoke=model_for(side_effect=RuntimeError('synthetic unavailable provider'))
    service=KnowledgeService(database,selector_model=model)
    baseline=service.retrieval.retrieve(uid,QUERY,sid)
    result=await service.acall('retrieve',uid,(QUERY,sid))
    assert result['notes']==baseline['notes']
    assert result['selection']['reason']=='provider_error'
    async def slow(*args):await asyncio.sleep(1)
    invoke.side_effect=slow;service.selector.timeout=.001
    result=await service.acall('retrieve',uid,(QUERY,sid))
    assert result['notes']==baseline['notes'] and result['selection']['reason']=='timeout'


@pytest.mark.asyncio
async def test_relationship_requires_all_selected_evidence():
    graph=[dict(id='edge',subject='User',relationship='prefers',object='Hotel',note_ids=['id0','id1'])]
    model,_=model_for(EvidenceSelection(note_refs=['n0'],edge_refs=['e0'],include_profile=True))
    selector=EvidenceSelector(model,ContextBuilder())
    assert (await selector.select(QUERY,candidates(),graph,{'text':''})).reason=='invalid_selection'
    model,_=model_for(EvidenceSelection(note_refs=['n1','n0'],edge_refs=['e0'],include_profile=False))
    selected=await EvidenceSelector(model,ContextBuilder()).select(QUERY,candidates(),graph,{'text':''})
    assert selected.note_ids==['id1','id0'] and selected.edge_ids==['edge']


@pytest.mark.asyncio
async def test_forget_during_selection_never_reintroduces_stale_memory(database,users):
    uid=users[0]['id'];sid=seed(database,uid)
    service=None
    async def forget(*args):
        service.repository.db.forget(uid,'all')
        return EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=True)
    model,_=model_for(side_effect=forget)
    service=KnowledgeService(database,selector_model=model)
    result=await service.acall('retrieve',uid,(QUERY,sid))
    assert not result['notes'] and not result['graph'] and not result['profile']
    assert not result['dependency_note_ids']
    assert result['selection']['reason']=='memory_changed'


@pytest.mark.asyncio
async def test_graph_expiry_during_selection_uses_fresh_context(database,users):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    seed(database,uid,3)
    service=KnowledgeService(database)
    store=service.repository.store;store.snapshot(uid,'D2','edge-job');eid=store.save_edge(uid,'edge-job',edge(['fact:'+str(fid)]))
    async def expire(*args):
        database.execute('UPDATE memory_l2_edges SET valid_until=0 WHERE id=?',(eid,))
        return EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=False)
    model,_=model_for(side_effect=expire)
    service.selector=EvidenceSelector(model,service.context);service.retrieval.selector=service.selector
    result=await service.acall('retrieve',uid,(QUERY+' Marriott',sid))
    assert result['selection']['reason']=='memory_changed' and not result['graph']


@pytest.mark.asyncio
async def test_only_owned_eligible_notes_reach_model(database,users):
    uid=users[0]['id'];sid=seed(database,uid)
    fact(database,users[1]['id'],text='I prefer foreign private hotels')
    other=database.new_session(uid)
    mid=database.message(uid,other,'user','I prefer Marriott hotels')
    store=KnowledgeService(database).repository.store
    episodes=[e['id'] for e in store.episodes(uid,limit=1000) if e['source_id']==mid and e['kind']=='message']
    store.snapshot(uid,'D1','scoped',episode_ids=episodes)
    store.save_note(uid,'scoped',note(mid,text='Private other chat Marriott plan',durable=False,kind='plan'))
    model,invoke=model_for(EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=False))
    service=KnowledgeService(database,selector_model=model)
    await service.acall('retrieve',uid,(QUERY,sid))
    payload=invoke.call_args.args[0][1].content
    assert 'foreign private' not in payload and 'Private other chat' not in payload
    assert len(json.loads(payload)['notes'])==12


@pytest.mark.parametrize('budget',[128,256,500,4000])
@pytest.mark.asyncio
async def test_final_budget_remains_enforced_after_selection(database,users,budget):
    uid=users[0]['id'];sid=seed(database,uid)
    model,_=model_for(EvidenceSelection(note_refs=['n10','n1'],edge_refs=[],include_profile=False))
    service=KnowledgeService(database,selector_model=model)
    result=await service.acall('retrieve',uid,(QUERY,sid),{'budget':budget})
    assert service.context.tokens(result)<=budget
    assert result['token_count']==service.context.tokens(result)
    assert {n['id'] for n in result['notes']}.issubset(result['dependency_note_ids'])


@pytest.mark.asyncio
async def test_sync_http_retrieval_also_uses_selection_and_captures_lineage(database,users):
    uid=users[0]['id'];sid=seed(database,uid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('selection-run',?,?,'running',0)",(uid,sid))
    model,invoke=model_for(EvidenceSelection(note_refs=['n10'],edge_refs=[],include_profile=False))
    service=KnowledgeService(database,selector_model=model);app=create_app(service)
    from personal_agent.knowledge.security import MemorySecurity
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://memory.test') as client:
            response=await client.post('/v1/retrieve',headers=MemorySecurity(config.RUNTIME).headers(uid),json={'args':[QUERY,sid]})
            assert response.status_code==200 and response.json()['selection']['mode']=='llm'
    invoke.assert_awaited_once()
    retrieved=database.one("SELECT payload FROM events WHERE run_id='selection-run' AND kind='memory_retrieved'")
    assert json.loads(retrieved['payload'])['note_ids']==response.json()['dependency_note_ids']


@pytest.mark.asyncio
async def test_cancellation_propagates_without_returning_fallback():
    model,_=model_for(side_effect=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await EvidenceSelector(model,ContextBuilder()).select(QUERY,candidates(),[],{'text':''})


@pytest.mark.asyncio
async def test_recent_topic_does_not_turn_simple_current_request_into_complex_one(database,users):
    uid=users[0]['id'];sid=seed(database,uid,4)
    model,invoke=model_for()
    service=KnowledgeService(database,selector_model=model)
    result=await service.acall('retrieve',uid,(QUERY,sid),{'current_request':'Favorite hotel?'})
    assert result['selection']['reason']=='not_needed'
    invoke.assert_not_awaited()


@pytest.mark.asyncio
async def test_current_request_is_distinct_from_historical_search_context(database,users):
    uid=users[0]['id'];sid=seed(database,uid)
    model,invoke=model_for(EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=False))
    service=KnowledgeService(database,selector_model=model)
    query=QUERY+' Earlier topic was Hawaii and a different budget.'
    await service.acall('retrieve',uid,(query,sid),{'current_request':QUERY})
    payload=json.loads(invoke.call_args.args[0][1].content)
    assert payload['request']==QUERY and payload['retrieval_context']==query


@pytest.mark.asyncio
async def test_profile_choice_and_dependencies_are_preserved(database,users):
    uid=users[0]['id'];sid,mid,fid=fact(database,uid)
    seed(database,uid,3)
    model,_=model_for(EvidenceSelection(note_refs=[],edge_refs=[],include_profile=True))
    service=KnowledgeService(database,selector_model=model);store=service.repository.store
    store.snapshot(uid,'D2','profile')
    store.save_profile(uid,'profile','User prefers Marriott hotels',['fact:'+str(fid)])
    result=await service.acall('retrieve',uid,(QUERY,sid))
    assert result['profile']=='User prefers Marriott hotels'
    assert result['dependency_note_ids']==['fact:'+str(fid)]
    assert not result['notes'] and not result['graph']


@pytest.mark.asyncio
async def test_input_is_bounded_and_selected_text_is_not_rewritten():
    notes=[{**n,'text':'A useful preference. '*25} for n in candidates(32)]
    model,_=model_for(EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=False))
    selector=EvidenceSelector(model,ContextBuilder())
    selector.input_budget=1500
    payload,pool,edges=selector.payload(QUERY,notes,[],{'text':''})
    assert selector.context.tokens(payload)<=1500 and len(pool)<32
    assert pool[0]['text']==notes[0]['text']
    result=await selector.select(QUERY,notes,[],{'text':''})
    assert result.note_ids==['id0']
