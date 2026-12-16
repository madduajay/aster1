import json
import asyncio
from unittest.mock import AsyncMock

import pytest

from availability.contracts import Task,digest,criteria
from availability.store import Store
from personal_agent import config
from personal_agent.subagent_inspection import inspect_calls
from conftest import authenticate
from test_agent import AIMessage
from test_availability import service_for,H
from test_memory_inspector import client_for,unlock
from test_session_memory_inspection import seed


def task(user,session,message):
    return Task(request_id='inspected-hotel-task',user_id=user,session_id=session,source_message_id=message,
        prompt='Hotel request',queries=[{'domain':'hotels','criteria':H}],memory={
        'head_version':3,'next_check_at':9999999999,'contexts':[{'context_label':'C3','context_id':'travel-context',
            'version':2,'watermarks':{session:{'through_turn':4}}}],
        'payload':{'profile':'Prefers quiet hotels','notes':[{'id':'preference-1','text':'Quiet hotels'}],'graph':[]}})


async def test_every_attempt_retains_original_payload_and_execution_memory_without_current_cache_reads(database,users):
    user=users[0]['id'];sid,mid,run=seed(database,user)
    service=service_for(database,[AIMessage(content='Hi')]);gateway=service.availability
    original=task(user,sid,mid)
    async def api(role,path,user,body):
        pending=inspect_calls(database,user,sid,mid)
        assert pending['items'][0]['status']=='running'
        sent=Task.model_validate(body);q=sent.queries[0];c,_=criteria(q.domain,q.criteria)
        return {'request_id':sent.request_id,'results':[{'domain':q.domain,'criteria':c,'status':'completed',
            'query_id':'av-'+digest([user,sid,sent.request_id,q.domain,c])[:40],'available':True,'options':[]}],
            'memory_trace':{'version':1,'initial_bundle_supplied':True,'model_calls_attempted':2,
                'parent_run_id':sent.parent_run_id,'parent_thread_id':sent.parent_thread_id,
                'additional_lookups':[{'arguments':{'context_id':'travel-context'},'status':'returned','result':{'status':'hit'}}],
                'research_uses':[{'note_ids':['preference-1']}],'checkpoint_thread_id':'one-execution'}}
    gateway.api=api
    from copy import deepcopy
    gateway.harness_memory.prepare_delegation=AsyncMock(side_effect=lambda *a:deepcopy(original.memory))
    try:
        await gateway.check(original)
        original.memory['payload']['profile']='Changed after execution'
        gateway.api=AsyncMock(side_effect=ConnectionError('Offline'))
        await gateway.check(original)
        state=inspect_calls(database,user,sid,mid)
        assert state['total']==2 and len({c['id'] for c in state['items']})==2
        returned=next(c for c in state['items'] if c['status']=='returned')
        assert returned['payload']['memory']['payload']['profile']=='Prefers quiet hotels'
        assert returned['run_id']==run and returned['memory_capture']=='execution_reported'
        assert returned['payload']['parent_run_id']==run
        assert returned['lineage']=={'session_id':sid,'parent_run_id':run,'parent_thread_id':f'{user}:{sid}:{run}',
            'subagent_thread_id':'one-execution','source':'sent_in_payload','verified':True}
        assert returned['memory_trace']['research_uses'][0]['note_ids']==['preference-1']
        assert next(c for c in state['items'] if c['status']=='error')['error']=='ConnectionError'
        assert inspect_calls(database,user,sid,mid,limit=1)['has_more']
        assert inspect_calls(database,user,sid,mid,limit=1,offset=1)['items'][0]['id']!=state['items'][0]['id']
        with pytest.raises(LookupError):inspect_calls(database,users[1]['id'],sid,mid)
        database.execute("INSERT INTO context_exclusions(message_id,reason) VALUES(?,'withdrawn')",(mid,))
        with pytest.raises(LookupError):inspect_calls(database,user,sid,mid)
    finally:
        await service.close();await service.engine.client.close()


async def test_cancelled_dispatch_is_retained_as_its_own_execution(database,users):
    user=users[0]['id'];sid,mid,_=seed(database,user)
    service=service_for(database,[AIMessage(content='Hi')])
    service.availability.api=AsyncMock(side_effect=asyncio.CancelledError())
    try:
        with pytest.raises(asyncio.CancelledError):await service.availability.check(task(user,sid,mid))
        result=inspect_calls(database,user,sid,mid)
        assert result['total']==1 and result['items'][0]['status']=='cancelled'
        assert result['items'][0]['payload']['queries'][0]['domain']=='hotels'
    finally:
        await service.close();await service.engine.client.close()


def test_historical_tasks_are_read_without_reconstructing_or_claiming_memory_usage(database,users):
    user=users[0]['id'];sid,mid,_=seed(database,user)
    store=Store(config.RUNTIME/'availability.sqlite');saved=task(user,sid,mid)
    wire=saved.model_dump();wire['options']={'api_key':'private-value'}
    store.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)',
        (saved.request_id,user,sid,'travel',json.dumps(wire),json.dumps({'results':[]}),1))
    data=inspect_calls(database,user,sid,mid)
    assert data['total']==1 and data['items'][0]['evidence']=='historical_task'
    assert data['items'][0]['memory_capture']=='payload_only' and data['items'][0]['memory_trace'] is None
    assert data['items'][0]['payload']['options']['api_key']=='[REDACTED]'
    assert 'private-value' not in json.dumps(data)
    assert store.one('SELECT envelope FROM tasks')['envelope']==json.dumps(wire)


def test_inspection_endpoint_owner_and_conversation_boundaries_and_missing_main_capture(database,users,credentials):
    user,other=[u['id'] for u in users[:2]];sid,mid,_=seed(database,user)
    foreign,fmid,_=seed(database,other)
    store=Store(config.RUNTIME/'availability.sqlite');saved=task(user,sid,mid)
    store.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)',(saved.request_id,user,sid,'travel',saved.model_dump_json(),'{}',1))
    base='/api/memory/inspection/users/'
    url=base+user+'/sessions/'+sid+'/prompts/'+str(mid)
    with client_for(database) as client:
        assert client.get(url+'/subagents').status_code==401
        authenticate(client,credentials)
        response=client.get(url+'/subagents')
        assert response.status_code==200 and response.headers['cache-control']=='no-store'
        assert response.json()['total']==1
        assert client.get(url).json()['subagent_calls']['total']==1
        assert client.get(base+other+'/sessions/'+foreign+'/prompts/'+str(fmid)+'/subagents').status_code==403
        assert client.get(base+user+'/sessions/'+foreign+'/prompts/'+str(fmid)+'/subagents').status_code==404
        unlock(client)
        assert client.get(base+other+'/sessions/'+foreign+'/prompts/'+str(fmid)+'/subagents').json()['total']==0
