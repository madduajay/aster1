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
from model_analysis_helpers import model_prediction,install_analysis
from personal_agent.model_tasks import contract
from personal_agent.task_parameters import count_value
from personal_agent.thread_ids import main_thread_id
from dining_test_helpers import agent_service,submit_agent
from test_turn_analysis import Judge,prediction
from test_agent import ScriptedModel
from test_system1_gatekeeper import new_run

PROMPT='Show me 3 vegetarian-friendly Indian restaurants in Phoenix for dinner.'


@pytest.mark.parametrize('kind,value,expected',[
 ('quantity','3',3),('quantity','three',3),('quantity','two',2),
 ('adults','2 people',None),('rooms','1 room',None),('star_rating','5 star',None)])
def test_model_entity_roles_keep_result_count_separate_from_occupancy_and_rating(kind,value,expected):
 p=model_prediction(1,value,action='dining_search_venues',topics=['Dining'],entities=[(kind,value)])
 quantities=[e.text for e in p.entities if e.type=='quantity']
 assert (count_value(quantities[0]) if quantities else None)==expected
 task=contract({'prediction':p.model_dump(),'backend':'gliner'},1)
 assert task['bounded'] and task['entities'][0]['text']==value


@pytest.mark.parametrize('intent,complexity,action',[
 ('compare','high','dining_search_venues'),('plan','high','travel_search_hotels'),
 ('request_booking','low','dining_search_venues'),('research','low','other')])
def test_model_interpretation_never_marks_reasoning_or_unregistered_work_as_bounded(intent,complexity,action):
 p=model_prediction(1,'Unresolved request',action=action,topics=['Dining'],intents=[intent],complexity=complexity)
 task=contract({'prediction':p.model_dump(),'backend':'llm'},1)
 assert task is None or not task['bounded']


def dining_prediction(mid,text):
 return model_prediction(mid,text,action='dining_search_venues',topics=['Dining'],entities=[
  ('quantity','3'),('dietary_requirement','vegetarian-friendly'),('cuisine','Indian'),('city','Phoenix'),('meal','dinner')])


@pytest.fixture
def broker(tmp_path):
 catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[c for c in cities() if c['name'] in {'Phoenix','Paris','London','New York'}])
 return LocalTools(tmp_path,catalog=catalog)


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_all_modes_and_users_keep_dining_on_native_system1_with_exact_filters(database,users,broker,monkeypatch,mode,user_index):
 user=users[user_index]['id'];sid=database.new_session(user)
 responses=[AIMessage(content='Must not invoke the reasoning model')]
 if mode=='llm':responses=[AIMessage(content='',tool_calls=[{'name':'dining_search_venues','args':{'location':'Phoenix','limit':3,'cuisine':'Indian','meal':'dinner','dietary_requirements':['vegetarian']},'id':'native-lookup','type':'tool_call'}]),AIMessage(content='Lookup complete.')]
 service=agent_service(database,responses)
 analyzer,judge=await install_analysis(service,database,user,sid,dining_prediction)
 seen=[]
 async def call(runtime,uid,name,args,approval=None):
  seen.append((uid,name,args));return await broker.call(name,args,uid,approval)
 monkeypatch.setattr('availability.discovery.call_unified',call)
 try:
  result=await service.submit(user,sid,PROMPT,analysis_mode=mode)
  from test_agent import wait_service
  await wait_service(service,result['run_id'])
  assert database.one('SELECT status FROM runs WHERE id=?',(result['run_id'],))['status']=='completed'
  assert len(service.engine.model.seen)==(2 if mode=='llm' else 0) and len(judge.calls)==int(mode!='auto')
  assert len(seen)==1 and seen[0][0]==user and seen[0][1]=='dining_search_venues'
  args=seen[0][2]
  assert args['limit']==3 and args['dietary_requirements']==['vegetarian'] and args['cuisine']=='Indian' and args['meal']=='dinner'
  state=await service.engine.graph(user,result['run_id'],{'session_id':sid}).aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
  from personal_agent.harness_turns import materialize
  record=materialize(list(state.values['aster_turns'].values()),state.values['messages'])[-1]
  records=record['tool_calls'][0]['result']['records']
  assert len(records)==3 and all('vegetarian' in row['dietary_requirements'] for row in records)
  mid=record['source_message_id'];analysis=stored(database,user,sid,mid)
  assert analysis['tool_task']['bounded'] and analysis['tool_task']['unresolved']==[]
  assert ('quantity','3') in [(e['type'],e['text']) for e in analysis['prediction']['entities']]
  assert set(analysis['llm_requested_fields'])==({'topics','intents','complexity','dialogue_act','action','entities'} if mode=='llm' else {'entities'} if mode=='laya' else set())
  assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(result['run_id'],))
  if mode=='llm':analyzer._extract.assert_not_called();analyzer.laya.extract.assert_not_awaited()
 finally:await service.close();await service.engine.client.close()


async def test_uncertain_action_repairs_only_action_with_count_and_full_dietary_span(database,users):
 user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',PROMPT)
 from personal_agent.nlu_schema import prepare
 prepare(database,user,sid,mid,'auto');judge=Judge(dining_prediction(mid,PROMPT));analyzer=TurnAnalyzer(database,judge)
 p=dining_prediction(mid,PROMPT);raw={}
 from personal_agent.nlu_policy import apply
 p=type(p).model_validate(apply(p,raw))
 p=p.model_copy(update={'confidence':{**p.confidence,'action':.6}})
 analyzer.model=object();analyzer._extract=Mock(return_value=(p,raw))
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
 mid=database.message(user,sid,'user',PROMPT);run=new_run(database,user,sid)
 await install_analysis(service,database,user,sid,dining_prediction)
 await service.analyzer.analyze(user,sid,mid)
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
 model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'discover_options','args':{'query_index':0},'id':'native-discovery','type':'tool_call'}])])
 result=await Agent('dining',tmp_path,model,InMemorySaver(),research_client=MCPDiscovery(tmp_path)).query(task)
 assert len(model.seen)==1 and len(calls)==1 and calls[0]['limit']==3 and calls[0]['dietary_requirements']==['vegetarian']
 rows=result['response_sections'][0]['items']
 assert len(rows)==3 and all('vegetarian' in row['dietary_requirements'] for row in rows)
