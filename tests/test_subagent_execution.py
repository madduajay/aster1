import asyncio,json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from availability.contracts import Task
from availability.execution import Recorder,current,step
from availability.subagent import Agent
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from test_agent import ScriptedModel
from test_availability import D
from personal_agent.local_entities import labels


async def test_actual_tool_and_provider_steps_survive_in_the_saved_specialist_response(tmp_path,monkeypatch):
    async def company(security,domain,name,args):
        return {'domain':domain,'query_id':args['query_id'],'criteria':args['criteria'],
            'status':'completed','available':True,'options':[{'name':args['criteria']['venue']}],'provenance':'Company dining'}
    monkeypatch.setattr('availability.subagent.call_company',company)
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'search_dining',
        'args':{'query_index':0},'id':'check','type':'tool_call'}]),AIMessage(content='Done')])
    agent=Agent('dining',tmp_path,model,InMemorySaver())
    task=Task(request_id='captured-execution',user_id='u',session_id='s',source_message_id=1,queries=[{'domain':'dining','criteria':D}])
    result=await agent.query(task);trace=result['execution_trace']
    assert trace['complete']
    assert [s['kind'] for s in trace['steps']]==['model','tool','company_mcp']
    assert result['memory_trace']['model_calls_attempted']==1
    provider=trace['steps'][2]
    assert provider['parent_id']==trace['steps'][1]['id']
    assert provider['arguments']['criteria']['venue']==D['venue']
    assert provider['result']['available'] is True
    assert json.loads(agent.store.one('SELECT result FROM tasks')['result'])['execution_trace']==trace


async def test_native_dining_task_has_provider_steps_in_its_planning_loop(tmp_path):
    quote='Garden Table is near Harbor Hotel.';url='https://restaurant.example/garden'
    candidate={'name':'Garden Table','stars':None,'connections':[],'route_verified':False,
        'description':'Off-property dining.','evidence_quote':quote,'proximity_evidence':quote,
        'placement':'nearby','source_urls':[url]}
    direct={k:v for k,v in candidate.items() if k not in {'stars','connections','route_verified','evidence_quote','proximity_evidence'}}
    direct['description']=quote+' Off-property dining. [Source]('+url+')'
    web=SimpleNamespace(output_text=json.dumps({'candidates':[direct]}),output=[SimpleNamespace(type='message',content=[
        SimpleNamespace(annotations=[SimpleNamespace(type='url_citation',url=url,title='Garden Table')])])])
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(side_effect=[
        SimpleNamespace(output_text=json.dumps({k:[] for k in labels('dining','task')})),web])))
    task=Task(request_id='direct-dining-execution',user_id='u',session_id='s',source_message_id=1,
        prompt='Research dining around the selected hotel.',queries=[{'domain':'dining','criteria':{'location':'Dublin'},'research_only':True}],
        related_hotel={'request':{'placement':'nearby','source':{'message_id':1,'quote':'dining around the hotel'}},
            'anchor':{'name':'Harbor Hotel','destination':'Dublin'}})
    result=await Agent('dining',tmp_path,ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'research_nearby_dining','args':{},'id':'nearby','type':'tool_call'}])]),InMemorySaver(),research_client=client).query(task)
    assert result['memory_trace']['model_calls_attempted']==1
    assert {'model','tool','entity_extraction','extraction','web_research'}<=set(s['kind'] for s in result['execution_trace']['steps'])
    assert result['execution_trace']['complete']
    assert result['response_sections'][0]['items'][0]['name']=='Garden Table'


async def test_parallel_execution_contexts_are_isolated_and_capture_is_bounded():
    async def captured(label):
        recorder=Recorder();token=current.set(recorder)
        try:
            with step(label,'tool',{'password':'never-show','label':label}) as observed:
                await asyncio.sleep(0)
                observed['result']={'label':label,'secret':'hidden'}
            return recorder.snapshot()
        finally:current.reset(token)
    a,b=await asyncio.gather(captured('first'),captured('second'))
    assert [x['name'] for x in a['steps']]==['first'] and [x['name'] for x in b['steps']]==['second']
    assert 'never-show' not in json.dumps(a) and b['steps'][0]['result']['secret']=='[REDACTED]'
    recorder=Recorder();row=recorder.begin('large','tool');recorder.finish(row,{'body':'x'*20000})
    assert not recorder.snapshot()['complete'] and recorder.snapshot()['truncated']
