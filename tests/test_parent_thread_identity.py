import json,time
from unittest.mock import AsyncMock

import pytest

from availability.contracts import Task
from personal_agent.thread_ids import main_thread_id
from personal_agent.subagent_inspection import inspect_calls
from test_availability import service_for,H
from test_agent import AIMessage
from test_session_memory_inspection import seed


def test_payload_parent_identifiers_must_match_each_other_and_the_task_owner():
    raw={'request_id':'parent-test-request','user_id':'user','session_id':'chat','source_message_id':1,
        'queries':[{'domain':'hotels','criteria':H}]}
    assert Task.model_validate(raw).parent_run_id=='' # Older persisted envelopes remain readable.
    for bad in [dict(parent_run_id='run'),dict(parent_run_id='run',parent_thread_id='other:chat:run')]:
        with pytest.raises(ValueError):Task.model_validate({**raw,**bad})
    good=Task.model_validate({**raw,'parent_run_id':'run','parent_thread_id':main_thread_id('user','chat','run')})
    assert Task.model_validate_json(good.model_dump_json())==good


async def test_envelope_uses_the_actual_main_run_and_monitor_keeps_that_parent(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    database.execute("UPDATE runs SET status='running' WHERE id=?",(run,))
    service=service_for(database,[AIMessage(content='Hi')]);gateway=service.availability
    try:
        envelope=gateway.envelope(uid,run,[{'domain':'hotels','criteria':H}],'travel')
        assert envelope.parent_run_id==run and envelope.parent_thread_id==main_thread_id(uid,sid,run)
        monitor=envelope.model_copy(update={'scope_id':'a-monitor'})
        later='later-main-run'
        database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'completed',?)",(later,uid,sid,time.time()+10))
        database.event(later,'request_message',{'message_id':mid})
        seen=[]
        async def api(role,path,user,body):
            seen.append(body)
            return {'request_id':body['request_id'],'results':[{'domain':'hotels','criteria':body['queries'][0]['criteria'],
                'status':'needs_input','missing_fields':['rooms']}],
                'memory_trace':{'parent_run_id':body['parent_run_id'],'parent_thread_id':body['parent_thread_id'],
                    'checkpoint_thread_id':'travel-specialist-thread'}}
        gateway.api=api
        await gateway.check(monitor)
        assert seen[0]['parent_run_id']==run and seen[0]['parent_thread_id']==main_thread_id(uid,sid,run)
        data=inspect_calls(database,uid,sid,mid)
        assert data['items'][0]['lineage']['verified']
        assert data['items'][0]['run_id']==run
    finally:
        await service.close();await service.engine.client.close()


async def test_specialist_cannot_report_another_parent_execution(database,users):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    service=service_for(database,[AIMessage(content='Hi')])
    task=Task(request_id='parent-mismatch-test',user_id=uid,session_id=sid,source_message_id=mid,
        parent_run_id=run,parent_thread_id=main_thread_id(uid,sid,run),queries=[{'domain':'hotels','criteria':H}])
    service.availability.api=AsyncMock(return_value={'request_id':task.request_id+'-travel',
        'results':[{'domain':'hotels','criteria':H,'status':'needs_input'}],
        'memory_trace':{'parent_run_id':'wrong-parent','parent_thread_id':'wrong-thread'}})
    try:
        result=await service.availability.check(task)
        assert result['results'][0]['status']=='error'
        call=inspect_calls(database,uid,sid,mid)['items'][0]
        assert call['status']=='error' and call['error']=='ValueError'
        assert call['lineage']['parent_run_id']==run and not call['lineage']['verified']
    finally:
        await service.close();await service.engine.client.close()


async def test_existing_specialist_task_can_gain_parent_lineage_once_without_changing_checkpoint_isolation(tmp_path,monkeypatch):
    from availability.subagent import Agent
    from availability.company import Stock
    from availability.security import Security
    from langgraph.checkpoint.memory import InMemorySaver
    from test_agent import ScriptedModel
    from test_subagent_memory_handoff import task_for,call
    stock=Stock(tmp_path/'dining.sqlite','dining',Security(tmp_path))
    async def company(security,domain,tool,args):return stock.search(args['query_id'],args['criteria'])
    monkeypatch.setattr('availability.subagent.call_company',company)
    agent=Agent('dining',tmp_path,ScriptedModel(responses=[call('search_dining',{'query_index':0},'check'),AIMessage(content='Done')]),InMemorySaver())
    old=task_for();first=await agent.query(old)
    upgraded=old.model_copy(update={'parent_run_id':'main-one','parent_thread_id':main_thread_id('user1','session1','main-one')})
    second=await agent.query(upgraded)
    assert second['memory_trace']['parent_run_id']=='main-one'
    assert first['memory_trace']['checkpoint_thread_id']!=second['memory_trace']['checkpoint_thread_id']
    saved=json.loads(agent.store.one('SELECT envelope FROM tasks')['envelope'])
    assert saved['parent_run_id']=='main-one'
    wrong=upgraded.model_copy(update={'parent_run_id':'main-two','parent_thread_id':main_thread_id('user1','session1','main-two')})
    with pytest.raises(ValueError):await agent.query(wrong)
