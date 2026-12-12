"""Cross-chat evidence must survive the service boundary, ranking and hot cache."""
import json
import struct
import time
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from personal_agent import config
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.security import MemorySecurity
from personal_agent.layered_memory import MemoryStore,digest


def scoped_note(db,user,text,kind='preference',key='preference.cuisine'):
    store=MemoryStore(db);sid=db.new_session(user);mid=db.message(user,sid,'user',text)
    job='extract:'+str(mid);store.snapshot(user,'D1',job)
    nid=store.save_note(user,job,{'text':text,'evidence':text,'source_message':mid,
        'kind':kind,'memory_key':key,'durable':False,'confidence':.98,
        'subject':'user','sensitivity':'ordinary'})
    return sid,mid,nid


def pattern(db,user,texts,summary):
    store=MemoryStore(db);sessions=[db.new_session(user),db.new_session(user)]
    mids=[db.message(user,sessions[i%2],'user',text) for i,text in enumerate(texts)]
    job='pattern:'+str(mids[0]);store.snapshot(user,'D1',job)
    ids=[store.save_note(user,job,{'text':text,'evidence':text,'source_message':mid,
        'kind':'plan','memory_key':'plan.request','durable':False,'confidence':.98,
        'subject':'user','sensitivity':'ordinary'}) for mid,text in zip(mids,texts)]
    store.snapshot(user,'D2',job+':profile')
    store.save_profile(user,job+':profile',summary,ids,[{'kind':'observed_pattern',
        'text':summary,'confidence':.8,'note_ids':ids,'edge_ids':[]}])
    return ids,mids


@pytest.mark.parametrize('text,query,key',[
    ('I like Italian and Thai cuisine','Italian restaurants in New York','preference.cuisine'),
    ('I prefer beachfront hotels','beachfront hotel','preference.hotel'),
    ('I prefer jazz concerts','jazz music','preference.music'),
    ('I prefer cotton shirts','cotton clothing','preference.clothing'),
    ('I prefer airport lounge benefits','airport benefits','preference.benefits'),
    ('I prefer mechanical keyboards','mechanical keyboard','preference.keyboard'),
])
def test_past_preferences_are_retrieved_for_any_topic_without_changing_scope(database,users,text,query,key):
    kernel=KnowledgeService(database)
    for user in (users[0],users[-1]):
        uid=user['id'];old,_,nid=scoped_note(database,uid,text,key=key)
        new=database.new_session(uid)
        result=kernel.retrieve(uid,query,new)
        note=next(n for n in result['notes'] if n['id']==nid)
        assert note['session_id']==old and note['scope']=='historical_conversation'
        assert nid in result['dependency_note_ids']
        assert not kernel.retrieve(uid,'unrelated astrophysics',new)['notes']
    assert not kernel.retrieve(users[1]['id'],query,database.new_session(users[1]['id']))['notes']


def test_same_rule_and_cache_isolation_apply_to_all_25_users(database,users):
    # The normal unit fixture seeds ten accounts; production currently has 25.
    for i in range(11,26):
        database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',
            (f'cross-chat-user-{i}',f'user{i:02}',users[0]['password']))
    users=database.rows('SELECT id FROM users ORDER BY username')
    kernel=KnowledgeService(database)
    for i,user in enumerate(users):
        uid=user['id'];_,_,nid=scoped_note(database,uid,f'I prefer restaurant menu option {i}')
        sid=database.new_session(uid)
        result=kernel.retrieve(uid,'restaurant menus',sid)
        assert {n['id'] for n in result['notes']}=={nid}
        assert kernel.retrieve(uid,'restaurant menus',sid)==result
    assert len(users)==25
    assert database.one("SELECT COUNT(*) n FROM memory_context_cache WHERE kind='context' AND hit_count=1")['n']==25


@pytest.mark.parametrize('texts,summary,query',[
    (['Find a restaurant for lunch','Find a restaurant for dinner','Help book a restaurant'],
     'Observed: Repeatedly asks for restaurant recommendations and booking help.',
     'show me great italian restaurants in new york'),
    (['Plan a trip to Tokyo','Plan a trip to Rome','Plan a trip to Paris'],
     'Observed: Repeatedly asks for trip planning.', 'help plan trips'),
    (['Find a mechanical keyboard','Find a quiet keyboard','Find a compact keyboard'],
     'Observed: Repeatedly asks for keyboard recommendations.', 'mechanical keyboards'),
])
def test_validated_l3_uses_cross_chat_citations_but_does_not_revive_old_plans(database,users,texts,summary,query):
    uid=users[0]['id'];ids,_=pattern(database,uid,texts,summary)
    kernel=KnowledgeService(database);sid=database.new_session(uid)
    result=kernel.retrieve(uid,query,sid)
    assert result['profile']==summary and set(result['dependency_note_ids'])==set(ids)
    assert result['notes']==[] and result['graph']==[]
    assert kernel.retrieve(users[1]['id'],query)['profile']==''
    assert kernel.retrieve(uid,'unrelated astrophysics',sid)['profile']==''


def test_l3_semantic_relevance_can_use_historical_evidence_without_returning_old_tasks(database,users):
    uid=users[0]['id'];summary='Observed: Repeatedly requests tables for evening meals.'
    ids,_=pattern(database,uid,['Find a restaurant for dinner','Find a restaurant for lunch','Book a restaurant'],summary)
    for nid in ids:
        text=database.one('SELECT text FROM memory_l1 WHERE id=?',(nid,))['text']
        database.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,?,?,?)',
            (nid,uid,config.MEMORY_EMBEDDING_MODEL,2,digest(text),struct.pack('<ff',1,0)))
    kernel=KnowledgeService(database);sid=database.new_session(uid)
    result=kernel.retrieve(uid,'bistros',sid,vector=[1,0])
    assert result['profile']==summary and result['notes']==[]


@pytest.mark.parametrize('change',['exclude','clear','consent','expire','supersede'])
def test_cross_chat_preference_cache_respects_withdrawal_and_validity(database,users,change):
    uid=users[0]['id'];old,mid,nid=scoped_note(database,uid,'I like Italian cuisine')
    kernel=KnowledgeService(database);new=database.new_session(uid)
    assert kernel.retrieve(uid,'Italian restaurants',new)['notes']
    if change=='exclude':database.execute("INSERT INTO context_exclusions VALUES(?,'withdrawn')",(mid,))
    elif change=='clear':database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(mid,old))
    elif change=='consent':database.execute('UPDATE users SET memory_opt_in_after=? WHERE id=?',(mid,uid))
    elif change=='expire':database.execute('UPDATE memory_l1_metadata SET valid_until=? WHERE note_id=?',(time.time()-1,nid))
    else:database.execute("UPDATE memory_l1 SET status='superseded' WHERE id=?",(nid,))
    assert not kernel.retrieve(uid,'Italian restaurants',new)['notes']


@pytest.mark.parametrize('change',['exclude','clear','consent','expire'])
def test_cross_chat_l3_is_not_reused_after_evidence_becomes_ineligible(database,users,change):
    uid=users[0]['id'];ids,mids=pattern(database,uid,['Find a restaurant for lunch','Find a restaurant for dinner','Book a restaurant'],
        'Observed: Repeatedly requests restaurant recommendations.')
    kernel=KnowledgeService(database);sid=database.new_session(uid)
    assert kernel.retrieve(uid,'restaurants',sid)['profile']
    if change=='exclude':database.execute("INSERT INTO context_exclusions VALUES(?,'withdrawn')",(mids[0],))
    elif change=='clear':database.execute('UPDATE sessions SET context_floor=? WHERE id=(SELECT session_id FROM messages WHERE id=?)',(mids[0],mids[0]))
    elif change=='consent':database.execute('UPDATE users SET memory_opt_in_after=? WHERE id=?',(mids[0],uid))
    else:database.execute('UPDATE memory_l1_metadata SET valid_until=? WHERE note_id=?',(time.time()-1,ids[0]))
    assert not kernel.retrieve(uid,'restaurants',sid)['profile']


def test_service_http_builds_then_reuses_cross_chat_context_with_six_minute_ttl(database,users):
    uid=users[0]['id'];_,_,nid=scoped_note(database,uid,'I like Italian cuisine')
    kernel=KnowledgeService(database);sid=database.new_session(uid)
    original=AsyncMock(wraps=kernel.retrieval.aretrieve);kernel.retrieval.aretrieve=original
    security=MemorySecurity(config.RUNTIME)
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        first=client.post('/v1/retrieve',headers=security.headers(uid),json={'args':['Italian restaurants',sid]})
        second=client.post('/v1/retrieve',headers=security.headers(uid),json={'args':['Italian restaurants',sid]})
    assert first.status_code==200 and first.json()==second.json()
    assert first.json()['notes'][0]['id']==nid and original.await_count==1
    row=database.one("SELECT * FROM memory_context_cache WHERE kind='context'")
    assert json.loads(row['payload_json'])['notes'][0]['id']==nid
    assert row['hit_count']==1 and row['expires_at']-row['created_at']==360


def test_new_policy_cannot_reuse_pre_fix_empty_context(database,users,monkeypatch):
    import personal_agent.knowledge.engine as engine
    uid=users[0]['id'];_,_,nid=scoped_note(database,uid,'I like Italian cuisine')
    kernel=KnowledgeService(database);sid=database.new_session(uid);policy=engine.RETRIEVAL_POLICY
    monkeypatch.setattr(engine,'RETRIEVAL_POLICY','query_relevance_v2')
    old=kernel.context_key(uid,'Italian restaurants',sid,'harness','sync',None)
    empty={'profile':'','notes':[],'graph':[],'dependency_note_ids':[],'ontology_version':1,'token_count':175}
    kernel.cache.put(old,uid,sid,'harness','context',empty,kernel.cache.generation(uid))
    monkeypatch.setattr(engine,'RETRIEVAL_POLICY',policy)
    assert kernel.retrieve(uid,'Italian restaurants',sid)['notes'][0]['id']==nid


def test_normalized_matches_survive_alongside_exact_fts_matches(database,users):
    uid=users[0]['id']
    _,_,one=scoped_note(database,uid,'I like quiet restaurants')
    _,_,two=scoped_note(database,uid,'I prefer a restaurant with outdoor seating')
    result=KnowledgeService(database).retrieve(uid,'restaurants',database.new_session(uid))
    assert {n['id'] for n in result['notes']}=={one,two}


def test_historical_preference_keeps_its_supported_l2_relationship(database,users):
    from test_layered_memory import edge
    uid=users[0]['id'];old,_,nid=scoped_note(database,uid,'I prefer Marriott hotels',key='preference.hotel_brand')
    store=MemoryStore(database);store.snapshot(uid,'D2','historical-graph')
    store.save_edge(uid,'historical-graph',edge([nid]))
    result=KnowledgeService(database).retrieve(uid,'Marriott hotels',database.new_session(uid))
    assert result['notes'][0]['session_id']==old
    assert result['graph'][0]['object']=='Marriott' and result['graph'][0]['note_ids']==[nid]


async def test_llm_selector_receives_historical_scope_instead_of_current_conversation(database,users):
    from test_memory_selection import model_for
    from personal_agent.knowledge.selection import EvidenceSelection
    uid=users[0]['id'];_,_,nid=scoped_note(database,uid,'I like Italian cuisine')
    model,invoke=model_for(EvidenceSelection(note_refs=['n0'],edge_refs=[],include_profile=False))
    kernel=KnowledgeService(database,selector_model=model);sid=database.new_session(uid)
    snapshot=kernel.retrieval.snapshot(uid,'Italian restaurants',sid)
    notes=kernel.retrieval.candidate_notes(uid,snapshot)
    result=await kernel.selector.select('Italian restaurants',notes,[],snapshot.profile)
    payload=json.loads(invoke.await_args.args[0][-1].content)
    assert result.note_ids==[nid]
    assert payload['notes'][0]['scope']=='historical_conversation' and payload['notes'][0]['source_at']
