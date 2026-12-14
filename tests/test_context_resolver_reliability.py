"""Routing retries preserve validated topic/entity identity without guessing on failure."""
import asyncio
import json
import httpx
import pytest
from openai import AuthenticationError,InternalServerError,APITimeoutError
from personal_agent import config
from personal_agent.knowledge.active_context import ActiveContextResolver
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.app import create_app
from personal_agent.memory_client import MemoryGateway
from test_active_context import Router,service,topic_decision,turn


async def test_entity_timeout_recovery_and_followup_identity_for_all_users_and_topics(database,users):
    for i in range(11,26):
        database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(f'reliable-user-{i}',f'user{i:02}',users[0]['password']))
    families=[('Dining','Semma'),('Travel','Harbor House'),('Shopping','Acme Laptop'),('Fitness','Tempo Studio'),('Learning','Graph Theory')]
    seen=set()
    for user,(topic,entity) in zip(database.rows('SELECT id FROM users ORDER BY username'),families*5):
        uid=user['id'];sid=database.new_session(uid);entity_attempts=0
        def choose(r):
            nonlocal entity_attempts
            if not r['contexts']:return topic_decision(r,topic=topic)
            old=next((c for c in r['contexts'] if c['scope']=='specific'),None)
            if old:attrs=old['attributes']
            else:
                entity_attempts+=1
                if entity_attempts==1:raise TimeoutError('Do not record private provider payload')
                attrs=[{'key':'subject','value':entity,'kind':'entity','source_message':r['current_message']['id'],'quote':entity}]
            return topic_decision(r,'C1',topic=topic,scope='specific',attributes=attrs).model_copy(update={'use_topic_memory':bool(old)})
        kernel=service(database,Router(choose))
        first=(await turn(kernel,uid,sid,f'Show my {topic} preferences'))[1]
        details=(await turn(kernel,uid,sid,f'Tell me more about {entity}'))[1]
        follow=(await turn(kernel,uid,sid,'Show availability tonight'))[1]
        r=details['resolved_context'];f=follow['resolved_context']
        assert [first['resolved_context']['context_label'],r['context_label'],f['context_label']]==['SC1','SC2','SC2']
        assert r['method']=='llm_retried' and r['failure'] is None and r['resolution_attempts']==2
        assert [a['status'] for a in r['timing']['attempts']]==['timeout','success']
        assert r['context_id']==f['context_id'] and r['context_id'] not in seen
        assert f['supporting_contexts'][0]['context_label']=='SC1'
        assert all(c['cache_hit'] for c in follow['cache']['contexts'])
        assert len(database.rows('SELECT id FROM memory_session_contexts WHERE session_id=?',(sid,)))==2
        assert 'private provider payload' not in json.dumps(r)
        seen.add(r['context_id'])


async def test_queue_wait_does_not_consume_provider_attempt_timeout(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    async def choose(r):
        await asyncio.sleep(.07)
        return topic_decision(r)
    router=Router(choose);resolver=ActiveContextResolver(database,router,timeout=.1,queue_timeout=.5)
    for _ in range(4):await resolver._slots.acquire()
    mid=database.message(uid,sid,'user','Show dining preferences')
    task=asyncio.create_task(resolver.resolve(uid,sid,mid))
    await asyncio.sleep(.08)
    resolver._slots.release()
    result=await task
    assert result['method']=='llm' and result['resolution_attempts']==1
    assert result['timing']['queue_ms']>=60 and result['timing']['attempts'][0]['duration_ms']>=60
    assert result['timing']['total_ms']>100
    assert resolver._slots._value==1
    for _ in range(3):resolver._slots.release()


async def test_queue_timeout_has_no_provider_attempt_and_does_not_leak_slot(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);router=Router(topic_decision)
    resolver=ActiveContextResolver(database,router,queue_timeout=.01)
    for _ in range(4):await resolver._slots.acquire()
    mid=database.message(uid,sid,'user','Show dining preferences')
    result=await resolver.resolve(uid,sid,mid)
    assert result['method']=='fallback' and result['failure']=='queue_timeout'
    assert result['resolution_attempts']==0 and not router.calls and resolver._slots._value==0
    for _ in range(4):resolver._slots.release()
    mid=database.message(uid,sid,'user','Show dining preferences')
    assert (await resolver.resolve(uid,sid,mid))['context_label']=='SC1'
    assert resolver._slots._value==4


@pytest.mark.parametrize('failure',['transient','sdk_timeout','authentication'])
async def test_provider_errors_retry_only_when_transient(database,users,failure):
    uid=users[0]['id'];sid=database.new_session(uid);calls=0
    def choose(r):
        nonlocal calls
        calls+=1
        if calls==1:
            request=httpx.Request('POST','https://api.openai.com/v1/responses')
            if failure=='sdk_timeout':raise APITimeoutError(request=request)
            response=httpx.Response(401 if failure=='authentication' else 503,request=request)
            cls=AuthenticationError if failure=='authentication' else InternalServerError
            raise cls('Sensitive provider details',response=response,body=None)
        return topic_decision(r)
    resolver=ActiveContextResolver(database,Router(choose));mid=database.message(uid,sid,'user','Dining preferences')
    result=await resolver.resolve(uid,sid,mid)
    assert 'Sensitive provider details' not in json.dumps(result)
    if failure=='authentication':
        assert calls==1 and result['method']=='fallback' and result['failure']=='provider_error'
    else:
        assert calls==2 and result['method']=='llm_retried' and result['failure'] is None


async def test_two_timeouts_use_isolated_fallback_and_release_capacity(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    async def choose(r):await asyncio.sleep(1)
    router=Router(choose);resolver=ActiveContextResolver(database,router,timeout=.01)
    mid=database.message(uid,sid,'user','Tell me about a new subject')
    result=await resolver.resolve(uid,sid,mid)
    assert result['context_label']=='SF'+str(mid) and result['failure']=='timeout'
    assert result['resolution_attempts']==2 and len(router.calls)==2
    assert [a['status'] for a in result['timing']['attempts']]==['timeout','timeout']
    assert resolver._slots._value==4


async def test_external_cancellation_does_not_write_fallback_or_hold_slot(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);entered=asyncio.Event()
    async def choose(r):entered.set();await asyncio.sleep(10)
    resolver=ActiveContextResolver(database,Router(choose))
    mid=database.message(uid,sid,'user','Show dining preferences');task=asyncio.create_task(resolver.resolve(uid,sid,mid))
    await entered.wait();task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert resolver._slots._value==4
    assert not database.rows('SELECT * FROM memory_session_context_turns WHERE message_id=?',(mid,))


def test_routing_model_has_independent_configuration(database):
    context_model=object();selector_model=object()
    kernel=KnowledgeService(database,selector_model=selector_model,context_model=context_model)
    assert kernel.active_context.model is context_model
    assert kernel.selector.model is selector_model
    assert kernel.active_context.timeout==10 and kernel.active_context.queue_timeout==5
    assert config.MEMORY_CONTEXT_ROUTING_ATTEMPTS==2


async def test_http_details_timeout_recovers_and_availability_reuses_entity(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);calls=0
    def choose(r):
        nonlocal calls
        calls+=1
        if not r['contexts']:return topic_decision(r)
        if calls==2:raise TimeoutError()
        old=next((c for c in r['contexts'] if c['scope']=='specific'),None)
        attrs=old['attributes'] if old else [{'key':'venue','value':'Semma','kind':'entity','source_message':r['current_message']['id'],'quote':'Semma'}]
        return topic_decision(r,'C1',scope='specific',attributes=attrs).model_copy(update={'use_topic_memory':bool(old)})
    kernel=service(database,Router(choose));app=create_app(kernel,runtime=config.RUNTIME)
    async with app.router.lifespan_context(app):
        gateway=MemoryGateway(url='https://memory.test',runtime=config.RUNTIME,transport=httpx.ASGITransport(app=app))
        results=[]
        for text in ['Show dining preferences','Tell me more about Semma','Show availability for 7pm tonight']:
            mid=database.message(uid,sid,'user',text)
            results.append(await gateway.acall('resolve_retrieve',uid,sid,mid))
        assert [r['resolved_context']['context_label'] for r in results]==['SC1','SC2','SC2']
        assert results[1]['resolved_context']['method']=='llm_retried'
        assert results[1]['resolved_context']['context_id']==results[2]['resolved_context']['context_id']
        assert results[2]['cache']['lookup_result']=='hit'
        persisted=json.loads(database.one('SELECT resolution_json FROM memory_session_context_turns WHERE message_id=?',(mid,))['resolution_json'])
        assert persisted['timing']['attempts'][0]['status']=='success'
