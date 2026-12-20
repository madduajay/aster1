from unittest.mock import AsyncMock
from langgraph.checkpoint.memory import InMemorySaver
from availability.catalog_cities import cities
from availability.local_catalog import LocalCatalog
from availability.local_tools import LocalTools
from availability.discovery import MCPDiscovery
from availability.contracts import Task
from availability.subagent import Agent
from personal_agent.nlu_schema import prepare
from test_agent import ScriptedModel
from test_availability import service_for
from test_session_memory_inspection import seed


async def test_gateway_accepts_correlated_owner_scoped_local_specialist_inventory(database,users,tmp_path,monkeypatch):
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    prepare(database,uid,sid,mid,'llm')
    service=service_for(database,[]);gateway=service.availability
    gateway.harness_memory.prepare_delegation=AsyncMock(return_value={'status':'empty','payload':{}})
    catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[r for r in cities() if r['name']=='New York'])
    broker=LocalTools(tmp_path,catalog=catalog)
    async def call(runtime,user,name,args):return await broker.call(name,args,user)
    monkeypatch.setattr('availability.discovery.call_unified',call)
    from test_prescribed_specialist import task_for
    original=task_for('hotels').model_copy(update={'user_id':uid,'session_id':sid,'source_message_id':mid,
        'analysis_mode':'llm'})
    from langchain_core.messages import AIMessage
    planner=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'discover_options','args':{'query_index':0},'id':'discover','type':'tool_call'}]),AIMessage(content='',tool_calls=[{'name':'search_hotels','args':{'query_index':0},'id':'inventory','type':'tool_call'}])])
    agent=Agent('travel',tmp_path,planner,InMemorySaver(),research_client=MCPDiscovery(tmp_path))
    async def api(role,path,user,body):return await agent.query(Task.model_validate(body))
    gateway.api=api
    try:
        result=await gateway.check(original)
        assert result['results'][0].get('options') and result.get('data_mode')=='local_demo',result
        saved=gateway.store.one('SELECT status,execution FROM subagent_calls')
        assert saved['status']=='returned' and 'local_catalog' in saved['execution']
    finally:await service.engine.client.close();await service.analyzer.close()
