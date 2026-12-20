"""Source-grounded counts/filters survive classification and native execution."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from availability.catalog_cities import cities
from availability.local_catalog import LocalCatalog
from availability.local_tools import LocalTools
from availability.contracts import Task,criteria
from availability.discovery import MCPDiscovery
from availability.subagent import Agent
from personal_agent.nlu import TurnAnalyzer
from personal_agent.nlu_schema import stored
from personal_agent.tool_tasks import propose,explicit_count
from personal_agent.thread_ids import main_thread_id
from dining_test_helpers import agent_service,submit_agent
from test_turn_analysis import Judge,prediction
from test_agent import ScriptedModel
from test_system1_gatekeeper import new_run

PROMPT='Show me 3 vegetarian-friendly Indian restaurants in Phoenix for dinner.'


@pytest.mark.parametrize('text,family,count',[
 (PROMPT,'dining',3),
 ('Show me three gluten-free Indian restaurants in Phoenix','dining',3),
 ('Find two vegan-friendly restaurants in Paris','dining',2),
 ('Show me 3 romantic 5-star hotels in Paris with a pool','hotels',3),
 ('Show me 5 star hotels in New York for 2 people and 1 room','hotels',None),
 ('Show 2 business flights from Phoenix to Paris on 2099-12-21 for 2 passengers','flights',2),
 ('List 2 activities in London','activities',2),
 ('Show me two destinations','destinations',2)])
def test_modified_counts_are_bounded_without_confusing_occupancy_or_rating(text,family,count):
 task=propose(None,'user','chat',{'id':1,'content':text},[])
 assert task and task['bounded'],task
 assert explicit_count(text,family)==count
 assert all(text[e['start']:e['end']]==e['text'] for e in task['entities'])


@pytest.mark.parametrize('text',[
 'Show me 3 unicorn-friendly restaurants in Phoenix',
 'Show me 3 vegetarian-friendly restaurants in Phoenix and compare their history',
 'Show me 3 restaurants in Phoenix without vegetarian food',
 'Show me 3 restaurants and 2 hotels in Phoenix',
 'Show me 101 Indian restaurants in Phoenix',
 'Show me 3 or 4 Indian restaurants in Phoenix'])
def test_unsupported_or_ambiguous_constraints_still_require_interpretation(text):
 task=propose(None,'user','chat',{'id':1,'content':text},[])
 assert task is None or not task['bounded']


@pytest.fixture
def broker(tmp_path):
 catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[c for c in cities() if c['name'] in {'Phoenix','Paris','London','New York'}])
 return LocalTools(tmp_path,catalog=catalog)


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_all_modes_and_users_keep_dining_on_native_system1_with_exact_filters(database,users,broker,monkeypatch,mode,user_index):
 user=users[user_index]['id'];sid=database.new_session(user)
 service=agent_service(database,[AIMessage(content='Must not call the reasoning model')])
 await service.analyzer.close()
 judge=Judge(prediction(1));analyzer=TurnAnalyzer(database,judge);service.analyzer=analyzer
 analyzer.model=SimpleNamespace(create_schema=lambda:None);analyzer.laya.model=object()
 analyzer._extract_action=Mock(side_effect=lambda text,options:{'action':next(iter(options)),'confidence':.99,'model':'local-fixture'})
 analyzer.laya.classify_action=AsyncMock(side_effect=lambda text,options:{'action':next(iter(options)),'confidence':.99,'model':'local-fixture'})
 analyzer._extract=Mock(side_effect=AssertionError('No repeated broad classification'))
 analyzer.laya.extract=AsyncMock(side_effect=AssertionError('No repeated broad classification'))
 seen=[]
 async def call(runtime,uid,name,args,approval=None):
  seen.append((uid,name,args));return await broker.call(name,args,uid,approval)
 monkeypatch.setattr('availability.discovery.call_unified',call)
 try:
  result=await service.submit(user,sid,PROMPT,analysis_mode=mode)
  from test_agent import wait_service
  await wait_service(service,result['run_id'])
  assert database.one('SELECT status FROM runs WHERE id=?',(result['run_id'],))['status']=='completed'
  assert not service.engine.model.seen and len(judge.calls)==int(mode=='llm')
  assert len(seen)==1 and seen[0][0]==user and seen[0][1]=='dining_search_venues'
  args=seen[0][2]
  assert args['limit']==3 and args['dietary_requirements']==['vegetarian'] and args['cuisine']=='Indian' and args['meal']=='dinner'
  state=await service.engine.graph(user,result['run_id'],{'session_id':sid}).aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
  record=list(state.values['aster_records'].values())[-1]
  records=record['tool_calls'][0]['result']['records']
  assert len(records)==3 and all('vegetarian' in row['dietary_requirements'] for row in records)
  mid=record['source_message_id'];analysis=stored(database,user,sid,mid)
  assert analysis['tool_task']['bounded'] and analysis['tool_task']['unresolved']==[]
  assert ('quantity','3') in [(e['type'],e['text']) for e in analysis['prediction']['entities']]
  assert analysis['llm_requested_fields']==(['action'] if mode=='llm' else [])
  assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(result['run_id'],))
  if mode=='llm':analyzer._extract_action.assert_not_called();analyzer.laya.classify_action.assert_not_awaited()
 finally:await service.close();await service.engine.client.close()


async def test_uncertain_action_repairs_only_action_with_count_and_full_dietary_span(database,users):
 user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',PROMPT)
 from personal_agent.nlu_schema import prepare
 prepare(database,user,sid,mid,'laya');judge=Judge(prediction(mid));analyzer=TurnAnalyzer(database,judge)
 analyzer.laya.model=object();analyzer.laya.classify_action=AsyncMock(return_value={'action':'dining_search_venues','confidence':.6})
 try:
  result=await analyzer.analyze(user,sid,mid)
  assert result['accepted'] and result['llm_requested_fields']==['action'] and len(judge.calls)==1
  entities=result['prediction']['entities']
  assert ('quantity','3') in [(e['type'],e['text']) for e in entities]
  assert ('dietary_requirement','vegetarian-friendly') in [(e['type'],e['text']) for e in entities]
 finally:await analyzer.close()


async def test_delegation_cannot_erase_grounded_count_and_diet_when_main_escalates(database,users):
 user=users[0]['id'];sid=database.new_session(user)
 service=agent_service(database,[AIMessage(content='Unused')])
 database.message(user,sid,'user',PROMPT);run=new_run(database,user,sid)
 try:
  task=service.availability.envelope(user,run,[{'domain':'dining','criteria':{'location':'Phoenix'},'research_only':True}],'dining')
  assert task.queries[0].criteria['limit']==3 and task.queries[0].criteria['dietary_requirements']==['vegetarian']
  assert task.options['option_counts']['dining']=={'count':3,'explicit':True}
  from availability.delegation import focus
  scoped=focus(task,'dining')
  assert {'limit','dietary_requirements'}<={item['field'] for item in scoped.task_brief['field_evidence']}
 finally:await service.close();await service.engine.client.close()


async def test_specialist_and_provider_preserve_explicit_count_and_diet(broker,tmp_path,monkeypatch):
 calls=[]
 async def call(runtime,user,name,args,*extra):
  calls.append(args);return await broker.call(name,args,user)
 monkeypatch.setattr('availability.discovery.call_unified',call)
 c={'location':'Phoenix','cuisine':'Indian','meal':'dinner','dietary_requirements':['vegetarian'],'limit':3}
 normalized,_=criteria('dining',c);assert normalized==c
 task=Task(request_id='diet-count-request',user_id='any-user',session_id='any-chat',source_message_id=1,
  queries=[{'domain':'dining','criteria':c,'research_only':True}],prompt=PROMPT,
  task_brief={'method':'conversation_model','field_evidence':[{'query_index':0,'field':k,'source_message_ids':[1]} for k in c],
   'unknown_fields':[],'validation_errors':[]},memory={'status':'hit','payload':{}},
  options={'option_counts':{'dining':{'count':3,'explicit':True}}})
 model=ScriptedModel(responses=[])
 result=await Agent('dining',tmp_path,model,InMemorySaver(),research_client=MCPDiscovery(tmp_path)).query(task)
 assert not model.seen and len(calls)==1 and calls[0]['limit']==3 and calls[0]['dietary_requirements']==['vegetarian']
 rows=result['response_sections'][0]['items']
 assert len(rows)==3 and all('vegetarian' in row['dietary_requirements'] for row in rows)
