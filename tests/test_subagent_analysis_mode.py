"""Inherited mode controls, without provider calls or live user executions."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock

import pytest
from pydantic import ValidationError

from availability.analysis_policy import mode_context,gliner_allowed,policy,prompt_mode
from availability.contracts import Task,criteria,digest
from availability.delegation import focus
from availability.subagent import Agent
from personal_agent.nlu_schema import prepare
from personal_agent.subagent_inspection import inspect_calls
from test_availability import D,H,service_for
from test_session_memory_inspection import seed


def task(mode='auto',role='dining',**updates):
    return Task(request_id='analysis-mode-'+role,user_id='user1',session_id='session1',source_message_id=1,
        analysis_mode=mode,queries=[{'domain':'dining' if role=='dining' else 'hotels','criteria':D if role=='dining' else H}],**updates)


@pytest.mark.parametrize('role',['dining','travel'])
@pytest.mark.parametrize('mode',['auto','laya','llm'])
def test_role_scoping_and_serialization_preserve_mode(role,mode):
    original=task(mode,role);scoped=focus(original,role)
    assert scoped.analysis_mode==mode
    assert Task.model_validate_json(scoped.model_dump_json()).analysis_mode==mode
    assert scoped.model_copy(update={'request_id':'background-recheck','scope_id':'monitor1'}).analysis_mode==mode


def test_mode_validation_and_safe_default():
    with pytest.raises(ValidationError):task('gliner-only')
    original=task().model_dump();original.pop('analysis_mode')
    restored=Task.model_validate(original)
    assert restored.analysis_mode=='auto' and 'analysis_mode' not in restored.model_fields_set
    assert not gliner_allowed()


async def test_concurrent_specialists_bind_and_restore_their_own_policy():
    observed=[];agent=Agent.__new__(Agent);agent.store=SimpleNamespace(execute=Mock())
    async def query(envelope):
        await asyncio.sleep(0)
        observed.append((envelope.analysis_mode,gliner_allowed()))
        return {'request_id':envelope.request_id,'results':[]}
    agent._query=query
    a,b=await asyncio.gather(agent.query(task('auto')),agent.query(task('llm')))
    assert set(observed)=={('auto',True),('llm',False)}
    assert a['analysis_policy']==policy('auto') and b['analysis_policy']==policy('llm')
    assert not gliner_allowed() and mode_context.get()=='llm'


async def test_policy_resets_on_exception():
    agent=Agent.__new__(Agent);agent._query=AsyncMock(side_effect=RuntimeError('failure'));agent.store=SimpleNamespace(execute=Mock())
    with pytest.raises(RuntimeError):await agent.query(task('auto'))
    assert not gliner_allowed()


def test_mode_lookup_is_owned_and_bound_to_original_prompt(database,users):
    uid,other=users[0]['id'],users[1]['id'];sid=database.new_session(uid)
    old=database.message(uid,sid,'user','Dining research');prepare(database,uid,sid,old,'llm')
    newer=database.message(uid,sid,'user','New request');prepare(database,uid,sid,newer,'auto')
    assert prompt_mode(database,uid,sid,old)=='llm'
    assert prompt_mode(database,uid,sid,newer)=='auto'
    assert prompt_mode(database,other,sid,old)=='auto'


@pytest.mark.parametrize('mode',['auto','laya','llm'])
async def test_gateway_inherits_mode_and_inspection_confirms_echo(database,users,mode):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    prepare(database,uid,sid,mid,mode)
    service=service_for(database,[]);gateway=service.availability
    gateway.harness_memory.prepare_delegation=AsyncMock(return_value={'payload':{}})
    sent=[]
    async def api(role,path,user,body):
        envelope=Task.model_validate(body);sent.append(envelope)
        c,_=criteria('dining',envelope.queries[0].criteria)
        return {'request_id':envelope.request_id,'analysis_policy':policy(envelope.analysis_mode),
            'results':[{'domain':'dining','criteria':c,'status':'completed','available':True,
                'query_id':'av-'+digest([uid,sid,envelope.request_id,'dining',c])[:40],'options':[]}],
            'memory_trace':{'analysis_policy':policy(envelope.analysis_mode)}}
    gateway.api=api
    original=task('auto').model_copy(update={'user_id':uid,'session_id':sid,'source_message_id':mid})
    try:
        await gateway.check(original)
        assert sent[0].analysis_mode==mode
        captured=inspect_calls(database,uid,sid,mid)['items'][0]
        assert captured['analysis_policy']['verified']
        assert captured['analysis_policy']['applied_mode']==mode
        assert captured['payload']['analysis_mode']==mode
    finally:await service.engine.client.close();await service.analyzer.close()


async def test_llm_only_rejects_unconfirmed_or_auto_response(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid);prepare(database,uid,sid,mid,'llm')
    service=service_for(database,[]);gateway=service.availability
    gateway.harness_memory.prepare_delegation=AsyncMock(return_value={'payload':{}})
    async def api(role,path,user,body):
        return {'request_id':body['request_id'],'results':[{}],'analysis_policy':policy('auto')}
    gateway.api=api
    original=task().model_copy(update={'user_id':uid,'session_id':sid,'source_message_id':mid})
    try:
        result=await gateway.check(original)
        assert result['results'][0]['status']=='error'
        assert inspect_calls(database,uid,sid,mid)['items'][0]['status']=='error'
    finally:await service.engine.client.close();await service.analyzer.close()


async def test_hotel_to_dining_child_retains_llm_only_mode(database,users,monkeypatch):
    uid=users[0]['id'];sid,mid,run=seed(database,uid);prepare(database,uid,sid,mid,'llm')
    service=service_for(database,[]);gateway=service.availability;sent=[]
    gateway.harness_memory.prepare_delegation=AsyncMock(return_value={'payload':{}})
    monkeypatch.setattr('availability.hotel_dining.handoff',lambda task,result:{
        'anchor':{'name':'Verified Hotel','destination':'Phoenix'},
        'request':{'placement':'nearby','source':{'quote':'restaurants near the first hotel'}}})
    async def api(role,path,user,body):
        envelope=Task.model_validate(body);sent.append(envelope);q=envelope.queries[0];c,_=criteria(q.domain,q.criteria)
        return {'request_id':envelope.request_id,'analysis_policy':policy(envelope.analysis_mode),
            'results':[{'domain':q.domain,'criteria':c,'status':'researched' if q.research_only else 'completed',
                'query_id':'av-'+digest([uid,sid,envelope.request_id,q.domain,c])[:40]}]}
    gateway.api=api
    original=task('auto','travel').model_copy(update={'user_id':uid,'session_id':sid,'source_message_id':mid})
    try:
        await gateway.check(original)
        assert [q.queries[0].domain for q in sent]==['hotels','dining']
        assert all(q.analysis_mode=='llm' for q in sent)
    finally:await service.engine.client.close();await service.analyzer.close()
