import json
import time
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field
import pytest

from personal_agent.agent import Engine, ResearchDecision
from personal_agent.service import Service
from personal_agent.travel_planning import itinerary_details
from conftest import StubBrowsers
from test_agent import ScriptedModel


def test_known_destination_requires_dates_without_customer_defaults():
    details=itinerary_details('Plan a trip to Dubai',date(2026,11,22),allow_defaults=True)
    assert details is None # no inferred dates or seven-day trip
    assert itinerary_details('Plan a trip somewhere',date(2026,11,22),allow_defaults=True) is None
    assert itinerary_details('Plan a trip to Dubai, flexible dates',date(2026,11,22),allow_defaults=True) is None


class StrictToolModel(ScriptedModel):
    """Match the provider's rejection of a forced tool absent from its schema."""
    offered_history:list=Field(default_factory=list)
    def bind_tools(self, tools, **kwargs):
        self.offered_history.append({t.name for t in tools})
        choice=kwargs.get('tool_choice')
        if isinstance(choice,dict):
            assert choice['function']['name'] in {t.name for t in tools}
        return super().bind_tools(tools,**kwargs)


async def test_retry_researches_missing_attractions_and_loads_recovery_skill(database,users,monkeypatch,tmp_path):
    from test_trip_streaming import setup
    from availability.presentation import compose
    user,run,days=setup(database,users,tmp_path)
    assert compose(database,None,user,run,days[:1],complete=False)['status']=='in_progress'
    sid=database.one('SELECT session_id FROM runs WHERE id=?',(run,))['session_id']
    mid=database.message(user,sid,'user','ok try again')
    # There is no travel_dates_required marker on a retry with known dates.
    model=StrictToolModel(responses=[call('dining_travel_tool',{'name':'travel_search_activities','parameters':{'destination':'Dubai'}},'sights'),
        call('compose_trip',{'days':days},'compose'),AIMessage(content='Ready.')])
    route=AsyncMock(return_value=ResearchDecision(requires_research=False,trip_itinerary=True))
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=route))
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router)
    engine.availability=None
    async def sights(*args,**kwargs):
        return {'status':'completed','data_mode':'local_demo','records':[
            {'id':str(i),'name':name,'description':name+' is a local catalog activity.',
             'source_urls':['https://example.com/dubai']} for i,name in enumerate(['Waterfront','Gallery','Dubai Museum'])],
             'sources':[{'url':'https://example.com/dubai','title':'Dubai activities'}]}
    monkeypatch.setattr('availability.discovery.call_unified',sights)
    try:
        graph=engine.graph(user,run,{'session_id':sid,'current_user_message':{'id':mid,'content':'ok try again'}})
        await graph.ainvoke({'messages':[HumanMessage(content='Resume the known trip.')]},{'configurable':{'thread_id':run},'recursion_limit':80},context=engine.invocation(user, run, {'session_id': sid, 'current_user_message': {'id': mid, 'content': 'ok try again'}}))
        assert model.choices[0] is None
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='itinerary_recovery_skill'",(run,)) # progressive, not eagerly injected
        assert any('itinerary-recovery' in str(m.content) for m in model.seen[0])
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='trip_plan'",(run,))
    finally:await engine.client.close()


async def test_planning_limit_preserves_checked_options_and_days(database,users,tmp_path):
    from test_trip_streaming import setup
    from availability.presentation import compose
    from conftest import SummaryModel
    from personal_agent.memory import Memory
    user,run,days=setup(database,users,tmp_path)
    assert compose(database,None,user,run,days[:1],complete=False)['status']=='in_progress'
    database.event(run,'itinerary_requested',{})
    sid=database.one('SELECT session_id FROM runs WHERE id=?',(run,))['session_id']
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=ScriptedModel(responses=[AIMessage(content='Unused')]))
    service=Service(database,engine);service.memory=Memory(database,SummaryModel())
    try:
        await service.execute(user,sid,run,max_calls=0)
        answer=database.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(sid,))['content']
        assert 'incomplete' in answer and 'Hotel Alpha' in answer and 'British Airways' in answer and 'Day 1' in answer
        assert 'Please try again' not in answer
    finally:await service.close();await engine.client.close()


async def test_exhausted_attraction_search_stops_instead_of_repeating_web_tool(database,users,tmp_path):
    from test_trip_streaming import setup
    user,run,days=setup(database,users,tmp_path)
    sid=database.one('SELECT session_id FROM runs WHERE id=?',(run,))['session_id']
    mid=database.message(user,sid,'user','finish the day-by-day itinerary')
    database.event(run,'trip_gap',{'status':'needs_research','message':'Evening activities still need evidence.'})
    model=StrictToolModel(responses=[AIMessage(content='The checked options are available, but evening activity evidence is missing.')])
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=ResearchDecision(requires_research=False,trip_itinerary=True))))
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router)
    database.execute('INSERT INTO run_usage(run_id,searches) VALUES(?,3)',(run,))
    try:
        graph=engine.graph(user,run,{'session_id':sid,'current_user_message':{'id':mid,'content':'finish the day-by-day itinerary'}})
        await graph.ainvoke({'messages':[HumanMessage(content='Continue the known itinerary.')]},{'configurable':{'thread_id':run}},context=engine.invocation(user, run, {'session_id': sid, 'current_user_message': {'id': mid, 'content': 'finish the day-by-day itinerary'}}))
        assert len(model.seen)==1 # native planner can explain the gap without another tool call
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='planner_limit'",(run,))
    finally:await engine.client.close()


def call(name,args,ident):
    return AIMessage(content='',tool_calls=[{'name':name,'args':args,'id':ident,'type':'tool_call'}])


async def test_composer_can_enable_dining_after_router_filtered_it_out(database,users,monkeypatch):
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','Show a day-by-day trip to a beach destination.')
    run='itinerary-missing-dining'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,user,sid,time.time()))
    travel=[{'domain':'hotels','criteria':{'destination':'Beach City','check_in':'2099-01-01','check_out':'2099-01-07'}}]
    dining=[{'domain':'dining','criteria':{'location':'Beach City','date':'2099-01-01'}}]
    model=StrictToolModel(responses=[call('delegate_travel',{'queries':travel},'travel'),
        call('compose_trip',{'days':[]},'compose1'),call('delegate_dining',{'queries':dining},'dining'),
        call('compose_trip',{'days':[]},'compose2'),AIMessage(content='Combined itinerary completed.')])
    route=AsyncMock(return_value=ResearchDecision(requires_research=False,trip_itinerary=True,travel_availability=True,dining_availability=False))
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=route))
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router)
    service=Service(database,engine);roles=[];compositions=[]
    async def delegate(user,run,queries,role,*args,**kwargs):
        roles.append(role)
        response={'results':[{'domain':queries[0]['domain'],'criteria':queries[0]['criteria'],'status':'completed','available':True,'options':[]}]}
        database.event(run,'availability_result',response)
        return response
    def compose(*args,**kwargs):
        compositions.append(1)
        if len(compositions)==1:return {'status':'needs_checks','category':'dining','message':'Meals need checks.'}
        database.event(run,'trip_plan',{'days':[]})
        return {'status':'completed'}
    engine.availability.delegate=delegate
    monkeypatch.setattr('availability.presentation.compose',compose)
    context={'session_id':sid,'current_user_message':{'id':mid,'content':'Show a day-by-day trip to a beach destination.'}}
    try:
        graph=engine.graph(user,run,context)
        state=await graph.ainvoke({'messages':[HumanMessage(content=json.dumps(context))]},
            {'configurable':{'thread_id':'itinerary-filtered-dining'},'recursion_limit':80},context=engine.invocation(user, run, context))
        assert roles==['travel','dining'] and len(compositions)==2
        assert state['messages'][-1].content=='Combined itinerary completed.'
        forced=[c['function']['name'] for c in model.choices if isinstance(c,dict)]
        assert forced==[] # task selection belongs to the native planner, not forced routing
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='tool_routing_gap'",(run,))
    finally:await service.close();await engine.client.close()


@pytest.mark.parametrize('text,start,end,destination',[
    ('Plan a trip to Dubai from Phoenix, Dec 1st to Dec 10th, day by day.','2026-12-01','2026-12-10','Dubai'),
    ('Plan a trip to Tokyo January 19 to January 26, 2027, with an itinerary.','2027-01-19','2027-01-26','Tokyo'),
    ('Plan a trip to Paris Dec 28 to Jan 5, day-by-day.','2026-12-28','2027-01-05','Paris'),
    ('Plan a trip to Lisbon, 2099-03-01 to 2099-03-10.','2099-03-01','2099-03-10','Lisbon'),
])
def test_specific_itinerary_dates_and_destination_are_recovered(text,start,end,destination):
    details=itinerary_details(text,date(2026,11,22))
    assert details and details['start']==start and details['end']==end and details['destination']==destination


@pytest.mark.parametrize('text',[
    'Plan a trip somewhere warm; I do not know when.',
    'Plan a trip to Tokyo January 19 to January 26, with an itinerary.',
    'Plan a trip to Dubai; dates are flexible.',
    'Plan a trip to Dubai Dec 1 to Dec 10 as one option; compare date windows.',
])
def test_open_exploration_is_not_promoted_to_a_fixed_itinerary(text):
    assert itinerary_details(text,date(2026,11,22)) is None


async def test_fully_specified_itinerary_overrides_explore_and_delegates_before_research(database,users,monkeypatch):
    prompt=('Can you plan a trip to Dubai from Phoenix, 2 travelers, 1 room, Dec 1st to Dec 10th - '
            '20k budget, business class flights, 4 star hotels and great dining venues. '
            'Please show day by day dining and entertainment, with specific dining recommendations.')
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',prompt)
    run='specific-dubai-itinerary'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,user,sid,time.time()))
    travel=[{'domain':'hotels','criteria':{'destination':'Dubai','check_in':'2026-12-01','check_out':'2026-12-10','stars':4}}]
    dining=[{'domain':'dining','criteria':{'location':'Dubai','meal':'dinner'}}]
    model=StrictToolModel(responses=[AIMessage(content='',tool_calls=[
        {'name':'delegate_travel','args':{'queries':travel},'id':'travel','type':'tool_call'},
        {'name':'delegate_dining','args':{'queries':dining},'id':'dining','type':'tool_call'}]),
        call('dining_travel_tool',{'name':'travel_search_activities','parameters':{'destination':'Dubai'}},'sights'),
        call('compose_trip',{'days':[]},'compose'),call('update_travel_plan',{'update':{}},'draft'),
        AIMessage(content='The requested Dubai itinerary is ready.')])
    # Reproduce the exact classifier mistake observed in production.
    route=AsyncMock(return_value=ResearchDecision(requires_research=True,travel_intent='explore'))
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=route))
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router)
    service=Service(database,engine);order=[]
    async def delegate(user,run,queries,role,*args,**kwargs):
        order.append(role)
        result={'results':[{'domain':queries[0]['domain'],'criteria':queries[0]['criteria'],'status':'completed','available':True,'options':[]}]}
        database.event(run,'availability_result',result)
        return result
    async def sightseeing(*args,**kwargs):
        order.append('sightseeing')
        return {'status':'completed','records':[],'sources':[{'url':'https://visitdubai.com/','title':'Dubai'}]}
    def compose(*args,**kwargs):
        database.event(run,'trip_plan',{'days':[]})
        return {'status':'completed'}
    engine.availability.delegate=delegate
    monkeypatch.setattr('availability.discovery.call_unified',sightseeing)
    monkeypatch.setattr('availability.presentation.compose',compose)
    monkeypatch.setattr('personal_agent.agent.clock_context',lambda *a,**k:{'date':'2026-11-22','timezone':'America/Phoenix'})
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda *a,**k:{'date':'2026-11-22','timezone':'America/Phoenix'})
    monkeypatch.setattr('personal_agent.service.clock_context',lambda *a,**k:{'date':'2026-11-22','timezone':'America/Phoenix'})
    context={'session_id':sid,'current_user_message':{'id':mid,'content':prompt}}
    try:
        graph=engine.graph(user,run,context)
        state=await graph.ainvoke({'messages':[HumanMessage(content=json.dumps(context))]},
            {'configurable':{'thread_id':run},'recursion_limit':80},context=engine.invocation(user, run, context))
        assert set(order[:2])=={'travel','dining'} and order[2]=='sightseeing', (state['messages'][-1].content,context.get('travel_date_review'),context.get('system1_gate'))
        assert 'task' in model.offered_history[0] and not {'delegate_travel','delegate_dining'}&model.offered_history[0]
        assert model.choices[0] is None
        route.assert_not_awaited() # the redundant research router has been removed
        assert state['messages'][-1].content=='The requested Dubai itinerary is ready.'
    finally:await service.close();await engine.client.close()
