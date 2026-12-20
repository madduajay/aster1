import json,time
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from availability.local_catalog import LocalCatalog
from availability.local_tools import LocalTools
from availability.catalog_cities import cities
from system1_test_helpers import PlanningFixture as Gatekeeper
from model_analysis_helpers import model_prediction
from personal_agent.model_tasks import contract


def context_for(db,user,sid,text,topic='Travel',intent='recommend',complexity='low',entities=(),dialogue='standalone_request',action=None):
    mid=db.message(user,sid,'user',text)
    current=next(m for m in db.visible_messages(user,sid) if m['id']==mid)
    if action is None:
        action=('dining_search_venues' if topic=='Dining' else
            'travel_search_rooms' if any(k=='check_in' for k,_ in entities) else 'travel_search_hotels')
    p=model_prediction(mid,text,action=action,topics=[topic],entities=entities,intents=[intent],complexity=complexity,dialogue_act=dialogue)
    analysis={'accepted':True,'backend':'gliner','requested_mode':'auto','prediction':p.model_dump()}
    analysis['tool_task']=contract(analysis,mid)
    return {'session_id':sid,'current_user_message':current,'active_context':{'context_id':'C1','source_message_ids':[mid]},
        'turn_analysis':analysis,
        'shared_memory':{'notes':[],'dependency_note_ids':[]}}


def new_run(db,user,sid):
    db.execute("UPDATE runs SET status='completed' WHERE user_id=? AND status='running'",(user,))
    run='system1-'+str(time.time_ns())
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,user,sid,time.time()))
    return run


@pytest.fixture
def local_tools(tmp_path):
    subset=[r for r in cities() if r['name'] in {'New York','Phoenix','London','Paris'}]
    return LocalTools(tmp_path,catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=subset))


@pytest.mark.parametrize('user_index',[0,5,-1])
@pytest.mark.parametrize('mode',['auto','laya','llm'])
async def test_complete_hotel_request_selects_local_tool_without_reasoning_model(database,users,local_tools,user_index,mode):
    user=users[user_index]['id'];sid=database.new_session(user)
    text='Show 5 star hotels in New York for 2 people and 1 room, check in 2099-12-21 and checkout 2099-12-30 with a swimming pool'
    context=context_for(database,user,sid,text,entities=[('city','New York'),('check_in','2099-12-21'),('check_out','2099-12-30'),('amenity','swimming pool'),('star_rating','5 star'),('adults','2 people'),('rooms','1 room')])
    context['turn_analysis']['requested_mode']=mode
    context['travel_date_resolution']={'span':{'start':'2099-12-21','end':''}}
    run=new_run(database,user,sid)
    async def call(name,args):return await local_tools.call(name,args,user)
    caller=AsyncMock(side_effect=call)
    body=await Gatekeeper(SimpleNamespace(db=database),caller).run(user,sid,run,context)
    if mode=='llm':
        assert body is None and context['system1_gate']['route']=='system2'
        caller.assert_not_called();return
    assert 'Local demonstration' in body and 'New York' in body
    name,args=caller.call_args.args
    assert name=='travel_search_rooms' and args['stars']==5 and args['guests']==2 and args['rooms']==1
    assert args['check_in']=='2099-12-21' and args['check_out']=='2099-12-30' and args['amenities']==['swimming_pool']
    assert context['system1_gate']['deepagent_required'] is False


async def test_missing_room_count_asks_without_guessing_or_invoking_tool(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    context=context_for(database,user,sid,'Show hotels in New York for 2 people, check in 2099-12-21 and checkout 2099-12-30',
        entities=[('city','New York'),('check_in','2099-12-21'),('check_out','2099-12-30'),('adults','2 people')])
    caller=AsyncMock();run=new_run(database,user,sid)
    result=await Gatekeeper(SimpleNamespace(db=database),caller).run(user,sid,run,context)
    assert 'number of rooms' in result;caller.assert_not_awaited()


async def test_memory_recall_keeps_existing_direct_workflow_with_unmatched_catalog_words(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    context=context_for(database,user,sid,'Show my dining preferences',topic='Dining',intent='recall_history')
    context['turn_analysis']['tool_task']={'action':'dining_search_venues','bounded':False,'unresolved':[{'text':'preferences'}]}
    context['shared_memory']['notes']=[{'id':'pref','kind':'preference','text':'Prefers Indian cuisine.'}]
    caller=AsyncMock()
    result=await Gatekeeper(SimpleNamespace(db=database),caller).run(user,sid,new_run(database,user,sid),context)
    assert 'Prefers Indian cuisine' in result;caller.assert_not_awaited()


async def test_dining_uses_owned_preferences_and_preserves_explicit_cuisine(database,users,local_tools):
    user=users[0]['id'];sid=database.new_session(user)
    async def call(name,args):return await local_tools.call(name,args,user)
    for text,entities,expected in [('Show dining venues in New York',[('city','New York')],'Indian'),
        ('Show Italian restaurants in New York',[('city','New York'),('cuisine','Italian')],'cuisine: Italian')]:
        context=context_for(database,user,sid,text,topic='Dining',entities=entities)
        context['shared_memory']['notes']=[{'id':'pref-1','kind':'preference','scope':'user','text':'Prefers Indian cuisine.',
            'memory_key':'preference.dining.cuisine'}]
        body=await Gatekeeper(SimpleNamespace(db=database),call).run(user,sid,new_run(database,user,sid),context)
        assert expected in body
        if 'Italian' in text:assert 'cuisine: Indian' not in body


@pytest.mark.parametrize('text,intent,complexity',[
    ('Plan a romantic three-day trip to Paris','plan','high'),
    ('Compare hotels and explain the tradeoffs','compare','medium'),
    ('Book that hotel now','request_booking','low')])
async def test_reasoning_and_transaction_work_escalates_before_tool_execution(database,users,text,intent,complexity):
    user=users[0]['id'];sid=database.new_session(user);context=context_for(database,user,sid,text,intent=intent,complexity=complexity)
    caller=AsyncMock();run=new_run(database,user,sid)
    assert await Gatekeeper(SimpleNamespace(db=database),caller).run(user,sid,run,context) is None
    caller.assert_not_awaited();assert context['system1_gate']['route']=='system2'


async def test_ordinal_without_resolved_entity_requires_interpretation_before_another_lookup(database,users,local_tools):
    user=users[0]['id'];sid=database.new_session(user)
    async def call(name,args):return await local_tools.call(name,args,user)
    gate=Gatekeeper(SimpleNamespace(db=database),call)
    context=context_for(database,user,sid,'Show hotels in New York',entities=[('city','New York')])
    await gate.run(user,sid,new_run(database,user,sid),context)
    context=context_for(database,user,sid,'More details on the first hotel',intent='research',dialogue='follow_up',action='planning_or_reasoning')
    body=await gate.run(user,sid,new_run(database,user,sid),context)
    assert body is None and context['system1_gate']['route']=='system2'


async def test_chat_service_checkpoints_simple_turn_without_calling_model(database,users,local_tools,monkeypatch):
    from dining_test_helpers import agent_service,submit_agent
    from test_turn_analysis import prediction
    from unittest.mock import Mock
    from langchain_core.messages import AIMessage
    service=agent_service(database,[AIMessage(content='Must not invoke DeepAgent')])
    async def analyze(user,sid,mid):
        row=database.one('SELECT content FROM messages WHERE id=?',(mid,));text=row['content'];value='Phoenix';start=text.index(value)
        p=model_prediction(mid,text,action='dining_search_venues',topics=['Dining'],entities=[('city',value)])
        analysis={'accepted':True,'status':'completed','backend':'gliner','requested_mode':'auto','prediction':p.model_dump()}
        analysis['tool_task']=contract(analysis,mid)
        return analysis
    service.analyzer.analyze=AsyncMock(side_effect=analyze)
    service.engine.graph=Mock(wraps=service.engine.graph)
    async def call(runtime,user,name,args,approval=None):return await local_tools.call(name,args,user)
    monkeypatch.setattr('availability.discovery.call_unified',call)
    try:
        user=users[0]['id'];sid=database.new_session(user)
        result=await submit_agent(service,user,sid,'Show dining venues in Phoenix')
        service.engine.graph.assert_called_once()
        assert service.engine.model.seen==[]
        from personal_agent.thread_ids import main_thread_id
        checkpoint=await service.engine.saver.aget_tuple({'configurable':{'thread_id':main_thread_id(user,sid)}})
        assert checkpoint and 'aster_turn' in checkpoint.checkpoint['channel_versions']
        assert 'Local demonstration' in result['reply']
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='system1_execution'",(result['run_id'],))
        assert database.one("SELECT id FROM messages WHERE session_id=? AND role='assistant'",(sid,))
    finally:await service.close();await service.engine.client.close()


async def test_dining_entity_followup_retains_task_details_without_borrowing_entity_memory(database,users,local_tools):
    user=users[0]['id'];sid=database.new_session(user)
    async def call(name,args):return await local_tools.call(name,args,user)
    gate=Gatekeeper(SimpleNamespace(db=database),call)
    first=context_for(database,user,sid,'Show dining venues in New York for 2 people tonight',topic='Dining',entities=[('city','New York'),('party_size','2 people'),('date','tonight')])
    first['active_context']['topic']='Dining'
    await gate.run(user,sid,new_run(database,user,sid),first)
    second=context_for(database,user,sid,'More details about Semma',topic='Dining',intent='research',dialogue='follow_up',entities=[('restaurant','Semma')],action='dining_get_venue')
    second['active_context'].update(context_id='C2',topic='Dining')
    assert 'Semma' in await gate.run(user,sid,new_run(database,user,sid),second)
    third=context_for(database,user,sid,'Show availability at 7pm tonight',topic='Dining',intent='check_availability',dialogue='follow_up',entities=[('time','7pm'),('date','tonight')],action='dining_check_availability')
    third['active_context'].update(context_id='C2',topic='Dining')
    body=await gate.run(user,sid,new_run(database,user,sid),third)
    assert '19:00' in body and 'Semma' in body
    assert third['system1_gate']['parameters']['location']=='New York'
    assert third['system1_gate']['parameters']['party_size']==2
    assert third['shared_memory']['notes']==[]
