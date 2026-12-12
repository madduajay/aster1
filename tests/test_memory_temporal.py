import asyncio
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from temporalio.testing import WorkflowEnvironment
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner
from temporalio import workflow

from personal_agent.dreaming_agents import MemoryService
from personal_agent.memory import Memory
from personal_agent.memory_temporal import MemoryTemporal
from personal_agent.memory_workflows import MemoryDream,MemorySweep
from conftest import SummaryModel
from test_layered_memory import DreamModel,call,note,edge


async def test_dreaming_workflows_are_sandbox_deterministic():
    for cls in (MemoryDream,MemorySweep):SandboxedWorkflowRunner().prepare_workflow(workflow._Definition.must_from_class(cls))


@pytest.mark.skipif(os.environ.get('RUN_MEMORY_TEMPORAL_TESTS')!='1',reason='Enable isolated real Temporal test')
async def test_actual_temporal_sweep_agents_checkpoint_and_schedule_restart(database,users,tmp_path):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer Marriott hotels')
    database.execute('UPDATE messages SET created=? WHERE id=?',(time.time()-10,mid))
    database.execute('INSERT INTO memory_user_settings VALUES(?,1,?,1800,-1)',(user,'America/Phoenix'))
    database.execute('UPDATE memory_learning_cycles SET next_light_at=0 WHERE user_id=?',(user,))
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),call('propose_note',{'note':note(mid)},'note'),
        call('read_memory_batch',{},'incremental'),call('propose_relationship',{'edge':edge(['fact:1'])},'edge'),call('propose_profile',{'summary':'User prefers Marriott hotels','note_ids':['fact:1']},'profile'),call('finish_dream',{},'finish'),AIMessage(content='Done')])
    layered=MemoryService(database,model)
    service=SimpleNamespace(layered_memory=layered,memory=Memory(database,SummaryModel()))
    binary=Path(__file__).resolve().parents[1]/'.runtime/bin/temporal-sdk-python-1.36.1'
    environment=await WorkflowEnvironment.start_local(dev_server_existing_path=str(binary),dev_server_database_filename=str(tmp_path/'temporal.sqlite'))
    scheduler=MemoryTemporal(service)
    try:
        await scheduler.start(environment.client)
        assert scheduler.running
        result=await environment.client.execute_workflow(MemorySweep.run,id='test-memory-sweep',task_queue='aster-memory-v1')
        assert result and result[0]['status']=='completed'
        assert layered.store.notes(user)[0]['text']=='User prefers Marriott hotels'
        assert database.one("SELECT state FROM memory_dream_runs WHERE user_id=?",(user,))['state']=='completed'
        await scheduler.close()
        await scheduler.start(environment.client) # Existing schedule must not break restart.
        description=await environment.client.get_schedule_handle('aster-memory-dreaming-v1').describe()
        assert description.schedule.action.task_queue=='aster-memory-v1'
    finally:
        await scheduler.close();await environment.shutdown()
