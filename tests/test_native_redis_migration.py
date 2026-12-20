"""Real maintained saver: interrupted legacy graphs, parent chains and restart."""
import os
from typing import TypedDict
from uuid import uuid4

import fakeredis
import pytest
from langgraph.graph import StateGraph,START,END
from langgraph.types import interrupt,Command
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from personal_agent.legacy_checkpoints import LegacyRedisCheckpointReader
from personal_agent.redis_checkpoints import NativeRedisCheckpointSaver
from legacy_checkpoint_fixture import RedisCheckpointSaver

pytestmark=pytest.mark.skipif(not os.environ.get('ASTER_NATIVE_REDIS_TEST_URL'),reason='Requires a dedicated Redis JSON/Search test database')


@pytest.mark.parametrize('origin',['sqlite','legacy_redis'])
async def test_full_chain_interrupt_resume_restart_and_delete(tmp_path,origin):
    class State(TypedDict):value:int
    def pause(state):return {'value':state['value']+int(interrupt('Continue?'))}
    builder=StateGraph(State);builder.add_node('pause',pause);builder.add_edge(START,'pause');builder.add_edge('pause',END)
    thread='native-migration-test:'+uuid4().hex;cfg={'configurable':{'thread_id':thread}}
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'legacy.sqlite')) as sqlite:
        client=fakeredis.FakeRedis();writer=sqlite if origin=='sqlite' else RedisCheckpointSaver(client)
        original=builder.compile(checkpointer=writer)
        assert (await original.ainvoke({'value':4},cfg))['__interrupt__']
        sources=[sqlite] if origin=='sqlite' else [LegacyRedisCheckpointReader(client)]
        async with NativeRedisCheckpointSaver(os.environ['ASTER_NATIVE_REDIS_TEST_URL'],legacy=sources) as native:
            resumed=builder.compile(checkpointer=native)
            assert (await resumed.ainvoke(Command(resume=3),cfg))['value']==7
            rows=[r async for r in native.alist(cfg)]
            assert len(rows)>=3 and any(r.parent_config for r in rows)
            assert not await native.aget_tuple({'configurable':{'thread_id':thread+'-other'}})
        async with NativeRedisCheckpointSaver(os.environ['ASTER_NATIVE_REDIS_TEST_URL'],legacy=sources) as restarted:
            assert (await restarted.aget_tuple(cfg)).checkpoint['channel_values']['value']==7
            await restarted.adelete_thread(thread)
            assert await restarted.aget_tuple(cfg) is None # retained legacy data must not resurrect
            await restarted._redis.delete(restarted.migration_key(thread),restarted.migration_key(thread+'-other'))


@pytest.mark.parametrize('origin',['sqlite','legacy_redis'])
async def test_deepagent_delta_messages_survive_native_import_and_restart(tmp_path,origin):
    from deepagents import create_deep_agent
    from availability.harness import no_general_agent
    from test_agent import ScriptedModel
    from langchain_core.messages import AIMessage,HumanMessage
    thread='native-delta-test:'+uuid4().hex;cfg={'configurable':{'thread_id':thread}}
    model=ScriptedModel(responses=[AIMessage(content='First answer')]);no_general_agent(model)
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'delta.sqlite')) as sqlite:
        client=fakeredis.FakeRedis();writer=sqlite if origin=='sqlite' else RedisCheckpointSaver(client)
        old=create_deep_agent(model=model,tools=[],subagents=[],checkpointer=writer)
        await old.ainvoke({'messages':[HumanMessage(content='First request')]},cfg)
        sources=[sqlite] if origin=='sqlite' else [LegacyRedisCheckpointReader(client)]
        async with NativeRedisCheckpointSaver(os.environ['ASTER_NATIVE_REDIS_TEST_URL'],legacy=sources) as saver:
            new=create_deep_agent(model=model,tools=[],subagents=[],checkpointer=saver)
            assert [m.content for m in (await new.aget_state(cfg)).values['messages']]==['First request','First answer']
            model.responses=[AIMessage(content='Second answer')]
            await new.ainvoke({'messages':[HumanMessage(content='Second request')]},cfg)
        async with NativeRedisCheckpointSaver(os.environ['ASTER_NATIVE_REDIS_TEST_URL'],legacy=sources) as saver:
            graph=create_deep_agent(model=model,tools=[],subagents=[],checkpointer=saver)
            assert [m.content for m in (await graph.aget_state(cfg)).values['messages']]==['First request','First answer','Second request','Second answer']
            await saver.adelete_thread(thread);await saver._redis.delete(saver.migration_key(thread))
