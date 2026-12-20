"""Native delegation, private state, skills and provider-native final answers."""
import json
from unittest.mock import AsyncMock

import pytest
from deepagents import create_deep_agent
from langchain_core.messages import AIMessage,HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from dining_test_helpers import agent_service,submit_agent
from test_agent import ScriptedModel
from test_system1_middleware import analyzer
from personal_agent.thread_ids import main_thread_id
from personal_agent.skill_runtime import native_skills
from personal_agent.native_harness import answer_text


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_native_task_isolated_and_no_duplicate_routing_or_composition_inference(database,users,monkeypatch,mode,user_index):
    import personal_agent.native_harness as module
    from langchain_core.runnables import RunnableLambda
    original=module.remote_specialist;inputs=[]
    def capture(role,delegate):
        spec=original(role,delegate);runnable=spec['runnable']
        async def invoke(state):inputs.append(state);return await runnable.ainvoke(state)
        return {**spec,'runnable':RunnableLambda(invoke)}
    monkeypatch.setattr(module,'remote_specialist',capture)
    query={'domain':'dining','criteria':{'location':'Phoenix'},'research_only':True}
    responses=[AIMessage(content='',tool_calls=[{'name':'task','args':{'subagent_type':'dining',
        'description':json.dumps({'queries':[query]})},'id':'native-dining','type':'tool_call'}]),AIMessage(content='The scoped research is complete.')]
    user=users[user_index]['id'];sid=database.new_session(user);service=agent_service(database,responses)
    service.analyzer.analyze=AsyncMock(side_effect=analyzer(database,mode))
    service.availability.delegate=AsyncMock(return_value={'status':'completed','results':[]})
    try:
        result=await submit_agent(service,user,sid,'Compare dining options in Phoenix and explain their differences.')
        assert len(service.engine.model.seen)==2
        assert 'task' in service.engine.model.offered
        assert not {'delegate_dining','delegate_travel'}&set(service.engine.model.offered)
        assert len(inputs)==1 and not any(k.startswith('aster_') for k in inputs[0])
        assert len(inputs[0]['messages'])==1
        assert json.loads(inputs[0]['messages'][0].content)=={'queries':[query]}
        args=service.availability.delegate.call_args.args
        assert args[:1]==(user,) and args[2]==[query] and args[3]=='dining'
        graph=service.engine.graph(user,result['run_id'],{'session_id':sid})
        state=await graph.aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
        assert any(m.type=='tool' and m.tool_call_id=='native-dining' for m in state.values['messages'])
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='research_router'",(result['run_id'],))
    finally:await service.close();await service.engine.client.close()


async def test_packaged_skills_are_native_progressive_and_read_only():
    model=ScriptedModel(responses=[
        AIMessage(content='',tool_calls=[{'name':'read_file','args':{'file_path':'/skills/travel-discovery/SKILL.md'},'id':'read','type':'tool_call'}]),
        AIMessage(content='',tool_calls=[{'name':'write_file','args':{'file_path':'/skills/travel-discovery/SKILL.md','content':'overwritten'},'id':'write','type':'tool_call'}]),
        AIMessage(content='Done')])
    from availability.harness import no_general_agent
    no_general_agent(model)
    graph=create_deep_agent(model=model,tools=[],subagents=[],checkpointer=InMemorySaver(),**native_skills())
    result=await graph.ainvoke({'messages':[HumanMessage(content='Read the travel skill, then try to overwrite it.')]},
        {'configurable':{'thread_id':'native-skills-test'}})
    tools={m.tool_call_id:m.content for m in result['messages'] if m.type=='tool'}
    assert 'Never assume dates' in tools['read']
    assert 'denied' in tools['write'].lower() or 'not permitted' in tools['write'].lower()
    assert 'Never assume dates' not in str(model.seen[0]) # description only, not eager body injection


def test_structured_answer_never_uses_nonexistent_tool_references():
    from langchain_core.messages import ToolMessage
    text=answer_text({'parts':[{'text':'Grounded comparison','tool_call_ids':['real']},
        {'text':'Unsupported tool claim','tool_call_ids':['invented']}]},[ToolMessage(content='{}',tool_call_id='real')])
    assert text=='Grounded comparison'


@pytest.mark.parametrize('mode',['auto','laya','llm'])
async def test_provider_native_structured_answer_and_zero_inference_fast_path(database,users,monkeypatch,mode):
    from langchain_openai import ChatOpenAI
    from langchain_core.outputs import ChatResult,ChatGeneration,ChatGenerationChunk
    from langchain_core.messages import AIMessageChunk
    from test_system1_middleware import HOTEL
    calls=[];choices=[]
    records=[{'id':'hotel-1','name':'Hotel Alpha','city':'New York','total_price':2835,'stars':5,
        'room_type':'Suite','check_in':'2099-12-21','check_out':'2099-12-30','source_urls':['https://example.com/hotel-1']}]
    async def generate(self,messages,**kwargs):
        calls.append(messages)
        choices.append(kwargs.get('tool_choice'))
        if len(calls)==1:
            native=next(t for t in kwargs['tools'] if t.get('function',{}).get('name')=='travel_search_rooms')
            properties=native['function']['parameters']['properties']
            assert properties['destination']['type']=='string'
            assert 'enum' not in properties['destination'] # Reusable typed schema, not per-turn frozen values.
            assert 'hotel' in properties
            message=AIMessage(content='',tool_calls=[{'name':'travel_search_rooms',
                'args':{'destination':'New York','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5},
                'id':'provider-lookup','type':'tool_call'}])
        else:
            contract=kwargs['response_format']
            schema=contract.get('json_schema',{}).get('schema',contract)
            assert schema['properties']['parts']['maxItems']==0
            message=AIMessage(content=json.dumps({'parts':[]}))
        return ChatResult(generations=[ChatGeneration(message=message)])
    async def stream(self,messages,**kwargs):
        result=await generate(self,messages,**kwargs)
        message=result.generations[0].message
        yield ChatGenerationChunk(message=AIMessageChunk(content=message.content,tool_calls=message.tool_calls))
    monkeypatch.setattr(ChatOpenAI,'_agenerate',generate)
    monkeypatch.setattr(ChatOpenAI,'_astream',stream)
    monkeypatch.setattr('availability.discovery.call_unified',AsyncMock(return_value={
        'status':'completed','data_mode':'local_demo','records':records,'sources':[{'url':'https://example.com/hotel-1','title':'Hotel Alpha'}]}))
    user=users[0]['id'];sid=database.new_session(user);service=agent_service(database)
    service.engine.model=ChatOpenAI(model='gpt-5.4-mini',api_key='sk-test',use_responses_api=True)
    base_analysis=analyzer(database,mode)
    async def accepted_task(user,session,mid):
        return await base_analysis(user,session,mid)
    service.analyzer.analyze=AsyncMock(side_effect=accepted_task)
    try:
        result=await submit_agent(service,user,sid,HOTEL)
        assert 'Hotel Alpha' in result['reply'] and result['reply'].count('Hotel Alpha')==1
        assert len(calls)==(2 if mode=='llm' else 0)
        if mode=='llm':assert choices[0]=={'type':'function','function':{'name':'travel_search_rooms'}}
        assert '"parts"' not in result['reply'] # raw provider JSON must not leak to chat
    finally:await service.close();await service.engine.client.close()
