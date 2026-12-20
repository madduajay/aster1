"""Native MCP, reusable invocation context and single-copy checkpoint evidence."""
import asyncio
import json
from unittest.mock import AsyncMock
import httpx
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from dining_test_helpers import agent_service,submit_agent
from test_system1_middleware import HOTEL,analyzer


async def test_one_compiled_graph_isolates_concurrent_users_and_keeps_results_only_in_native_messages(database,users,monkeypatch):
    service=agent_service(database);people=[users[0]['id'],users[5]['id']]
    sessions=[database.new_session(user) for user in people]
    base=analyzer(database,'auto')
    async def classify(user,session,mid):
        result=await base(user,session,mid)
        if user==people[1]:result['requested_mode']='laya'
        return result
    service.analyzer.analyze=AsyncMock(side_effect=classify)
    async def provider(runtime,user,name,args):
        await asyncio.sleep(0)
        return {'status':'completed','records':[{'id':user,'name':'private-native-result-'+user}], 'sources':[]}
    monkeypatch.setattr('availability.discovery.call_unified',provider)
    try:
        answers=await asyncio.gather(*(submit_agent(service,user,sid,HOTEL) for user,sid in zip(people,sessions)))
        assert service.engine.graph() is service.engine.graph(people[1],answers[1]['run_id'],{})
        from personal_agent.thread_ids import main_thread_id
        for i,answer in enumerate(answers):
            assert 'private-native-result-'+people[i] in answer['reply']
            assert 'private-native-result-'+people[1-i] not in answer['reply']
            state=await service.engine.graph().aget_state({'configurable':{'thread_id':main_thread_id(people[i],sessions[i])}})
            assert state.values['aster_records']=={}
            assert all('result' not in c for r in state.values['aster_turns'].values() for c in r['tool_calls'])
            extra=json.dumps({k:v for k,v in state.values.items() if k!='messages'},default=str)
            assert 'private-native-result-' not in extra
            assert any(m.type=='tool' and 'private-native-result-'+people[i] in m.content for m in state.values['messages'])
        assert not service.engine.model.seen
    finally:await service.close();await service.engine.client.close()


async def test_official_mcp_adapter_loads_typed_tools_and_executes_actual_server(tmp_path):
    from availability.unified_mcp import create_app
    from availability.local_tools import LocalTools
    from availability.local_catalog import LocalCatalog
    from availability.catalog_cities import cities
    from availability.security import Security
    from availability.native_mcp import payload
    catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[c for c in cities() if c['name']=='New York'])
    app=create_app(tmp_path,LocalTools(tmp_path,catalog=catalog));url='http://127.0.0.1:55475/mcp/'
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),headers=Security(tmp_path).headers('owner')) as http:
            async with streamable_http_client(url,http_client=http) as (read,write,_):
                async with ClientSession(read,write) as session:
                    await session.initialize();tools=await load_mcp_tools(session)
                    rooms=next(t for t in tools if t.name=='travel_search_rooms')
                    assert 'parameters' not in rooms.args_schema['properties']
                    assert rooms.args_schema['properties']['destination']['type']=='string'
                    result=await rooms.ainvoke({'name':rooms.name,'id':'native-protocol','type':'tool_call','args':{
                        'destination':'New York','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'amenities':['swimming_pool'],'limit':3}})
                    data=payload(result)
                    assert data['status']=='completed' and len(data['records'])==3
                    assert all('swimming_pool' in r['amenities'] for r in data['records'])


def test_structured_narrative_keeps_requested_tables_and_explanations():
    from personal_agent.native_harness import answer_text
    from personal_agent.response_parts import additional_prose
    text='**First hotel recommendation**\n\n| Hotel | Tradeoff |\n|---|---|\n| Known Hotel | Quiet but expensive |\n\nIf you want quiet rooms, this is the better choice.'
    structured={'parts':[{'text':text,'tool_call_ids':[]}]}
    group={'results':[{'domain':'hotels','status':'completed','options':[{'name':'Known Hotel'}]}]}
    assert additional_prose(answer_text(structured),[group])==text

async def test_nearby_hotel_dining_executes_inside_checkpointed_native_tool_node(tmp_path,monkeypatch):
    from availability.subagent import Agent
    from availability.contracts import Task
    from test_agent import ScriptedModel
    from langgraph.config import get_config
    observed=[];graphs=[]
    import availability.subagent as module
    factory=module.create_deep_agent
    def capture(**kwargs):
        graph=factory(**kwargs);graphs.append(graph);return graph
    monkeypatch.setattr(module,'create_deep_agent',capture)
    async def complete(client,task,response,*args,**kwargs):
        observed.append(get_config()['metadata']['langgraph_node'])
        response['response_sections']=[{'kind':'hotel_dining','status':'completed','items':[{'name':'Nearby Venue'}]}]
    monkeypatch.setattr('availability.hotel_dining.complete',complete)
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'research_nearby_dining','id':'nearby','args':{}}])])
    task=Task(request_id='nearby-native',user_id='owner',session_id='conversation',source_message_id=1,
        prompt='Find dining around the first hotel.',queries=[{'domain':'dining','criteria':{'location':'New York'},'research_only':True}],
        related_hotel={'request':{'placement':'nearby','source':{'message_id':1,'quote':'around the first hotel'}},
            'anchor':{'name':'First Hotel','destination':'New York'}})
    result=await Agent('dining',tmp_path,model,InMemorySaver(),research_client=object()).query(task)
    assert observed==['tools']
    assert result['response_sections'][0]['items'][0]['name']=='Nearby Venue'
    state=await graphs[0].aget_state({'configurable':{'thread_id':result['memory_trace']['checkpoint_thread_id']}})
    assert any(m.type=='tool' and m.tool_call_id=='nearby' and 'Nearby Venue' in m.content for m in state.values['messages'])


def test_runtime_context_contains_references_instead_of_second_tool_payload():
    from personal_agent.system1_middleware import model_context,checkpoint_context
    result={'records':[{'id':'unique-proof','name':'Original exact record','total_price':400}]}
    context={'harness_turns':[],
        'recent_availability':[{'domain':'hotels','criteria':{'destination':'New York'},'status':'completed','options':result['records']}],
        'completed_work':[{'tool':'legacy','result':result}],
        'completed_evidence_plan':{'calls':[{'call_id':'actual-tool-call','result':result}]}}
    for projection in (model_context(context),checkpoint_context(context)):
        assert 'unique-proof' not in json.dumps(projection)
        assert projection['completed_evidence_plan']['calls']==[{'call_id':'actual-tool-call'}]
        assert projection['recent_availability'][0]['criteria']['destination']=='New York'
