import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock

import pytest
from fastapi.testclient import TestClient

from personal_agent import config
from personal_agent.knowledge.active_context import ActiveContextResolver,ContextDecision
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.security import MemorySecurity
from personal_agent.knowledge.session_inspection import inspect_session,prompt_memory
from test_layered_memory import fact


class Router:
    def __init__(self,decide):self.decide=decide;self.calls=[]
    def with_structured_output(self,schema,**kwargs):
        assert schema is ContextDecision
        return SimpleNamespace(ainvoke=self.invoke)
    async def invoke(self,messages):
        value=json.loads(messages[-1].content);self.calls.append(value)
        result=self.decide(value)
        if asyncio.iscoroutine(result):result=await result
        return result


def decision(request,ref=None,*,label='Thai restaurants',intent='Thai restaurant recommendations in New York',
             attributes=None,needs=None,standalone=True):
    current=request['current_message'];mid=current['id']
    old=next((c for c in request['contexts'] if c['ref']==ref),None)
    state={k:old[k] for k in ('label','intent','attributes','memory_needs')} if old else {
        'label':label,'intent':intent,'attributes':attributes or [],'memory_needs':needs or ['Dining preferences']}
    return ContextDecision(context_ref=ref,**state,source_message_ids=[mid],standalone=standalone,
        confidence=.95,reason='Resolved from the current request and cited context.')


def service(db,router):
    kernel=KnowledgeService(db,selector_model=router)
    # Isolate context routing from the independently tested optional evidence judge.
    kernel.selector=None;kernel.retrieval.selector=None
    return kernel


async def turn(kernel,user,session,text):
    mid=kernel.db.message(user,session,'user',text)
    result=await kernel.acall('resolve_retrieve',user,(session,mid))
    kernel.db.message(user,session,'assistant','Options are available for this request.')
    return mid,result


async def test_nine_turn_context_switch_and_return_reuses_correct_cache(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    refs=[None,'C1','C1',None,'C2','C1','C1','C2',None];index=[0]
    def choose(request):
        i=index[0];index[0]+=1
        if i==3:return decision(request,label='Paris hotels',intent='Hotel recommendations in Paris',needs=['Hotel preferences'])
        if i==8:return decision(request,label='Keyboards',intent='Mechanical keyboard recommendations',needs=['Keyboard preferences'])
        return decision(request,refs[i],standalone=i in {0,3,8})
    kernel=service(database,Router(choose));retrieval=AsyncMock(wraps=kernel.retrieval.aretrieve);kernel.retrieval.aretrieve=retrieval
    texts=['Find Thai restaurants in New York','Which one is best?','Give me three choices','Find hotels in Paris',
        'Compare those hotels','Back to the Thai restaurants in New York','Rank those restaurants',
        'Back to the Paris hotels','Help me choose a mechanical keyboard']
    results=[(await turn(kernel,user,sid,t))[1] for t in texts]
    assert [r['resolved_context']['context_label'] for r in results]==['SC1','SC1','SC1','SC2','SC2','SC1','SC1','SC2','SC3']
    assert [r['cache']['cache_hit'] for r in results]==[False,True,True,False,True,True,True,True,False]
    assert results[5]['resolved_context']['transition']=='return' and results[7]['resolved_context']['transition']=='return'
    assert retrieval.await_count==3
    assert results[0]['cache']['cache_key']==results[5]['cache']['cache_key']
    assert results[3]['cache']['cache_key']!=results[5]['cache']['cache_key']
    assert len(database.rows('SELECT * FROM memory_session_contexts'))==3


async def test_entity_and_constraint_refinement_retrieves_fresh_memory(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        if not r['contexts']:return decision(r)
        value=decision(r,'C1',standalone=False).model_dump()
        value['attributes']=[{'key':'budget','value':'$500','kind':'constraint','source_message':r['current_message']['id'],'quote':'$500'}]
        value['memory_needs']=['Dining preferences','Budget constraints']
        return ContextDecision(**value)
    kernel=service(database,Router(choose))
    first=(await turn(kernel,uid,sid,'Find Thai restaurants in New York'))[1]
    second=(await turn(kernel,uid,sid,'My budget is $500'))[1]
    assert first['resolved_context']['context_id']==second['resolved_context']['context_id']
    assert second['resolved_context']['transition']=='refine' and second['resolved_context']['revision']==2
    assert not second['cache']['cache_hit'] and first['cache']['cache_key']!=second['cache']['cache_key']
    assert '$500' in second['resolved_context']['retrieval_query']


async def test_return_restores_context_own_constraints_not_intervening_topic(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);index=[0]
    def choose(r):
        i=index[0];index[0]+=1
        if i==2:return decision(r,'C1',standalone=False)
        value='$100' if i==0 else '$900'
        return decision(r,label='Dining' if i==0 else 'Hotels',intent='Dining recommendations' if i==0 else 'Hotel recommendations',
            needs=['Dining preferences'] if i==0 else ['Hotel preferences'],attributes=[{
                'key':'budget','value':value,'kind':'constraint','source_message':r['current_message']['id'],'quote':value}])
    kernel=service(database,Router(choose))
    first=(await turn(kernel,uid,sid,'Find dinner under $100'))[1]
    await turn(kernel,uid,sid,'Find hotels under $900')
    restored=(await turn(kernel,uid,sid,'Back to dinner'))[1]
    assert restored['cache']['cache_key']==first['cache']['cache_key'] and restored['cache']['cache_hit']
    assert '$100' in restored['resolved_context']['retrieval_query'] and '$900' not in restored['resolved_context']['retrieval_query']


async def test_expired_context_cache_is_rebuilt_without_losing_context_id(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    kernel=service(database,Router(lambda r:decision(r,'C1' if r['contexts'] else None,standalone=False)))
    first=(await turn(kernel,uid,sid,'Find Thai restaurants'))[1]
    database.execute('UPDATE memory_context_cache SET expires_at=1')
    second=(await turn(kernel,uid,sid,'Which one is best?'))[1]
    assert first['resolved_context']['context_id']==second['resolved_context']['context_id'] and not second['cache']['cache_hit']


async def test_acknowledgements_and_standalone_retries_skip_routing_model(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);router=Router(lambda r:decision(r))
    kernel=service(database,router)
    first=(await turn(kernel,uid,sid,'Find Thai restaurants'))[1]
    repeated=(await turn(kernel,uid,sid,'Find Thai restaurants'))[1]
    yes=(await turn(kernel,uid,sid,'yes'))[1]
    assert len(router.calls)==1
    assert repeated['resolved_context']['method']=='exact_repeat' and yes['resolved_context']['method']=='acknowledgement'
    assert first['cache']['cache_key']==repeated['cache']['cache_key']==yes['cache']['cache_key']


@pytest.mark.parametrize('failure',['timeout','invalid_ref','foreign_citation','assistant_constraint','invented_value'])
async def test_failed_or_unsupported_resolution_uses_fresh_scope(database,users,failure):
    uid=users[0]['id'];sid=database.new_session(uid)
    async def choose(r):
        if failure=='timeout':await asyncio.sleep(.1)
        data=decision(r).model_dump()
        if failure=='invalid_ref':data['context_ref']='C999'
        elif failure=='foreign_citation':data['source_message_ids']=[999999]
        elif failure=='invented_value':data['attributes']=[{'key':'place','value':'Invented place','kind':'entity','source_message':r['current_message']['id'],'quote':'Find Thai restaurants'}]
        elif failure=='assistant_constraint':
            prior=r['recent_dialogue'][0];data['attributes']=[{'key':'budget','value':'$500','kind':'constraint','source_message':prior['id'],'quote':'$500'}]
        return ContextDecision(**data)
    database.message(uid,sid,'assistant','Suggested budget $500')
    kernel=service(database,Router(choose));kernel.active_context.timeout=.01 if failure=='timeout' else 1
    _,result=await turn(kernel,uid,sid,'Find Thai restaurants')
    assert result['resolved_context']['method']=='fallback' and result['resolved_context']['failure']
    assert not result['cache']['cache_hit']
    assert 'Invented place' not in result['resolved_context']['retrieval_query']


async def test_contexts_and_cache_are_isolated_for_all_25_users_and_other_sessions(database,users):
    for i in range(11,26):database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(f'context-user-{i}',f'user{i:02}',users[0]['password']))
    all_users=database.rows('SELECT id FROM users ORDER BY username')
    kernel=service(database,Router(lambda r:decision(r)));ids=set();keys=set()
    for user in all_users:
        sid=database.new_session(user['id']);_,result=await turn(kernel,user['id'],sid,'Find Thai restaurants')
        assert result['resolved_context']['context_label']=='SC1' and not result['cache']['cache_hit']
        ids.add(result['resolved_context']['context_id']);keys.add(result['cache']['cache_key'])
    assert len(ids)==len(keys)==25
    with pytest.raises(LookupError):await kernel.resolve_retrieve(all_users[1]['id'],sid,1)
    other=database.new_session(all_users[0]['id']);_,result=await turn(kernel,all_users[0]['id'],other,'Find Thai restaurants')
    assert result['resolved_context']['context_label']=='SC1' and result['resolved_context']['context_id'] not in ids


async def test_source_withdrawal_prevents_reactivation(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    kernel=service(database,Router(lambda r:decision(r,'C1' if r['contexts'] else None,standalone=False)))
    first_mid,first=await turn(kernel,uid,sid,'Find Thai restaurants')
    database.execute("INSERT INTO context_exclusions VALUES(?,'withdrawn')",(first_mid,))
    _,second=await turn(kernel,uid,sid,'Back to the restaurants')
    assert first['resolved_context']['context_id']!=second['resolved_context']['context_id'] and not second['cache']['cache_hit']


async def test_duplicate_resolution_is_idempotent_and_dashboard_reports_original_lookup(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);router=Router(lambda r:decision(r));kernel=service(database,router)
    mid,result=await turn(kernel,uid,sid,'Find Thai restaurants')
    again=await kernel.resolve_retrieve(uid,sid,mid)
    assert len(router.calls)==1 and again['cache']['cache_hit']
    state=inspect_session(database,uid,sid)
    assert state['messages'][0]['memory_lookup']['lookup_result']=='miss'
    evidence=prompt_memory(database,uid,sid,mid)
    assert evidence['resolution']['context_label']=='SC1' and evidence['lookup']['lookup_result']=='miss'
    assert evidence['status']=='unavailable' # No harness was executed in this test.


async def test_http_context_resolution_uses_bound_owner_and_returns_cache_provenance(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Find Thai restaurants')
    kernel=service(database,Router(lambda r:decision(r)));security=MemorySecurity(config.RUNTIME)
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        body={'args':[sid,mid],'asynchronous':True}
        assert client.post('/v1/resolve_retrieve',headers=security.headers(uid,'dining'),json=body).status_code==403
        assert client.post('/v1/resolve_retrieve',headers=security.headers(users[1]['id']),json=body).status_code==404
        response=client.post('/v1/resolve_retrieve',headers=security.headers(uid),json=body)
        assert response.status_code==200
        value=response.json();assert value['resolved_context']['context_label']=='SC1' and value['cache']['lookup_result']=='miss'
        assert value['cache']['expires_at']-value['cache']['created_at']==360


async def test_nonempty_memory_is_topic_relevant_and_restored_from_cache(database,users):
    uid=users[0]['id'];fact(database,uid,'I like Thai cuisine','preference.cuisine')
    fact(database,uid,'I prefer quiet hotels','preference.hotel');fact(database,uid,'My favorite color is white','preference.color')
    sid=database.new_session(uid);index=[0]
    def choose(r):
        i=index[0];index[0]+=1
        if i==1:return decision(r,label='Hotels',intent='Find quiet hotels in Paris',needs=['Hotel preferences'])
        return decision(r,'C1' if i==2 else None,standalone=i!=2)
    kernel=service(database,Router(choose))
    _,first=await turn(kernel,uid,sid,'Find Thai restaurants in New York')
    _,hotel=await turn(kernel,uid,sid,'Find quiet hotels in Paris')
    _,restored=await turn(kernel,uid,sid,'Back to the Thai restaurants')
    assert [n['text'] for n in first['memory']['notes']]==['I like Thai cuisine']
    assert [n['text'] for n in hotel['memory']['notes']]==['I prefer quiet hotels']
    assert restored['memory']==first['memory'] and restored['cache']['cache_hit']


async def test_contexts_and_context_cache_survive_service_restart(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    first=(await turn(service(database,Router(lambda r:decision(r))),uid,sid,'Find Thai restaurants'))[1]
    restarted=service(database,Router(lambda r:decision(r,'C1',standalone=False)))
    second=(await turn(restarted,uid,sid,'Return to the restaurants'))[1]
    assert first['resolved_context']['context_id']==second['resolved_context']['context_id']
    assert first['cache']['cache_key']==second['cache']['cache_key'] and second['cache']['cache_hit']


async def test_previous_constraint_variant_can_reuse_its_own_unexpired_entry(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        current=r['current_message'];amount='$100' if '$100' in current['content'] else '$200'
        result=decision(r,'C1' if r['contexts'] else None).model_dump()
        result['attributes']=[{'key':'budget','value':amount,'kind':'constraint','source_message':current['id'],'quote':amount}]
        return ContextDecision(**result)
    kernel=service(database,Router(choose))
    results=[(await turn(kernel,uid,sid,text))[1] for text in ['Find Thai food under $100','Change budget to $200','Use $100 again']]
    assert [r['resolved_context']['context_label'] for r in results]==['SC1']*3
    assert [r['cache']['cache_hit'] for r in results]==[False,False,True]
    assert results[0]['cache']['cache_key']==results[2]['cache']['cache_key']


async def test_assistant_reference_can_expand_context_without_inventing_preferences(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);index=[0]
    def choose(r):
        i=index[0];index[0]+=1
        if not i:return decision(r)
        result=decision(r,'C1',standalone=False).model_dump();source=next(m for m in r['recent_dialogue'] if 'Thai Diner' in m['content'])
        result.update(intent='Find a hotel near Thai Diner',memory_needs=['Dining preferences','Hotel preferences'],attributes=[{
            'key':'near_restaurant','value':'Thai Diner','kind':'entity','source_message':source['id'],'quote':'Thai Diner'}])
        return ContextDecision(**result)
    kernel=service(database,Router(choose));await turn(kernel,uid,sid,'Find Thai restaurants in New York')
    database.message(uid,sid,'assistant','Thai Diner is one option in New York.')
    _,result=await turn(kernel,uid,sid,'Pick a hotel near it')
    assert result['resolved_context']['transition']=='refine' and not result['cache']['cache_hit']
    assert 'Thai Diner' in result['resolved_context']['retrieval_query']


async def test_withdrawal_during_model_call_discards_old_resolution(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);entered=asyncio.Event();release=asyncio.Event();calls=[0]
    async def choose(r):
        calls[0]+=1
        if calls[0]==2:
            entered.set();await release.wait()
        return decision(r,'C1' if r['contexts'] else None,standalone=False)
    kernel=service(database,Router(choose));first_mid,first=await turn(kernel,uid,sid,'Find Thai restaurants')
    mid=database.message(uid,sid,'user','Back to those restaurants')
    task=asyncio.create_task(kernel.resolve_retrieve(uid,sid,mid));await entered.wait()
    database.execute("INSERT INTO context_exclusions VALUES(?,'withdrawn while resolving')",(first_mid,));release.set()
    result=await task
    assert result['resolved_context']['context_id']!=first['resolved_context']['context_id']
    assert calls[0]==3 and not result['cache']['cache_hit']


async def test_merged_prompt_turns_each_resolve_and_latest_context_is_supplied(database,users):
    from personal_agent.service import Service
    from personal_agent.memory_client import MemoryGateway
    uid=users[0]['id'];sid=database.new_session(uid);index=[0]
    def choose(r):
        i=index[0];index[0]+=1
        if i==1:return decision(r,'C1',standalone=False)
        if i==2:return decision(r,label='Paris hotels',intent='Find hotels in Paris',needs=['Hotel preferences'])
        if i==3:return decision(r,'C1',standalone=False)
        return decision(r)
    kernel=service(database,Router(choose));gateway=MemoryGateway(database,url='');gateway.kernel=kernel
    agent=Service.__new__(Service);agent.memory_gateway=gateway;agent.db=database
    agent.analyzer=SimpleNamespace(analyze=AsyncMock(return_value=None))
    from personal_agent.harness_memory import HarnessMemory
    agent.harness_memory=HarnessMemory(database,gateway)
    messages=[]
    for text in ['Find Thai restaurants','Which one is best?','Find hotels in Paris']:
        mid=database.message(uid,sid,'user',text);messages.append({'id':mid,'role':'user','content':text})
    context={'current_user_message':messages[-1],'active_request_messages':messages}
    await agent.attach_active_memory(uid,sid,context)
    assert context['active_context']['context_label']=='SC2'
    assert database.one('SELECT COUNT(*) n FROM memory_session_context_turns')['n']==3
    mid=database.message(uid,sid,'user','Back to the restaurants');messages.append({'id':mid,'role':'user','content':'Back to the restaurants'})
    context['current_user_message']=messages[-1]
    await agent.attach_active_memory(uid,sid,context)
    assert context['active_context']['context_label']=='SC1' and gateway.trace_reference.get()['cache_hit']
    assert index[0]==4


async def test_new_long_term_memory_invalidates_cache_but_retains_session_context(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    kernel=service(database,Router(lambda r:decision(r,'C1' if r['contexts'] else None,standalone=False)))
    _,first=await turn(kernel,uid,sid,'Find Thai restaurants')
    fact(database,uid,'I like Thai cuisine','preference.cuisine')
    _,second=await turn(kernel,uid,sid,'Return to the restaurants')
    assert first['resolved_context']['context_id']==second['resolved_context']['context_id']
    assert not second['cache']['cache_hit'] and second['memory']['notes']


async def test_original_prompt_resolution_remains_idempotent_after_later_context_turns(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    router=Router(lambda r:decision(r,'C1' if r['contexts'] else None,standalone=False));kernel=service(database,router)
    first_mid,first=await turn(kernel,uid,sid,'Find Thai restaurants')
    await turn(kernel,uid,sid,'Which one is best?')
    calls=len(router.calls)
    replay=await kernel.resolve_retrieve(uid,sid,first_mid)
    assert len(router.calls)==calls and replay['resolved_context']==first['resolved_context']
    assert replay['cache']['cache_hit']


def topic_decision(request,ref=None,*,topic='Dining',scope='topic',intent=None,attributes=None):
    value=decision(request,ref,standalone=False).model_dump()
    value.update(topic=topic,scope=scope,label=topic,
        intent=intent or request['current_message']['content'],attributes=attributes or [],
        memory_needs=['Restaurant food cuisine dietary dining preferences'] if topic=='Dining' else ['Travel hotel airline accommodation preferences'])
    entities=[a['value'] for a in attributes or [] if a['kind']=='entity'] if scope=='specific' else []
    value.update(scope_kind='topic' if scope=='topic' else 'entity' if entities else 'history',focus_entities=entities)
    return ContextDecision(**value)


async def test_broad_dining_reuses_cache_while_current_city_cuisine_and_budget_change(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    fact(database,uid,'I like Thai cuisine','preference.cuisine.thai')
    fact(database,uid,'I enjoy Italian food','preference.cuisine.italian')
    fact(database,uid,'I prefer quiet hotels','preference.hotel')
    def choose(r):
        mid=r['current_message']['id'];text=r['current_message']['content']
        return topic_decision(r,attributes=[{'key':'request','value':text,'kind':'constraint','source_message':mid,'quote':text}])
    kernel=service(database,Router(choose));retrieval=AsyncMock(wraps=kernel.retrieval.aretrieve);kernel.retrieval.aretrieve=retrieval
    first=(await turn(kernel,uid,sid,'Find Thai restaurants in New York'))[1]
    second=(await turn(kernel,uid,sid,'Italian dinner in Boston under $100 instead'))[1]
    assert first['resolved_context']['context_id']==second['resolved_context']['context_id']
    assert second['cache']['cache_hit'] and not second['resolved_context']['coverage_changed']
    assert second['resolved_context']['intent']=='Italian dinner in Boston under $100 instead'
    assert second['resolved_context']['attributes'][0]['value']=='Italian dinner in Boston under $100 instead'
    assert second['resolved_context']['revision']==2
    assert first['resolved_context']['retrieval_query']==second['resolved_context']['retrieval_query']
    assert 'Boston' not in second['resolved_context']['retrieval_query'] and 'New York' not in first['resolved_context']['retrieval_query']
    assert {n['text'] for n in first['memory']['notes']}=={'I like Thai cuisine','I enjoy Italian food'}
    assert first['memory']==second['memory'] and retrieval.await_count==1
    # The selector gets a stable broad request rather than the first cuisine.
    assert retrieval.call_args.args[4]==first['resolved_context']['retrieval_query']


async def test_venue_specific_and_travel_scopes_are_separate_from_general_dining(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);index=[0]
    def choose(r):
        i=index[0];index[0]+=1
        if i==1:
            return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Bungalow','kind':'entity',
                'source_message':r['current_message']['id'],'quote':'Bungalow'}])
        if i==2:return topic_decision(r,topic='Travel')
        return topic_decision(r,'C1' if i==3 else None)
    kernel=service(database,Router(choose))
    results=[(await turn(kernel,uid,sid,text))[1] for text in [
        'Find Indian restaurants in New York','I want to dine at Bungalow',
        'Find a nearby hotel','Back to my general dining preferences']]
    assert [r['resolved_context']['context_label'] for r in results]==['SC1','SC2','SC3','SC1']
    assert [r['cache']['cache_hit'] for r in results]==[False,False,False,True]
    assert results[1]['resolved_context']['topic']=='Dining' and results[1]['resolved_context']['scope']=='specific'
    assert 'Bungalow' in results[1]['resolved_context']['retrieval_query']
    assert 'Bungalow' not in results[3]['resolved_context']['retrieval_query']
    assert results[3]['resolved_context']['transition']=='return'


async def test_explicit_historical_question_does_not_reuse_broad_topic_cache(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        value=topic_decision(r,scope='specific' if r['contexts'] else 'topic')
        return value.model_copy(update={'memory_needs':['Dining restaurant history last year']}) if r['contexts'] else value
    kernel=service(database,Router(choose))
    first=(await turn(kernel,uid,sid,'Recommend dining options'))[1]
    second=(await turn(kernel,uid,sid,'What restaurants did I ask about last year?'))[1]
    assert first['cache']['cache_key']!=second['cache']['cache_key'] and not second['cache']['cache_hit']
    assert 'last year' in second['resolved_context']['retrieval_query']


async def test_new_family_cannot_overwrite_an_existing_topic_context(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    kernel=service(database,Router(lambda r:topic_decision(r,'C1' if r['contexts'] else None,topic='Travel' if r['contexts'] else 'Dining')))
    first=(await turn(kernel,uid,sid,'Find dining options'))[1]
    second=(await turn(kernel,uid,sid,'Find a hotel'))[1]
    assert second['resolved_context']['method']=='llm' and not second['cache']['cache_hit']
    assert second['resolved_context']['context_label']=='SC2' and second['resolved_context']['topic']=='Travel'
    assert second['resolved_context']['context_id']!=first['resolved_context']['context_id']


async def test_broad_dining_many_historical_notes_stays_bounded_and_refreshes_after_ttl(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    for i in range(36):
        fact(database,uid,f'My dining preference {i} is fresh restaurant food','preference.dining.'+str(i))
    kernel=service(database,Router(lambda r:topic_decision(r,'C1' if r['contexts'] else None)))
    first=(await turn(kernel,uid,sid,'Give me dining suggestions'))[1]
    assert 0<len(first['memory']['notes'])<=8 and first['memory']['token_count']<=kernel.context.budget
    database.execute('UPDATE memory_context_cache SET expires_at=1')
    second=(await turn(kernel,uid,sid,'Some more general restaurant suggestions'))[1]
    assert second['resolved_context']['context_id']==first['resolved_context']['context_id']
    assert not second['cache']['cache_hit']


async def test_third_prompt_combines_dining_and_venue_cache_with_full_trace(database,users):
    from personal_agent.eval_capture import _workers,read_retrieval_trace
    uid=users[0]['id'];sid=database.new_session(uid)
    fact(database,uid,'I prefer vegetarian dining','preference.diet')
    fact(database,uid,'Bungalow is my favorite restaurant for group dinners','preference.venue')
    (config.RUNTIME/'eval-observer-config.json').write_text('{"enabled":true}')
    def choose(r):
        if not r['contexts']:return topic_decision(r)
        if len(r['contexts'])==1:
            return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Bungalow','kind':'entity',
                'source_message':r['current_message']['id'],'quote':'Bungalow'}])
        old=next(c for c in r['contexts'] if c['ref']=='C2')
        value={k:old[k] for k in ('topic','scope','scope_kind','focus_entities','label','intent','memory_needs','attributes')}
        value['intent']=r['current_message']['content']
        return ContextDecision(context_ref='C2',**value,source_message_ids=[r['current_message']['id']],
            supporting_context_refs=[] if 'hours' in value['intent'] else ['C1'],
            standalone=False,confidence=.99,reason='Combine venue memory with general dining preferences only when relevant.')
    kernel=service(database,Router(choose));retrieval=AsyncMock(wraps=kernel.retrieval.aretrieve);kernel.retrieval.aretrieve=retrieval
    first=(await turn(kernel,uid,sid,'Recommend dining options'))[1]
    second=(await turn(kernel,uid,sid,'Tell me about Bungalow'))[1]
    third_mid,third=await turn(kernel,uid,sid,'Would it suit my dietary preferences?')
    assert third['resolved_context']['context_label']=='SC2'
    assert [r['context_label'] for r in third['resolved_context']['supporting_contexts']]==['SC1']
    assert third['cache']['combined'] and third['cache']['lookup_result']=='hit'
    assert [r['cache_key'] for r in third['cache']['contexts']]==[second['cache']['cache_key'],first['cache']['cache_key']]
    assert retrieval.await_count==2
    ids=[n['id'] for n in third['memory']['notes']]
    assert len(ids)==len(set(ids)) and set(ids)=={n['id'] for v in (first,second) for n in v['memory']['notes']}
    assert third['memory']['token_count']<=kernel.context.budget
    _workers[config.RUNTIME].queue.join()
    trace=read_retrieval_trace(config.RUNTIME,third['cache'],uid,sid)
    assert trace['status']=='captured' and trace['builder_output']==third['memory']
    assert len(trace['component_traces'])==2 and trace['retrieval']['ranking_policy']['method']=='independent_context_rankings'
    assert {r['id'] for r in trace['retrieval']['candidate_pool']}>=set(ids)
    assert read_retrieval_trace(config.RUNTIME,third['cache'],users[1]['id'],sid)['status']!='captured'
    details=prompt_memory(database,uid,sid,third_mid)
    assert details['lookup']['combined'] and details['lookup']['lookup_result']=='hit'
    assert {r['resolved_context']['context_label'] for r in inspect_session(database,uid,sid)['cache_entries'] if r['kind']=='context'}=={'SC1','SC2'}
    fourth=(await turn(kernel,uid,sid,'What are its opening hours?'))[1]
    assert not fourth['resolved_context']['supporting_contexts'] and not fourth['cache'].get('combined')
    assert fourth['cache']['cache_hit'] and retrieval.await_count==2
    database.execute('UPDATE memory_context_cache SET expires_at=1 WHERE cache_key=?',(second['cache']['cache_key'],))
    fifth=(await turn(kernel,uid,sid,'Does the venue suit my preferences?'))[1]
    assert fifth['cache']['lookup_result']=='partial_hit'
    assert [r['cache_hit'] for r in fifth['cache']['contexts']]==[False,True]
    assert retrieval.await_count==3


@pytest.mark.parametrize('support',['C999','C1'])
async def test_unknown_support_is_rejected_and_self_support_is_deduplicated(database,users,support):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        value=topic_decision(r,'C1' if r['contexts'] else None)
        return value.model_copy(update={'supporting_context_refs':[support]}) if r['contexts'] else value
    kernel=service(database,Router(choose));await turn(kernel,uid,sid,'Find dining options')
    second=(await turn(kernel,uid,sid,'Another question'))[1]
    assert second['resolved_context']['method']==('fallback' if support=='C999' else 'llm')
    assert not second['resolved_context']['supporting_contexts']
    assert second['cache']['cache_hit']==(support=='C1')


async def test_general_entity_routing_and_returns_for_25_users_across_unrestricted_topics(database,users):
    for i in range(11,26):database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(f'route-user-{i}',f'user{i:02}',users[0]['password']))
    families=[('Dining','Semma','Bungalow'),('Travel','Riverton Lodge','Harbor House'),
        ('Shopping','Acme Laptop','Bravo Laptop'),('Fitness','Tempo Studio','Peak Studio'),('Learning','Graph Theory','Linear Algebra')]
    all_ids=set();all_keys=set()
    for user,(topic,one,two) in zip(database.rows('SELECT id FROM users ORDER BY username'),families*5):
        uid=user['id'];sid=database.new_session(uid);step=[0]
        def choose(r):
            i=step[0];step[0]+=1
            if i in {0,1,6}:
                value=topic_decision(r,topic=topic)
                # Redundant self-support must not cause the old fallback bug.
                return value.model_copy(update={'supporting_context_refs':['C1'] if i else []})
            entity=two if i==4 else one
            if i in {3,5}:
                old=next(c for c in r['contexts'] if c['ref']=='C2');attributes=old['attributes']
            else:attributes=[{'key':'subject','value':entity,'kind':'entity','source_message':r['current_message']['id'],'quote':entity}]
            # Intentionally nominate the wrong context. The server must split
            # broad -> entity and entity A -> B without changing the old record.
            value=topic_decision(r,'C1' if i==2 else 'C2',topic=topic,scope='specific',attributes=attributes)
            return value.model_copy(update={'use_topic_memory':i==3})
        kernel=service(database,Router(choose))
        texts=[f'What are my {topic} preferences?',f'Show me {topic} recommendations',f'Tell me about {one}',
            'Check availability tonight',f'Tell me about {two}',f'Back to {one}',f'Back to general {topic}']
        values=[(await turn(kernel,uid,sid,text))[1] for text in texts]
        assert [v['resolved_context']['context_label'] for v in values]==['SC1','SC1','SC2','SC2','SC3','SC2','SC1']
        assert all(v['resolved_context']['method']=='llm' for v in values)
        assert values[1]['cache']['cache_hit'] and not values[2]['cache']['cache_hit']
        assert [r['context_label'] for r in values[3]['resolved_context']['supporting_contexts']]==['SC1']
        assert values[3]['cache']['lookup_result']=='hit'
        assert values[5]['cache']['cache_hit'] and values[6]['cache']['cache_hit']
        assert len(database.rows('SELECT * FROM memory_session_contexts WHERE user_id=? AND session_id=?',(uid,sid)))==3
        assert json.loads(database.one('SELECT state_json FROM memory_session_contexts WHERE id=?',(values[2]['resolved_context']['context_id'],))['state_json'])['attributes'][0]['value']==one
        ids={v['resolved_context']['context_id'] for v in values};keys={v['cache']['cache_key'] for v in values if v['cache']['cache_key']}
        assert not ids&all_ids and not keys&all_keys
        all_ids.update(ids);all_keys.update(keys)


async def test_invalid_structured_decision_repairs_once_without_extra_context(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        value=topic_decision(r)
        if r['contexts'] and 'repair' not in r:
            value=value.model_copy(update={'context_ref':'C999'})
        return ContextDecision(**value.model_dump(warnings=False))
    router=Router(choose);kernel=service(database,router)
    await turn(kernel,uid,sid,'What cuisine do I prefer?')
    value=(await turn(kernel,uid,sid,'Show restaurants. I like Indian and Thai'))[1]
    resolved=value['resolved_context']
    assert resolved['context_label']=='SC1' and resolved['method']=='llm_repaired'
    assert resolved['resolution_attempts']==2 and resolved['validation_errors']==['Unknown context reference']
    assert len(router.calls)==3 and len(database.rows('SELECT * FROM memory_session_contexts'))==1
    assert value['cache']['cache_hit']


async def test_failed_repair_uses_isolated_fallback_without_consuming_topic_number(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        if r['current_message']['content']=='Broken routing':return topic_decision(r,'C999')
        if 'Semma' in r['current_message']['content']:
            assert all(c['ref'].startswith('C') for c in r['contexts'])
            return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Semma','kind':'entity',
                'source_message':r['current_message']['id'],'quote':'Semma'}])
        return topic_decision(r)
    kernel=service(database,Router(choose));await turn(kernel,uid,sid,'Dining preferences')
    bad_mid,bad=await turn(kernel,uid,sid,'Broken routing')
    assert bad['resolved_context']['context_label']=='SF'+str(bad_mid)
    assert bad['resolved_context']['resolution_attempts']==2 and bad['resolved_context']['method']=='fallback'
    value=(await turn(kernel,uid,sid,'Details on Semma'))[1]
    assert value['resolved_context']['context_label']=='SC2' and value['resolved_context']['transition']=='new'
    assert value['resolved_context']['context_id']!=bad['resolved_context']['context_id']


async def test_old_fallback_origin_cannot_be_repurposed_as_an_entity(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    kernel=service(database,Router(lambda r:topic_decision(r,'C999')))
    mid,bad=await turn(kernel,uid,sid,'Details on Semma')
    row=database.one('SELECT * FROM memory_session_contexts WHERE id=?',(bad['resolved_context']['context_id'],))
    # Reproduce a v2 fallback record subsequently renamed into a real entity.
    state=json.loads(row['state_json']);state.update(topic='Dining',scope='specific',scope_kind='entity',focus_entities=['Semma'],routing_status='classified',
        attributes=[{'key':'venue','value':'Semma','kind':'entity','source_message':mid,'quote':'Semma'}])
    database.execute('UPDATE memory_session_contexts SET number=2,state_json=? WHERE id=?',(json.dumps(state),row['id']))
    def choose(r):
        assert not r['contexts']
        return topic_decision(r,scope='specific',attributes=[{'key':'venue','value':'Semma','kind':'entity','source_message':r['current_message']['id'],'quote':'Semma'}])
    kernel.active_context.model=Router(choose)
    value=(await turn(kernel,uid,sid,'More on Semma'))[1]
    assert value['resolved_context']['context_label']=='SC3' and value['resolved_context']['context_id']!=row['id']
    assert database.one('SELECT resolution_json FROM memory_session_context_turns WHERE message_id=?',(mid,))['resolution_json']==json.dumps(bad['resolved_context'])


async def test_two_cuisines_with_duplicate_attribute_keys_reuse_general_context(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        if not r['contexts']:return topic_decision(r)
        attrs=[{'key':'cuisine','value':value,'kind':'constraint','source_message':r['current_message']['id'],'quote':value}
            for value in ['Indian','Thai']]
        return topic_decision(r,attributes=attrs).model_copy(update={'supporting_context_refs':['C1','C1']})
    router=Router(choose);kernel=service(database,router);await turn(kernel,uid,sid,'What cuisine do I prefer?')
    value=(await turn(kernel,uid,sid,'Show restaurants. I like Indian and Thai.'))[1]
    r=value['resolved_context']
    assert r['context_label']=='SC1' and r['method']=='llm' and r['resolution_attempts']==1
    assert {a['value'] for a in r['attributes']}=={'Indian','Thai'} and len({a['key'] for a in r['attributes']})==2
    assert not r['supporting_contexts'] and value['cache']['cache_hit'] and len(router.calls)==2


async def test_edited_prompt_can_rebuild_its_isolated_fallback_without_number_collision(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    kernel=service(database,Router(lambda r:topic_decision(r,'C999')))
    mid,first=await turn(kernel,uid,sid,'A request')
    database.execute('UPDATE messages SET content=? WHERE id=?',('An edited request',mid))
    second=await kernel.resolve_retrieve(uid,sid,mid)
    assert second['resolved_context']['context_id']==first['resolved_context']['context_id']
    assert second['resolved_context']['context_label']=='SF'+str(mid)
    assert second['resolved_context']['revision']==2 and not second['cache']['cache_hit']


@pytest.mark.parametrize('include_parent',[True,False])
async def test_personalized_entity_can_link_only_current_attributes_of_selected_parent(database,users,include_parent):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        if not r['contexts']:
            return topic_decision(r,topic='Computing',attributes=[{'key':'weight','value':'lightweight','kind':'constraint',
                'source_message':r['current_message']['id'],'quote':'lightweight'}])
        if len(r['contexts'])==1:
            return topic_decision(r,topic='Computing',scope='specific',attributes=[{'key':'product','value':'Acme Laptop','kind':'entity',
                'source_message':r['current_message']['id'],'quote':'Acme Laptop'}])
        parent=next(c for c in r['contexts'] if c['ref']=='C1');entity=next(c for c in r['contexts'] if c['ref']=='C2')
        attrs=[*entity['attributes'],*parent['attributes']]
        value=topic_decision(r,'C2',topic='Computing',scope='specific',attributes=attrs)
        return value.model_copy(update={'use_topic_memory':include_parent})
    kernel=service(database,Router(choose));await turn(kernel,uid,sid,'Suggest lightweight computers')
    await turn(kernel,uid,sid,'Tell me about Acme Laptop')
    value=(await turn(kernel,uid,sid,'Would it suit me?'))[1]
    assert value['resolved_context']['method']=='llm'
    if include_parent:
        assert value['resolved_context']['context_label']=='SC2'
        assert value['resolved_context']['supporting_contexts'][0]['context_label']=='SC1'
        assert {a['value'] for a in value['resolved_context']['attributes']}=={'Acme Laptop','lightweight'}
    else:
        assert value['resolved_context']['context_label']=='SC2'
        assert not value['resolved_context']['supporting_contexts']
        assert {a['value'] for a in value['resolved_context']['attributes']}=={'Acme Laptop'}
        assert value['resolved_context']['attribute_warnings']==['Do not import another context attribute']


async def test_missing_search_vocabulary_preserves_routing_then_upgrades_coverage(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        value=topic_decision(r,topic='Computing')
        return value.model_copy(update={'memory_needs':[''] if not r['contexts'] else ['computer laptop hardware']})
    kernel=service(database,Router(choose))
    first=(await turn(kernel,uid,sid,'What computer preferences do I have?'))[1]
    second=(await turn(kernel,uid,sid,'Suggest lightweight laptops'))[1]
    third=(await turn(kernel,uid,sid,'More laptop suggestions'))[1]
    assert [r['resolved_context']['context_label'] for r in (first,second,third)]==['SC1']*3
    assert first['resolved_context']['coverage_quality']=='topic_only'
    assert second['resolved_context']['coverage_quality']=='full' and second['resolved_context']['coverage_changed']
    assert not second['cache']['cache_hit'] and third['cache']['cache_hit']
    assert all(r['resolved_context']['method']=='llm' for r in (first,second,third))


async def test_ungrounded_optional_metadata_cannot_destroy_valid_general_routing(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    def choose(r):
        value=topic_decision(r)
        if r['contexts']:
            data=value.model_dump();data['attributes']=[{'key':'city','value':'NYC','kind':'entity',
                'source_message':r['current_message']['id'],'quote':'New York'}];return ContextDecision(**data)
        return value
    router=Router(choose);kernel=service(database,router)
    await turn(kernel,uid,sid,'What cuisine do I prefer?')
    value=(await turn(kernel,uid,sid,'Show Indian restaurants in New York'))[1]
    r=value['resolved_context'];assert r['context_label']=='SC1' and r['method']=='llm'
    assert r['attribute_warnings']==['Context value must be quoted'] and r['attributes']==[]
    assert value['cache']['cache_hit'] and len(router.calls)==2
