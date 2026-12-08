"""New-chat initialization is independent of chat creation and foreground runs."""
import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from personal_agent import config
from personal_agent.app import create_app
from personal_agent.agent import Engine
from personal_agent.memory import Memory
from personal_agent.service import Service
from conftest import authenticate,SummaryModel
from test_agent import ScriptedModel,ScriptedBrowser


def test_new_chat_api_schedules_init_once_not_on_reopen(database,users,credentials):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    original=service.init_session;calls=[]
    async def initialize(user,session):
        assert not service.user_lock(user).locked()
        calls.append((user,session));await original(user,session)
    service.init_session=AsyncMock(side_effect=initialize)
    with TestClient(create_app(database,service),base_url=config.ORIGIN,headers={'origin':config.ORIGIN}) as client:
        authenticate(client,credentials)
        first=client.post('/api/sessions');assert first.status_code==200
        sid=first.json()['id']
        for _ in range(100):
            if len(calls)==1:break
            time.sleep(.01)
        assert calls==[(users[0]['id'],sid)]
        assert client.get('/api/sessions/'+sid).status_code==200
        assert service.init_session.await_count==1
        assert database.rows('SELECT * FROM messages')==[]
        assert database.rows('SELECT * FROM runs')==[]


async def test_actual_harness_completes_while_init_is_still_waiting(database,users,tmp_path):
    user=users[0]['id'];entered=asyncio.Event();release=asyncio.Event()
    model=ScriptedModel(responses=[AIMessage(content='Hello from the foreground harness.')])
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'init-checkpoints.sqlite')) as saver:
        engine=Engine(database,ScriptedBrowser(),saver,'sk-test',model=model)
        service=Service(database,engine);service.memory=Memory(database,SummaryModel())
        async def slow_init(uid,sid):
            assert not service.user_lock(uid).locked()
            entered.set();await release.wait()
        service.init_session=slow_init
        try:
            sid=await asyncio.wait_for(service.new_session(user),1)
            task=service.session_init_tasks[sid]
            await asyncio.wait_for(entered.wait(),1)
            submitted=await asyncio.wait_for(service.submit(user,sid,'Hello'),2)
            await asyncio.wait_for(service.tasks[submitted['run_id']],10)
            assert database.one('SELECT status FROM runs WHERE id=?',(submitted['run_id'],))['status']=='completed'
            assert not task.done() and not release.is_set()
            release.set();await task
            assert sid not in service.session_init_tasks
        finally:
            await service.close();await engine.client.close()


async def test_init_failure_does_not_fail_chat_or_log_payload(database,users,caplog):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    service.init_session=AsyncMock(side_effect=RuntimeError('private initializer details'))
    sid=await service.new_session(users[0]['id']);task=service.session_init_tasks[sid]
    await task
    assert database.owned_session(users[0]['id'],sid)
    assert sid not in service.session_init_tasks
    assert 'RuntimeError' in caplog.text and 'private initializer details' not in caplog.text
    await service.close()


async def test_shutdown_cancels_unfinished_initialization(database,users):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    entered=asyncio.Event()
    async def waiting(*args):entered.set();await asyncio.Event().wait()
    service.init_session=waiting
    sid=await service.new_session(users[0]['id']);task=service.session_init_tasks[sid]
    await asyncio.wait_for(entered.wait(),1)
    await asyncio.wait_for(service.close(),2)
    assert task.cancelled() and service.session_init_tasks=={}
