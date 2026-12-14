"""C2 is entity memory; C1 is the separately selected general preference context."""
import json
from unittest.mock import AsyncMock
import pytest
import httpx
from personal_agent import config
from personal_agent.knowledge.entity_scope import EntityScope
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.layered_memory import MemoryStore
from test_active_context import Router,topic_decision,service,turn
from test_layered_memory import fact


def router_for(name='Semma',topic='Dining',support=True):
    def choose(r):
        if not r['contexts']:return topic_decision(r,topic=topic)
        old=next((c for c in r['contexts'] if c['scope']=='specific' and c['focus_entities']==[name]),None)
        attrs=old['attributes'] if old else [{'key':'entity','value':name,'kind':'entity','source_message':r['current_message']['id'],'quote':name}]
        result=topic_decision(r,old['ref'] if old else None,topic=topic,scope='specific',attributes=attrs)
        return result.model_copy(update={'use_topic_memory':support})
    return Router(choose)


def stored(cache,kernel):
    return json.loads(kernel.db.one('SELECT payload_json FROM memory_context_cache WHERE cache_key=?',(cache['cache_key'],))['payload_json'])


def historical(db,uid,text,kind='event'):
    sid=db.new_session(uid);mid=db.message(uid,sid,'user',text);store=MemoryStore(db)
    eid=next(e['id'] for e in store.episodes(uid,limit=1000) if e['kind']=='message' and e['source_id']==mid)
    job='history:'+str(mid);store.snapshot(uid,'D1',job,episode_ids=[eid])
    return store.save_note(uid,job,{'text':text,'evidence':text,'source_message':mid,'kind':kind,
        'memory_key':'history.entity','durable':False,'subject':'user','sensitivity':'ordinary','confidence':.99})


async def test_empty_c2_caches_no_generic_notes_graph_profile_or_agent_patterns(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    _,_,fid=fact(database,uid,'I prefer Indian cuisine and dining at 7 pm','preference.dining')
    store=MemoryStore(database);store.snapshot(uid,'D2','general-profile');nid='fact:'+str(fid)
    store.save_profile(uid,'general-profile','User prefers Indian cuisine and dining at 7 pm',[nid])
    kernel=service(database,router_for());kernel.add_agent_memory=lambda user,query,value,budget=None:{**value,'agent_memory':{'profile':'Broad shared patterns'}}
    broad=(await turn(kernel,uid,sid,'Recommend dining options'))[1]
    empty=(await turn(kernel,uid,sid,'Semma availability at 7 pm'))[1]
    primary,supporting=empty['cache']['contexts'];payload=stored(primary,kernel)
    assert primary['context_label']=='SC2' and primary['content_status']=='empty'
    assert not payload['notes'] and not payload['graph'] and payload['profile']=='' and payload['dependency_note_ids']==[]
    assert 'agent_memory' not in payload
    assert supporting['context_label']=='SC1' and supporting['cache_hit']
    assert 'Indian' in str(empty['memory'])
    assert broad['memory']['notes']==empty['memory']['notes']
    follow=(await turn(kernel,uid,sid,'What about its availability?'))[1]
    assert follow['cache']['lookup_result']=='hit' and follow['cache']['contexts'][0]['content_status']=='empty'


async def test_unqualified_entity_history_is_ambiguous_even_with_direct_graph_links(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    fact(database,uid,'I prefer quiet restaurants','preference.dining.atmosphere')
    _,_,specific=fact(database,uid,'I prefer a window table at Semma','preference.semma.seating')
    booking=historical(database,uid,'I reported a past booking at Semma on December 1, 2026.')
    other=historical(database,uid,'I reported a past booking at Bungalow on December 2, 2026.')
    store=MemoryStore(database);job='venue-graph';store.snapshot(uid,'D2',job)
    store.save_edge(uid,job,{'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers',
        'object':{'entity_type':'Restaurant','label':'Semma'},'note_ids':['fact:'+str(specific)],'confidence':.99})
    kernel=service(database,router_for());await turn(kernel,uid,sid,'Recommend dining')
    result=(await turn(kernel,uid,sid,'Details on Semma'))[1]
    payload=stored(result['cache']['contexts'][0],kernel)
    assert payload['notes']==[] and payload['entity_identity']['status']=='ambiguous_target'
    assert other not in payload['dependency_note_ids'] and 'quiet restaurants' not in str(payload)
    assert payload['graph']==[] and booking not in payload['dependency_note_ids']


async def test_unqualified_entity_l3_is_not_identity_evidence(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    _,_,general=fact(database,uid,'I prefer Indian cuisine','preference.dining.cuisine')
    _,_,specific=fact(database,uid,'I prefer a window table at Semma','preference.semma.seating')
    store=MemoryStore(database);job='scoped-profile';store.snapshot(uid,'D2',job)
    ids=['fact:'+str(general),'fact:'+str(specific)]
    store.save_profile(uid,job,'',ids,[{'kind':'explicit_fact','text':'User prefers Indian cuisine.','note_ids':[ids[0]],'confidence':.99},
        {'kind':'explicit_fact','text':'User prefers a window table at Semma.','note_ids':[ids[1]],'confidence':.99}])
    kernel=service(database,router_for());await turn(kernel,uid,sid,'Recommend dining')
    result=(await turn(kernel,uid,sid,'Details on Semma'))[1];payload=stored(result['cache']['contexts'][0],kernel)
    assert payload['profile']==''
    assert ids[0] not in payload['dependency_note_ids']


def test_alias_and_phrase_binding_do_not_use_semantic_similarity_or_user_hub(database,users):
    uid=users[0]['id'];other=users[1]['id'];kernel=KnowledgeService(database)
    _,_,fid=fact(database,uid,'I prefer a window table at Semma','preference.semma.seating')
    fact(database,uid,'I like Semmax cafe','preference.semmax')
    fact(database,uid,'I prefer quiet dining','preference.dining')
    fact(database,other,'I prefer a corner at Semma','preference.semma')
    store=kernel.repository.store;job='alias';store.snapshot(uid,'D2',job)
    store.save_edge(uid,job,{'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers',
        'object':{'entity_type':'Restaurant','label':'Semma'},'note_ids':['fact:'+str(fid)],'confidence':.99})
    node=database.one("SELECT id FROM memory_l2_entities WHERE user_id=? AND label='Semma'",(uid,))['id']
    database.execute("INSERT INTO memory_l2_entity_index(user_id,entity_type,normalized_alias,entity_id) VALUES(?,'Restaurant','semma nyc',?)",(uid,node))
    scope=EntityScope.resolve(kernel.repository,uid,['Semma NYC'])
    chosen=scope.notes(kernel.repository,uid,kernel.repository.retrieval_notes(uid,include_history=True))
    assert chosen==[]
    assert [n['id'] for n in scope.candidates(kernel.repository,uid,kernel.repository.retrieval_notes(uid,include_history=True))]==['fact:'+str(fid)]
    assert not scope.mentions('Semmax cafe')


async def test_empty_entity_short_circuits_embedding_and_selector(database,users):
    uid=users[0]['id'];kernel=KnowledgeService(database)
    fact(database,uid,'I prefer Indian cuisine','preference.dining')
    scope=EntityScope.resolve(kernel.repository,uid,['Semma'])
    kernel.retrieval.client=type('Provider',(),{'embeddings':type('Embeddings',(),{'create':AsyncMock(side_effect=AssertionError('No embedding needed'))})()})()
    result=await kernel.retrieval.aretrieve(uid,'Dining Semma 7 pm',entity_scope=scope)
    assert not result['notes'] and not result['profile'] and not result['graph']
    kernel.retrieval.client.embeddings.create.assert_not_awaited()


async def test_http_service_returns_empty_entity_component_with_separate_topic_cache(database,users):
    from personal_agent.knowledge.app import create_app
    from personal_agent.memory_client import MemoryGateway
    uid=users[0]['id'];sid=database.new_session(uid)
    fact(database,uid,'I prefer Indian cuisine and dining at 7 pm','preference.dining')
    kernel=service(database,router_for());app=create_app(kernel)
    async with app.router.lifespan_context(app):
        gateway=MemoryGateway(url='https://memory.test',runtime=config.RUNTIME,transport=httpx.ASGITransport(app=app))
        first=database.message(uid,sid,'user','Recommend dining')
        await gateway.acall('resolve_retrieve',uid,sid,first)
        second=database.message(uid,sid,'user','Semma availability at 7 pm')
        result=await gateway.acall('resolve_retrieve',uid,sid,second)
        c2,c1=result['cache']['contexts']
        assert c2['content_status']=='empty' and c1['cache_hit']
        assert all(n['memory_key']=='preference.dining' for n in result['memory']['notes'])
        assert stored(c2,kernel)['notes']==[]


async def test_unqualified_identity_abstains_for_25_users_and_multiple_entity_domains(database,users):
    for i in range(11,26):database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(f'entity-user-{i}',f'user{i:02}','unused'))
    families=[('Dining','Semma'),('Travel','Riverton Lodge'),('Shopping','Acme Laptop'),('Fitness','Tempo Studio'),('Learning','Graph Theory')]
    for user,(topic,name) in zip(database.rows('SELECT id FROM users ORDER BY username'),families*5):
        uid=user['id'];sid=database.new_session(uid)
        fact(database,uid,f'I prefer general {topic} options','preference.'+topic.casefold())
        _,_,fid=fact(database,uid,f'I like {name} for its setting','preference.entity')
        kernel=service(database,router_for(name,topic));await turn(kernel,uid,sid,'General '+topic+' preferences')
        result=(await turn(kernel,uid,sid,'Details on '+name))[1]
        primary=stored(result['cache']['contexts'][0],kernel)
        assert primary['notes']==[] and primary['entity_identity']['status']=='ambiguous_target'
        assert 'general '+topic not in str(primary)
