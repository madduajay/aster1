"""Qualified identity, not name similarity, is the boundary for entity memory."""
import asyncio
import json
from types import SimpleNamespace
import pytest
from personal_agent.knowledge.entity_identity import EntityIdentity,IdentityMatches,IdentityMatch,IdentityEvidence
from personal_agent.knowledge.entity_scope import EntityScope
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.layered_memory import MemoryStore
from test_active_context import Router,service,topic_decision,turn
from test_layered_memory import fact


class IdentityModel:
    """Controlled extraction fixture. Adversarial overrides test server validation."""
    def __init__(self,decide=None):self.calls=[];self.decide=decide
    def with_structured_output(self,schema,**kwargs):
        assert schema is IdentityMatches
        return SimpleNamespace(ainvoke=self.invoke)
    async def invoke(self,messages):
        payload=json.loads(messages[-1].content);self.calls.append(payload)
        if self.decide:return self.decide(payload)
        matches=[]
        for r in payload['records']:
            for target in payload['targets']:
                evidence=[]
                for q in target['qualifiers']:
                    for field in (['source'] if r['kind']=='L1' else ['text']):
                        text=r.get(field,'')
                        if target['name'] in text and q['value'] in text:
                            evidence.append(IdentityEvidence(key=q['key'],value=q['value'],source_ref=r['ref']+'.'+field,quote=text));break
                if len(evidence)==len(target['qualifiers']):
                    matches.append(IdentityMatch(record_ref=r['ref'],target_name=target['name'],status='matched',evidence=evidence));break
        return IdentityMatches(matches=matches)


def qualified(name,value,mid,*,key='city',kind='location'):
    return EntityIdentity(name=name,qualifiers=[{'kind':kind,'key':key,'value':value,'source_message':mid,'quote':value}])


def identity_router(name='Nadu',value='Chicago',topic='Dining',key='city',kind='location'):
    def choose(r):
        if not r['contexts']:return topic_decision(r,topic=topic)
        old=next((c for c in r['contexts'] if c['scope']=='specific'),None)
        attrs=old['attributes'] if old else [{'key':'subject','value':name,'kind':'entity','source_message':r['current_message']['id'],'quote':name}]
        identities=[EntityIdentity.model_validate(i) for i in old.get('entity_identities',[])] if old else [qualified(name,value,r['current_message']['id'],key=key,kind=kind)]
        return topic_decision(r,'C1',topic=topic,scope='specific',attributes=attrs).model_copy(update={'entity_identities':identities,'use_topic_memory':True})
    return Router(choose)


async def component(db,uid,*,name='Nadu',value='Chicago',topic='Dining',key='city',kind='location',model=None):
    kernel=service(db,identity_router(name,value,topic,key,kind));kernel.identity_matcher.model=model or IdentityModel()
    sid=db.new_session(uid);await turn(kernel,uid,sid,'General '+topic+' recommendations')
    result=(await turn(kernel,uid,sid,f'Tell me about {name} in {value}'))[1]
    ref=result['cache']['contexts'][0]
    payload=json.loads(db.one('SELECT payload_json FROM memory_context_cache WHERE cache_key=?',(ref['cache_key'],))['payload_json']) if db.one('SELECT 1 FROM memory_context_cache WHERE cache_key=?',(ref['cache_key'],)) else None
    return kernel,sid,result,payload


async def test_nadu_chicago_excludes_phoenix_and_unqualified_history_at_all_layers(database,users):
    uid=users[0]['id'];store=MemoryStore(database)
    _,_,right=fact(database,uid,'I prefer a window table at Nadu in Chicago','preference.nadu.chicago')
    _,_,wrong=fact(database,uid,'I prefer a booth at Nadu in Phoenix','preference.nadu.phoenix')
    _,_,bare=fact(database,uid,'I want Nadu for 2 people tomorrow','preference.nadu.unqualified')
    fact(database,uid,'I prefer Indian cuisine','preference.dining')
    ids=['fact:'+str(n) for n in [right,wrong,bare]];store.snapshot(uid,'D2','identity-graph')
    # The existing canonical node has conflated same-name evidence. An edge
    # with mixed Chicago/Phoenix citations must be excluded as a whole.
    store.save_edge(uid,'identity-graph',{'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers',
        'object':{'entity_type':'Restaurant','label':'Nadu'},'note_ids':ids,'confidence':.99})
    store.save_profile(uid,'identity-graph','',ids,[
        {'kind':'explicit_fact','text':'User prefers a window table at Nadu in Chicago.','note_ids':[ids[0]],'confidence':.99},
        {'kind':'explicit_fact','text':'User prefers a booth at Nadu in Phoenix.','note_ids':[ids[1]],'confidence':.99},
        {'kind':'explicit_fact','text':'User wants Nadu for 2 people.','note_ids':[ids[2]],'confidence':.99}])
    kernel,sid,result,payload=await component(database,uid)
    assert {n['id'] for n in payload['notes']}=={ids[0]}
    assert payload['graph']==[]
    assert payload['profile']=='User prefers a window table at Nadu in Chicago.'
    assert ids[1] not in payload['dependency_note_ids'] and ids[2] not in payload['dependency_note_ids']
    assert 'Indian cuisine' not in str(payload)
    assert result['cache']['contexts'][1]['cache_hit']
    follow=(await turn(kernel,uid,sid,'What about availability?'))[1]
    assert follow['resolved_context']['context_id']==result['resolved_context']['context_id']
    assert all(c['cache_hit'] for c in follow['cache']['contexts'])
    assert len(kernel.identity_matcher.model.calls)==1


async def test_no_qualified_history_is_empty_not_a_name_only_fallback(database,users):
    uid=users[0]['id'];fact(database,uid,'I requested Nadu in Phoenix','preference.nadu.phoenix')
    fact(database,uid,'I requested Nadu for 2','preference.nadu')
    _,_,result,payload=await component(database,uid)
    assert result['cache']['contexts'][0]['content_status']=='empty'
    assert payload['notes']==[] and payload['graph']==[] and payload['profile']==''
    assert payload['entity_identity']['status']=='ambiguous_or_conflicting'


async def test_missing_target_identity_never_queries_model_or_accepts_same_name(database,users):
    uid=users[0]['id'];kernel=KnowledgeService(database)
    fact(database,uid,'I prefer Nadu in Phoenix','preference.nadu')
    scope=EntityScope.resolve(kernel.repository,uid,['Nadu']);model=IdentityModel();kernel.identity_matcher.model=model
    bound=await kernel.identity_matcher.bind(scope,uid,None)
    assert bound.identity_status=='ambiguous_target' and not model.calls
    assert bound.notes(kernel.repository,uid,kernel.repository.retrieval_notes(uid))==[]


async def test_note_summary_cannot_invent_identity_missing_from_its_original_source(database,users):
    uid=users[0]['id']
    from test_entity_memory_scope import historical
    nid=historical(database,uid,'I requested Nadu for two people.')
    database.execute('UPDATE memory_l1 SET text=? WHERE id=?',('User requested Nadu in Chicago for two people.',nid))
    def unsupported_summary(p):
        r=next(r for r in p['records'] if r['kind']=='L1')
        return IdentityMatches(matches=[IdentityMatch(record_ref=r['ref'],target_name='Nadu',status='matched',evidence=[
            IdentityEvidence(key='city',value='Chicago',source_ref=r['ref']+'.text',quote=r['text'])])])
    _,_,_,payload=await component(database,uid,model=IdentityModel(unsupported_summary))
    assert payload['notes']==[] and payload['profile']=='' and payload['graph']==[]


@pytest.mark.parametrize('lie',['fabricated_value','other_record_quote','wrong_source','duplicate_decision','wrong_target'])
async def test_invalid_model_identity_claims_cannot_admit_a_record(database,users,lie):
    uid=users[0]['id'];fact(database,uid,'I prefer Nadu in Phoenix','preference.nadu')
    def decide(p):
        r=p['records'][0];q=p['targets'][0]['qualifiers'][0]
        evidence=IdentityEvidence(key=q['key'],value=q['value'],source_ref=r['ref']+'.text',quote=r['text'])
        if lie=='other_record_quote':evidence=evidence.model_copy(update={'quote':'I prefer Nadu in Chicago'})
        if lie=='wrong_source':evidence=evidence.model_copy(update={'source_ref':'n999.source'})
        m=IdentityMatch(record_ref=r['ref'],target_name='Other Nadu' if lie=='wrong_target' else 'Nadu',status='matched',evidence=[evidence])
        return IdentityMatches(matches=[m,m] if lie=='duplicate_decision' else [m])
    _,_,_,payload=await component(database,uid,model=IdentityModel(decide))
    assert not payload['notes'] and not payload['profile'] and not payload['graph']


async def test_identity_from_own_source_can_qualify_a_short_note(database,users):
    uid=users[0]['id'];_,_,fid=fact(database,uid,'I prefer a quiet corner at Nadu in Chicago','preference.nadu')
    database.execute('UPDATE memory_l1 SET text=? WHERE id=?',('User prefers a quiet corner at Nadu','fact:'+str(fid)))
    # sync_facts regenerates fact-backed text, so use a persisted authored note.
    from test_entity_memory_scope import historical
    nid=historical(database,uid,'I visited Nadu in Chicago and liked the quiet corner.')
    database.execute('UPDATE memory_l1 SET text=? WHERE id=?',('User liked the quiet corner at Nadu',nid))
    _,_,_,payload=await component(database,uid)
    assert nid in {n['id'] for n in payload['notes']}
    assert next(n for n in payload['notes'] if n['id']==nid)['scope']=='historical_conversation'


async def test_provider_failure_is_empty_and_not_cached_as_verified_absence(database,users):
    uid=users[0]['id'];fact(database,uid,'I prefer Nadu in Chicago','preference.nadu')
    def fail(_):raise TimeoutError()
    kernel,sid,result,payload=await component(database,uid,model=IdentityModel(fail))
    assert payload is None and result['cache']['contexts'][0]['content_status']=='empty'
    assert result['cache']['contexts'][0]['entity_identity']['status']=='identity_verification_failed'
    kernel.identity_matcher.model=IdentityModel()
    follow=(await turn(kernel,uid,sid,'What about availability?'))[1]
    assert not follow['cache']['contexts'][0]['cache_hit'] and follow['cache']['contexts'][0]['content_status']=='available'


async def test_disambiguation_for_25_users_across_entity_kinds(database,users):
    for i in range(11,26):database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(f'disambiguation-{i}',f'user{i:02}',users[0]['password']))
    families=[('Dining','Nadu','Chicago','Phoenix','city','location'),('Travel','Harbor House','Boston','Portland','city','location'),
        ('Shopping','Acme Laptop','Pro 2026','Air 2025','model','variant'),('People','Alex Kim','North Company','South Company','employer','organization'),
        ('Learning','Graph Theory','Third Edition','First Edition','edition','variant')]
    context_ids=set()
    for user,(topic,name,right,wrong,key,kind) in zip(database.rows('SELECT id FROM users ORDER BY username'),families*5):
        uid=user['id'];_,_,fid=fact(database,uid,f'I like {name} at {right}','preference.entity.right')
        fact(database,uid,f'I like {name} at {wrong}','preference.entity.wrong')
        fact(database,uid,f'I like {name}','preference.entity.unknown')
        _,_,result,payload=await component(database,uid,name=name,value=right,topic=topic,key=key,kind=kind)
        assert {n['id'] for n in payload['notes']}=={'fact:'+str(fid)}
        assert result['resolved_context']['context_id'] not in context_ids
        context_ids.add(result['resolved_context']['context_id'])


async def test_same_name_different_identity_gets_separate_context_and_return(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);step=0
    def choose(r):
        nonlocal step
        step+=1
        if step==1:return topic_decision(r)
        value='Chicago' if step in {2,4} else 'Phoenix';mid=r['current_message']['id']
        attrs=[{'key':'venue','value':'Nadu','kind':'entity','source_message':mid,'quote':'Nadu'}]
        return topic_decision(r,'C2' if step>2 else 'C1',scope='specific',attributes=attrs).model_copy(update={'entity_identities':[qualified('Nadu',value,mid)]})
    kernel=service(database,Router(choose));kernel.identity_matcher.model=IdentityModel()
    results=[(await turn(kernel,uid,sid,text))[1] for text in ['Dining recommendations','Details on Nadu in Chicago','Details on Nadu in Phoenix','Back to Nadu in Chicago']]
    assert [r['resolved_context']['context_label'] for r in results]==['SC1','SC2','SC3','SC2']
    assert results[1]['cache']['cache_key']!=results[2]['cache']['cache_key']
    assert results[3]['cache']['cache_hit']


async def test_named_history_scope_cannot_bypass_disambiguation(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    fact(database,uid,'I visited Nadu in Phoenix','preference.nadu')
    def choose(r):
        mid=r['current_message']['id']
        return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Nadu','kind':'entity','source_message':mid,'quote':'Nadu'}]).model_copy(update={'scope_kind':'history'})
    kernel=service(database,Router(choose));kernel.identity_matcher.model=IdentityModel()
    result=(await turn(kernel,uid,sid,'What did I ask about Nadu last month?'))[1]
    assert result['memory']['notes']==[] and result['memory']['profile']==''
    assert result['cache']['entity_identity']['status']=='ambiguous_target'


async def test_identity_evidence_from_a_foreign_conversation_is_rejected(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);foreign=database.new_session(users[1]['id'])
    fact(database,uid,'I prefer Nadu in Phoenix','preference.nadu')
    other_mid=database.message(users[1]['id'],foreign,'user','Nadu in Chicago')
    def choose(r):
        mid=r['current_message']['id']
        return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Nadu','kind':'entity','source_message':mid,'quote':'Nadu'}]).model_copy(update={'entity_identities':[qualified('Nadu','Chicago',other_mid)]})
    result=(await turn(service(database,Router(choose)),uid,sid,'Tell me about Nadu'))[1]
    assert result['resolved_context']['scope_kind']=='entity'
    assert result['resolved_context']['entity_identities']==[]
    assert 'Unsupported entity identity qualifier' in result['resolved_context']['attribute_warnings']
    assert result['memory']['notes']==[] and result['memory']['graph']==[] and result['memory']['profile']==''


async def test_invalid_optional_assistant_details_do_not_destroy_grounded_entity_identity(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    source=database.message(uid,sid,'assistant','Nadu in Chicago opens at 5pm.')
    def choose(r):
        mid=r['current_message']['id']
        attrs=[{'key':'venue','value':'Nadu','kind':'entity','source_message':mid,'quote':'Nadu'},
            {'key':'requested_time','value':'5pm','kind':'constraint','source_message':source,'quote':'5pm'}]
        return topic_decision(r,scope='specific',attributes=attrs).model_copy(update={'entity_identities':[qualified('Nadu','Chicago',source)]})
    result=(await turn(service(database,Router(choose)),uid,sid,'Tell me more about Nadu'))[1]
    r=result['resolved_context']
    assert r['context_label']=='SC1' and r['scope_kind']=='entity' and r['failure'] is None
    assert r['entity_identities'][0]['qualifiers'][0]['value']=='Chicago'
    assert [a['key'] for a in r['attributes']]==['venue']
    assert r['attribute_warnings']==['Assistant text is not a user constraint']


async def test_cuisine_or_vibe_cannot_be_used_as_an_identity_discriminator(database,users):
    uid=users[0]['id'];kernel=KnowledgeService(database)
    fact(database,uid,'I like Nadu for Indian cuisine','preference.nadu')
    identity=qualified('Nadu','Indian',1,key='cuisine',kind='variant').model_dump()
    scope=EntityScope.resolve(kernel.repository,uid,['Nadu'],[identity]);kernel.identity_matcher.model=IdentityModel()
    bound=await kernel.identity_matcher.bind(scope,uid,None)
    assert bound.identity_status=='ambiguous_target' and not kernel.identity_matcher.model.calls


async def test_authenticated_http_context_uses_only_qualified_venue_memory(database,users):
    import httpx
    from personal_agent import config
    from personal_agent.knowledge.app import create_app
    from personal_agent.memory_client import MemoryGateway
    uid=users[0]['id'];_,_,right=fact(database,uid,'I like Nadu in Chicago','preference.nadu.chicago')
    fact(database,uid,'I like Nadu in Phoenix','preference.nadu.phoenix')
    fact(database,uid,'I prefer Indian cuisine','preference.dining')
    kernel=service(database,identity_router());kernel.identity_matcher.model=IdentityModel();sid=database.new_session(uid)
    app=create_app(kernel,runtime=config.RUNTIME)
    async with app.router.lifespan_context(app):
        gateway=MemoryGateway(url='https://memory.test',runtime=config.RUNTIME,transport=httpx.ASGITransport(app=app));results=[]
        for text in ['Dining recommendations','Details on Nadu in Chicago','Availability there tonight']:
            mid=database.message(uid,sid,'user',text);results.append(await gateway.acall('resolve_retrieve',uid,sid,mid))
        assert [r['resolved_context']['context_label'] for r in results]==['SC1','SC2','SC2']
        for result in results[1:]:
            key=result['cache']['contexts'][0]['cache_key'];payload=json.loads(database.one('SELECT payload_json FROM memory_context_cache WHERE cache_key=?',(key,))['payload_json'])
            assert [n['id'] for n in payload['notes']]==['fact:'+str(right)]
            assert result['cache']['contexts'][1]['context_label']=='SC1'
        assert results[2]['cache']['lookup_result']=='hit'


async def test_qualified_graph_edge_retains_only_same_entity_evidence(database,users):
    uid=users[0]['id'];_,_,fid=fact(database,uid,'I like a window table at Nadu in Chicago','preference.nadu')
    store=MemoryStore(database);store.snapshot(uid,'D2','qualified-link')
    store.save_edge(uid,'qualified-link',{'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers',
        'object':{'entity_type':'Restaurant','label':'Nadu'},'note_ids':['fact:'+str(fid)],'confidence':.99})
    _,_,_,payload=await component(database,uid)
    assert len(payload['graph'])==1 and payload['graph'][0]['note_ids']==['fact:'+str(fid)]


async def test_comparison_summary_cannot_borrow_another_entitys_qualified_notes(database,users):
    uid=users[0]['id'];kernel=KnowledgeService(database,identity_model=IdentityModel())
    _,mid,fid=fact(database,uid,'I like Alpha in Chicago','preference.alpha');store=MemoryStore(database)
    store.snapshot(uid,'D2','comparison-proof')
    store.save_profile(uid,'comparison-proof','User likes Beta in Chicago.',['fact:'+str(fid)])
    identities=[qualified(name,'Chicago',mid).model_dump() for name in ['Alpha','Beta']]
    scope=EntityScope.resolve(kernel.repository,uid,['Alpha','Beta'],identities)
    bound=await kernel.identity_matcher.bind(scope,uid,None)
    assert bound.notes(kernel.repository,uid,kernel.repository.retrieval_notes(uid))
    assert bound.profile(kernel.repository,uid,['fact:'+str(fid)])['text']==''


async def test_editing_identity_source_removes_stale_context_from_routing_candidates(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    city_mid=database.message(uid,sid,'user','Find restaurants in Chicago')
    def choose(r):
        mid=r['current_message']['id']
        return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Nadu','kind':'entity','source_message':mid,'quote':'Nadu'}]).model_copy(update={'entity_identities':[qualified('Nadu','Chicago',city_mid)]})
    kernel=service(database,Router(choose));mid,result=await turn(kernel,uid,sid,'Tell me about Nadu')
    database.execute('UPDATE messages SET content=? WHERE id=?',('Find restaurants in Phoenix',city_mid))
    sources=kernel.active_context.sources(uid,sid,mid)
    assert kernel.active_context.candidates(uid,sid,sources,kernel.active_context.guard(uid,sid))==[]
    retried=await kernel.active_context.resolve(uid,sid,mid)
    assert retried['context_id']!=result['resolved_context']['context_id']
    assert retried['entity_identities']==[]
