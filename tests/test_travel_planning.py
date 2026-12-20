import json
import time
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from availability.contracts import Task, WatchRequest, criteria
from availability.subagent import Agent
from personal_agent.agent import Engine, ResearchDecision
from personal_agent.db import Database
from personal_agent.memory import Memory
from personal_agent.service import Service
from personal_agent.travel_planning import DraftUpdate, TravelPlans, planning_disclosure, displayed_travel_window, DEFAULTS


def test_itinerary_disclosure_omits_defaults_and_keeps_supplied_dates():
    result=planning_disclosure({'assumptions':DEFAULTS},
        {'departure_date':'2027-01-19','return_date':'2027-01-25'},
        {'start':'2027-01-19','end':'2027-01-25'})
    assert 'Planning defaults' not in result
    assert 'economy cabin' not in result and '4-star' not in result
    assert '**Proposed travel dates:** Jan 19, 2027 → Jan 25, 2027.' in result


def test_disclosure_does_not_call_explicit_choices_defaults():
    result=planning_disclosure({'assumptions':DEFAULTS},{},
        {'start':'2027-01-19','end':'2027-01-25'},
        '2 travelers, 1 room, business class, 5 star hotels, January 19–25, 2027')
    assert 'Planning defaults' not in result
    assert 'economy' not in result and '4-star' not in result
    assert '**Travel dates:** Jan 19, 2027 → Jan 25, 2027.' in result


def test_exploration_disclosure_keeps_dates_unselected_or_proposed():
    draft={'assumptions':DEFAULTS}
    assert 'travel dates' not in planning_disclosure(draft,{}).lower()
    draft['windows']=[{'start_date':'2027-02-01','end_date':'2027-02-07'}]
    result=planning_disclosure(draft,{})
    assert 'travel dates' not in result.lower()


def test_discovery_omits_logistics_defaults_but_keeps_researched_dates():
    draft={'assumptions':DEFAULTS}
    assert planning_disclosure(draft,{},discovery=True)==''
    result=planning_disclosure(draft,{}, {'start':'2027-02-01','end':'2027-02-07'},discovery=True)
    assert 'Proposed travel dates' in result and 'Feb 01, 2027' in result
    assert 'Planning defaults' not in result and 'economy' not in result
    assert planning_disclosure(draft,{})==''


def test_confirmed_dates_override_stale_assumption_labels_without_active_trip():
    draft={'confirmed':{'start_date':{'value':'2027-02-01'},'end_date':{'value':'2027-02-07'}}}
    result=planning_disclosure(draft,{'departure_date':'2027-01-19','return_date':'2027-01-25'})
    assert '**Travel dates:** Feb 01, 2027 → Feb 07, 2027.' in result
    assert 'Proposed' not in result and 'Jan 19' not in result


@pytest.mark.parametrize('evidence,proposed',[
    ('Go with the first option.',False),('Yes, use those dates.',False),('Choose the best dates for me.',True),
])
def test_selected_window_distinguishes_acceptance_from_delegated_choice(evidence,proposed):
    draft={'assumptions':{'departure_date':'2027-02-01','return_date':'2027-02-07'},
        'selected':{'window_label':'best_overall_fit','evidence':evidence},
        'windows':[{'label':'best_overall_fit','start_date':'2027-02-01','end_date':'2027-02-07'}]}
    result=planning_disclosure(draft,{})
    assert ('**Proposed travel dates:**' in result)==proposed
    assert 'Feb 01, 2027 → Feb 07, 2027' in result


def test_confirmed_departure_with_assumed_return_stays_provisional():
    result=planning_disclosure({'confirmed':{'start_date':{'value':'2027-02-01'}}},
        {'departure_date':'2027-02-01','return_date':'2027-02-07'})
    assert '**Proposed travel dates:** Feb 01, 2027 → Feb 07, 2027.' in result


def test_date_heading_uses_displayed_inventory_instead_of_older_candidates():
    draft={'assumptions':{'departure_date':'2027-01-19','return_date':'2027-01-25'},
        'windows':[{'start_date':'2027-01-19','end_date':'2027-01-25'}]}
    results=[{'results':[
        {'domain':'flights','status':'completed','criteria':{'destination':'Aruba','departure_date':'2027-02-07','return_date':'2027-02-14'}},
        {'domain':'hotels','status':'completed','criteria':{'destination':'Aruba','check_in':'2027-02-08','check_out':'2027-02-14'}},
    ]}]
    window=displayed_travel_window(results)
    result=planning_disclosure(draft,{},window)
    assert '**Proposed travel dates:** Feb 07, 2027 → Feb 14, 2027.' in result
    assert 'Jan 19' not in result
    confirmed=planning_disclosure(draft,{},window,'Use February 7–14, 2027.')
    assert '**Travel dates:** Feb 07, 2027 → Feb 14, 2027.' in confirmed
    assert 'Proposed' not in confirmed


def test_multiple_checked_windows_do_not_get_one_misleading_date_heading():
    results=[{'results':[{'domain':'hotels','status':'completed','criteria':{
        'destination':'Aruba','check_in':start,'check_out':end}} for start,end in [
        ('2027-01-19','2027-01-25'),('2027-02-07','2027-02-14')]]}]
    result=planning_disclosure({'assumptions':DEFAULTS},{},displayed_travel_window(results))
    assert 'travel dates' not in result.lower()
    results[0]['results'].append({'domain':'flights','status':'completed','criteria':{
        'destination':'Aruba','departure_date':'2027-02-07','return_date':'2027-02-14'}})
    assert displayed_travel_window(results)=={'multiple_windows':True}
from conftest import SummaryModel, StubBrowsers
from test_agent import ScriptedModel, ScriptedBrowser, wait_service
from test_availability import H, F, service_for

TODAY = date(2090, 1, 1)
URL = 'https://visitportugal.com/plan'
SOURCES = [{'url': URL, 'title': 'Portugal travel guide'}]


def call(name, args, ident):
    return AIMessage(content='', tool_calls=[{'name': name, 'args': args, 'id': ident, 'type': 'tool_call'}])


def seed(database, users, text='I have two weeks, warm weather and good food; choose something.'):
    user = users[0]['id']; session = database.new_session(user)
    mid = database.message(user, session, 'user', text)
    plans = TravelPlans(database)
    plans.activate(user, session, mid)
    return plans, user, session, mid


def destination(name='Portugal'):
    return {'name': name, 'reason': 'Food and a relaxed pace', 'tradeoff': 'Cooler evenings', 'source_urls': [URL]}


def confirmed(field, value, mid, evidence):
    return {'field': field, 'value': value, 'source_message_id': mid, 'evidence': evidence}


def test_draft_survives_restart_is_scoped_and_does_not_promote_assumptions(database, users):
    plans, user, session, mid = seed(database, users)
    patch = DraftUpdate(confirmed=[confirmed('duration_days', 14, mid, 'two weeks')], destinations=[destination()])
    draft = plans.update(user, session, mid, patch, SOURCES, TODAY)
    assert draft['assumptions'] == {}
    assert draft['confirmed']['duration_days']['value'] == 14
    reloaded = TravelPlans(Database(database.path)).load(user, session)
    assert reloaded == draft
    assert plans.load(user, database.new_session(user)) is None
    with pytest.raises(LookupError):
        plans.load(users[1]['id'], session)
    assert database.facts(user, inspect=True) == []


def test_source_resolution_uses_unique_same_chat_user_quotes(database,users):
    plans,user,sid,mid=seed(database,users,'full Dubai itinerary.')
    patch=DraftUpdate(confirmed=[confirmed('destination','Dubai',-1,'Dubai')])
    repaired=plans.resolve_sources(user,sid,patch)
    assert repaired.confirmed[0].source_message_id==mid
    assert patch.confirmed[0].source_message_id==-1
    assert plans.update(user,sid,mid,repaired,[],TODAY)['confirmed']['destination']['value']=='Dubai'


def test_quote_wrapping_and_derived_hotel_duration_need_no_model_retry(database,users):
    plans,user,sid,mid=seed(database,users,'New York 5-star hotels for 2 people, check in 2090-12-21 and checkout 2090-12-30')
    patch=DraftUpdate(confirmed=[confirmed('destination','New York',mid,'"New York"'),
        confirmed('hotel_quality',5,mid,'“5-star”'),confirmed('travelers',2,mid,'"for 2 people"'),
        confirmed('start_date','2090-12-21',mid,'"check in 2090-12-21"'),
        confirmed('end_date','2090-12-30',mid,'"checkout 2090-12-30"'),
        confirmed('duration_days',9,mid,'Check-in and checkout imply a 9-night stay.')])
    repaired=plans.resolve_sources(user,sid,patch)
    draft=plans.update(user,sid,mid,repaired,[],TODAY)
    assert draft['confirmed']['travelers']['value']==2
    assert draft['confirmed']['hotel_quality']['value']==5
    assert 'duration_days' not in draft['confirmed']
    invalid=DraftUpdate(confirmed=[confirmed('travelers',4,mid,'"for 2 people"')])
    with pytest.raises(ValueError):plans.update(user,sid,mid,plans.resolve_sources(user,sid,invalid),[],TODAY)


def test_supported_fields_survive_an_unsupported_unknown_budget(database,users):
    plans,user,sid,mid=seed(database,users,'Show New York hotels for 2 people')
    patch=DraftUpdate(confirmed=[confirmed('destination','New York',mid,'New York'),
        confirmed('travelers',2,mid,'2 people'),confirmed('budget','0',mid,'No budget was specified.')])
    supported,omitted=plans.supported_update(user,sid,plans.resolve_sources(user,sid,patch))
    draft=plans.update(user,sid,mid,supported,[],TODAY)
    assert set(draft['confirmed'])=={'destination','travelers'}
    assert [i['field'] for i in omitted]==['budget']
    invalid=DraftUpdate(confirmed=[confirmed('travelers',4,mid,'2 people')])
    supported,omitted=plans.supported_update(user,sid,invalid)
    with pytest.raises(ValueError):plans.update(user,sid,mid,supported,[],TODAY)


def test_a_window_repeating_confirmed_dates_never_requires_a_duration_retry(database,users):
    plans,user,sid,mid=seed(database,users,'Hotels check in 2090-12-21 and checkout 2090-12-30')
    patch=DraftUpdate(confirmed=[confirmed('start_date','2090-12-21',mid,'check in 2090-12-21'),
        confirmed('end_date','2090-12-30',mid,'checkout 2090-12-30')],windows=[
        {'start_date':'2090-12-21','end_date':'2090-12-30','label':'best_overall_fit','reason':'User supplied dates','source_urls':[URL]}])
    supported,omitted=plans.supported_update(user,sid,patch)
    draft=plans.update(user,sid,mid,supported,SOURCES,TODAY)
    assert not draft['windows'] and 'duration_days' not in draft['confirmed']
    assert draft['confirmed']['start_date']['value']=='2090-12-21'
    assert omitted[0]['field']=='windows'


def test_source_resolution_does_not_accept_foreign_assistant_or_ambiguous_evidence(database,users):
    plans,user,sid,mid=seed(database,users,'Show travel ideas.')
    database.message(user,sid,'assistant','Dubai')
    other=database.new_session(users[1]['id'])
    foreign=database.message(users[1]['id'],other,'user','Dubai')
    patch=DraftUpdate(confirmed=[confirmed('destination','Dubai',foreign,'Dubai')])
    assert plans.resolve_sources(user,sid,patch).confirmed[0].source_message_id==foreign
    with pytest.raises(ValueError):plans.update(user,sid,mid,plans.resolve_sources(user,sid,patch),[],TODAY)
    database.message(user,sid,'user','Dubai')
    database.message(user,sid,'user','Dubai later')
    assert plans.resolve_sources(user,sid,patch).confirmed[0].source_message_id==foreign


def test_draft_corrections_win_and_clear_stale_windows(database, users):
    plans, user, session, mid = seed(database, users, 'Portugal, two weeks.')
    windows = [{'start_date': '2090-05-01', 'end_date': '2090-05-14', 'label': 'best_overall_fit',
                'reason': 'Spring visit', 'source_urls': [URL]}]
    plans.update(user, session, mid, DraftUpdate(confirmed=[confirmed('duration_days', 14, mid, 'two weeks')],
                 destinations=[destination()], windows=windows), SOURCES, TODAY)
    correction = database.message(user, session, 'user', 'Actually, seven days in Japan.')
    draft = plans.update(user, session, correction, DraftUpdate(confirmed=[
        confirmed('duration_days', 7, correction, 'seven days'), confirmed('destination', 'Japan', correction, 'Japan')]), SOURCES, TODAY)
    assert not draft['destinations'] and not draft['windows'] and not draft['selected']
    draft = plans.update(user, session, correction, DraftUpdate(confirmed=[confirmed('duration_days', 14, mid, 'two weeks')]), SOURCES, TODAY)
    assert draft['confirmed']['duration_days']['value'] == 7


@pytest.mark.parametrize('invalid', ['foreign_source', 'assistant_source', 'false_quote', 'assumption_as_confirmed', 'no_selection', 'unknown_candidate', 'unverified_url', 'false_completion'])
def test_draft_rejects_ungrounded_data_atomically(database, users, invalid):
    plans, user, session, mid = seed(database, users, 'Show travel ideas.')
    before = plans.load(user, session)
    other_session = database.new_session(users[1]['id'])
    foreign = database.message(users[1]['id'], other_session, 'user', 'business')
    assistant = database.message(user, session, 'assistant', 'business')
    update = {
        'foreign_source': {'confirmed': [confirmed('cabin', 'business', foreign, 'business')]},
        'assistant_source': {'confirmed': [confirmed('cabin', 'business', assistant, 'business')]},
        'false_quote': {'confirmed': [confirmed('cabin', 'business', mid, 'I fly business')]},
        'assumption_as_confirmed': {'confirmed': [confirmed('cabin', 'economy', mid, 'travel ideas')]},
        'no_selection': {'destinations': [destination()], 'selected': {'destination': 'Portugal', 'source_message_id': mid, 'evidence': 'travel ideas'}},
        'unknown_candidate': {'selected': {'destination': 'Japan', 'source_message_id': mid, 'evidence': 'travel ideas'}},
        'unverified_url': {'destinations': [{**destination(), 'source_urls': ['https://invented.example/']}]},
        'false_completion': {'preparation': [{'category': 'forms', 'title': 'Submit visa application', 'status': 'completed'}]},
    }[invalid]
    with pytest.raises(ValueError):
        plans.update(user, session, mid, DraftUpdate.model_validate(update), SOURCES, TODAY)
    assert plans.load(user, session) == before


def test_context_clear_and_forgotten_evidence_hide_old_draft(database, users):
    plans, user, session, mid = seed(database, users)
    database.execute('UPDATE sessions SET context_floor=? WHERE id=?', (mid, session))
    assert plans.load(user, session) is None
    new = database.message(user, session, 'user', 'Start another trip.')
    assert plans.activate(user, session, new)['created_message_id'] == new
    database.execute("INSERT INTO context_exclusions(message_id,reason) VALUES(?,'forgotten')", (new,))
    assert plans.load(user, session) is None


@pytest.mark.parametrize('start,end,label', [
    ('2089-12-01', '2089-12-07', 'best_overall_fit'),
    ('2090-05-01', '2090-05-15', 'best_overall_fit'),
    ('2091-05-01', '2091-05-06', 'seasonal_fit'),
])
def test_windows_enforce_future_horizon_and_equal_duration(database, users, start, end, label):
    plans, user, session, mid = seed(database, users)
    with pytest.raises(ValueError):
        plans.update(user, session, mid, DraftUpdate(windows=[{'start_date': start, 'end_date': end,
            'label': label, 'reason': 'Season', 'source_urls': [URL]}]), SOURCES, TODAY)


def test_choose_and_flexible_windows_remain_provisional(database, users):
    plans,user,session,mid=seed(database,users,'Choose Portugal for a week.')
    patch=DraftUpdate(confirmed=[confirmed('duration_days',7,mid,'a week')],destinations=[destination()])
    plans.update(user,session,mid,patch,SOURCES,TODAY)
    draft=plans.update(user,session,mid,DraftUpdate(windows=[{'start_date':'2090-05-01','end_date':'2090-05-07','label':'best_overall_fit','reason':'Spring','source_urls':[URL]}]),SOURCES,TODAY)
    assert 'window_label' not in draft['selected'] and 'start_date' not in draft['confirmed']
    assert plans.propose_window(user,session,mid,'Portugal',TODAY) is None


async def run_planning(database, users, intent, user_text, responses, **decision_flags):
    from model_analysis_helpers import model_prediction
    if intent in {'explore','compare'}:
        for response in responses:
            for tool_call in response.tool_calls:
                if tool_call['name'] in {'delegate_travel','delegate_dining'}:
                    for query in tool_call['args']['queries']:
                        query.update(research_only=True,research_goal=user_text)
    model = ScriptedModel(responses=responses)
    if intent!='none':
        model.analysis_factory=lambda current:model_prediction(current['id'],current['content'],
            action='planning_or_reasoning',topics=['Travel'],intents=['compare' if intent=='compare' else 'plan'],complexity='high')
    router_call = AsyncMock(return_value=ResearchDecision(requires_research=intent not in {'none','execute'}, travel_intent=intent, **decision_flags))
    router = SimpleNamespace(with_structured_output=lambda *a, **k: SimpleNamespace(ainvoke=router_call))
    found = SimpleNamespace(output_text='Portugal, Japan and Costa Rica are candidates; dates/prices need research.',
        output=[SimpleNamespace(type='message', content=[SimpleNamespace(annotations=[SimpleNamespace(type='url_citation', **s) for s in SOURCES])])])
    engine = Engine(database, StubBrowsers(), InMemorySaver(), 'sk-test', model=model, research_model=router,
        client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=found))))
    service = Service(database, engine); service.memory = Memory(database, SummaryModel())
    if intent in {'explore','compare'}:
        async def delegate(user,run,queries,*args,**kwargs):
            assert all(q['research_only'] for q in queries)
            result={'results':[{**q,'status':'researched'} for q in queries],
                'research':[{'status':'completed','answer':found.output_text,'sources':SOURCES,'candidates':[]}],
                'response_sections':[{'kind':'domain_research','title':'Travel options','body':found.output_text,'sources':SOURCES}]}
            database.event(run,'sources',SOURCES);database.event(run,'availability_result',result)
            return result
        service.availability.delegate=delegate
    uid = users[0]['id']; sid = database.new_session(uid)
    run = (await service.submit(uid, sid, user_text))['run_id']
    await wait_service(service, run)
    return service, model, router_call, uid, sid, run


@pytest.mark.parametrize('itinerary',[False,True])
@pytest.mark.parametrize('bad_source_id',[False,True])
@pytest.mark.parametrize('initial_intent',['check_availability','none','inferred_dates'])
async def test_undated_trip_clarifies_without_inventing_or_checking_dates(database,users,monkeypatch,itinerary,bad_source_id,initial_intent):
    monkeypatch.setattr('personal_agent.agent.clock_context',lambda:{'date':TODAY.isoformat()})
    flags={'trip_start':'2090-02-01','trip_end':'2090-02-07'} if initial_intent=='inferred_dates' else {}
    service,model,router,user,sid,run=await run_planning(database,users,'check_availability' if initial_intent=='inferred_dates' else initial_intent,
        'Plan a trip to Portugal from Phoenix'+(' with an itinerary' if itinerary else ''),
        [AIMessage(content='What dates and trip length would you like? Please also share your traveler count and any hotel or budget preferences.')],
        trip_destination='Portugal',travel_availability=True,trip_itinerary=itinerary,**flags)
    try:
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        assert not service.availability.store.rows('SELECT * FROM tasks')
        assert not (TravelPlans(database).load(user,sid) or {}).get('windows',[])
        assert not any(c and c.get('function',{}).get('name')=='delegate_travel' for c in model.choices)
        reply=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant'",(sid,))[-1]['content']
        assert 'dates' in reply and 'What' in reply and 'economy' not in reply
    finally:await service.close()


def test_proposed_window_survives_restart_and_explicit_correction_clears_it(database,users):
    plans,user,sid,mid=seed(database,users,'Choose Portugal for a week.')
    plans.update(user,sid,mid,DraftUpdate(confirmed=[confirmed('duration_days',7,mid,'a week')],windows=[{'start_date':'2090-05-01','end_date':'2090-05-07','label':'best_overall_fit','reason':'Seasonal fit','source_urls':[URL]}]),SOURCES,TODAY)
    assert plans.propose_window(user,sid,mid,'Portugal',TODAY) is None
    draft=TravelPlans(Database(database.path)).load(user,sid)
    assert len(draft['windows'])==1 and not draft['assumptions']
    correction=database.message(user,sid,'user','Actually start on 2090-06-01.')
    draft=plans.update(user,sid,correction,DraftUpdate(confirmed=[confirmed('start_date','2090-06-01',correction,'2090-06-01')]),[],TODAY)
    assert not draft['windows'] and not draft['assumptions']


@pytest.mark.parametrize('intent,text', [('explore', 'Somewhere warm with good food for two weeks. Just choose.'),
                                       ('explore', 'I need to travel to a place that is warm with blue skies'),
                                       ('compare', 'I can take two weeks off; show options for Japan without exact dates.')])
async def test_loose_requests_research_before_questions_without_availability(database, users, intent, text):
    replies = [call('delegate_travel', {'queries':[{'domain':'hotels','criteria':{}}]}, 'research'),
               call('update_travel_plan', {'update': {'destinations': [destination()]}}, 'save'),
               AIMessage(content='My pick is [Portugal](https://visitportugal.com/plan) for its spring sunshine; evenings can be cool. Which month would you like to travel?')]
    service, model, router, uid, sid, run = await run_planning(database, users, intent, text, replies,
        trip_itinerary=True, travel_availability=True, dining_availability=True)
    try:
        assert database.one('SELECT status FROM runs WHERE id=?', (run,))['status'] == 'completed'
        assert model.choices[0] is None
        assert 'task' in model.offered and 'delegate_travel' not in model.offered
        engine_search=service.engine.client.responses.create
        engine_search.assert_not_called()
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(run,))
        answer=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant'",(sid,))[-1]['content']
        assert 'Planning defaults' not in answer and '7 days' not in answer
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='trip_plan'",(run,))
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='illustration'",(run,))
        assert 'task' in model.offered and 'web_search' not in model.offered
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='trip_requested'", (run,))
        draft = TravelPlans(database).load(uid, sid)
        assert draft['destinations'][0]['name'] == 'Portugal' and not draft['confirmed']
        from test_agent import scoped_model_context
        assert scoped_model_context(model.seen[-1])['travel_draft']['destinations'][0]['name']=='Portugal'
        router.assert_not_awaited()
        first_options=database.one("SELECT payload FROM events WHERE run_id=? AND kind='harness_turn_audit' ORDER BY id DESC LIMIT 1",(run,))
        started=database.one('SELECT created FROM runs WHERE id=?',(run,))['created']
        assert first_options
        calls=json.loads(first_options['payload'])['tool_calls']
        assert calls and calls[0]['finished_at']>=started
        assert '[Portugal]' in answer and 'Which month' in answer
        assert not service.availability.store.rows('SELECT * FROM subscriptions')
    finally:await service.close()


async def test_unrelated_turn_does_not_expose_update_tool_or_resume_draft(database, users):
    service, model, router, uid, sid, run = await run_planning(database, users, 'none', 'What is 2+2?', [AIMessage(content='4')])
    try:
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_draft_updated'",(run,))
        assert TravelPlans(database).load(uid, sid) is None
        assert database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant'", (sid,))[-1]['content']=='4'
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'", (run,))
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_discovery_skill'",(run,))
    finally:await service.close()


async def test_exhausted_date_grounding_reports_planning_failure_instead_of_dining_failure(database,users):
    bad={'confirmed':[{'field':'origin','value':'invented','source_message_id':-1,'evidence':'invented'}]}
    replies=[call('web_search',{'query':'Dubai January season','official_domains':['visitportugal.com']},'season')]
    replies += [call('update_travel_plan',{'update':bad},'bad-'+str(i)) for i in range(3)]
    replies += [AIMessage(content='I could not establish the travel dates.')]
    service,model,router,user,sid,run=await run_planning(database,users,'check_availability','full Dubai itinerary.',replies,
        trip_destination='Dubai',trip_itinerary=True,travel_availability=True,dining_availability=True)
    try:
        answer=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant'",(sid,))[-1]['content']
        assert 'travel dates' in answer.lower() and 'invented' not in answer
        assert "I couldn't check dining availability" not in answer
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(run,))
    finally:await service.close()


async def test_prepare_reuses_research_and_saves_checklist_without_execution(database, users):
    replies = [call('web_search', {'query': 'Portugal travel preparation', 'official_domains': ['visitportugal.com']}, 'research'),
               call('update_travel_plan', {'update': {'preparation': [{'category': 'gear', 'title': 'Check existing walking shoes'},
                    {'category': 'documents', 'title': 'Check official entry requirements'}]}}, 'save'),
               AIMessage(content='Start with your existing walking shoes and check official entry requirements; I have not submitted anything.')]
    service, model, router, uid, sid, run = await run_planning(database, users, 'prepare', 'Help prepare for Portugal.', replies)
    try:
        assert len(TravelPlans(database).load(uid, sid)['preparation']) == 2
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind IN ('availability_pending','trip_plan')",(run,))
        assert not service.availability.store.rows('SELECT * FROM monitors')
    finally:await service.close()


async def test_compare_without_origin_does_not_turn_into_required_inventory_questions(database,users):
    replies=[call('delegate_travel',{'queries':[{'domain':'flights','criteria':{'destination':'Portugal'}}]},'research'),
             call('update_travel_plan',{'update':{'destinations':[destination()]}},'draft'),
             AIMessage(content='[Portugal](https://visitportugal.com/plan) remains my pick. Spring and autumn are candidate seasons; flight prices need a departure airport. Where would you leave from?')]
    service,model,router,user,sid,run=await run_planning(database,users,'compare','Portugal sounds good, but I do not know when.',replies)
    try:
        messages=[m.content for m in model.seen[-1] if m.type=='tool']
        assert any('researched' in content for content in messages)
        assert not service.availability.store.rows('SELECT * FROM subscriptions')
        reply=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant'",(sid,))[-1]['content']
        assert 'Portugal' in reply and 'Please provide' not in reply
    finally:await service.close()


async def test_observe_only_cannot_create_any_watch_schedule_or_workflow(database, users):
    service = service_for(database, [AIMessage(content='Hi')]); gateway = service.availability
    user = users[0]['id']; sid = database.new_session(user)
    mid = database.message(user, sid, 'user', 'Compare Fifth Avenue hotel options in New York.')
    run = 'observe-only-request'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)", (run, user, sid, time.time()))
    database.event(run, 'travel_intent', {'intent': 'compare'})
    gateway.check = AsyncMock(return_value={'results': [{'domain': 'hotels', 'criteria': H, 'status': 'completed',
        'available': False, 'query_id': 'av-unavailable'}], 'research': []})
    gateway.parent = AsyncMock(side_effect=AssertionError('No Temporal workflows'))
    gateway.create_monitor = AsyncMock(side_effect=AssertionError('No Temporal schedules'))
    try:
        result = await gateway.delegate(user, run, [{'domain': 'hotels', 'criteria': H}], 'travel')
        assert result['watch_policy'] == 'observe_only'
        assert gateway.check.call_args.args[0].watch_policy == 'observe_only'
        gateway.parent.assert_not_awaited(); gateway.create_monitor.assert_not_awaited()
        for table in ['subscriptions', 'monitors', 'delivery', 'changes']:
            assert not gateway.store.rows('SELECT * FROM '+table)
        assert not database.rows('SELECT * FROM dining_watches')
        with pytest.raises(ValueError):
            await gateway.delegate(user, run, [{'domain': 'hotels', 'criteria': H}], 'travel', monitor=True)
        task = Task(request_id='observe-task', user_id=user, session_id=sid, source_message_id=mid,
            queries=[{'domain': 'hotels', 'criteria': H}], watch_policy='observe_only')
        gateway.store.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)', (task.request_id, user, sid, 'travel', task.model_dump_json(), json.dumps(result), time.time()))
        assert gateway.pending(user, sid) == [] and gateway.recent(user, sid) == []
        agent = Agent('travel', database.path.parent, ScriptedModel(responses=[AIMessage(content='Hi')]), InMemorySaver())
        with pytest.raises(ValueError):
            await agent.watch(WatchRequest(request_id=task.request_id, user_id=user, parent_workflow_id='av-main-test'))
    finally:await service.close();await service.engine.client.close()


def test_provider_boundary_requires_unknown_cabin_and_accepts_saved_preference(database, users):
    assert 'cabin' in criteria('flights', {})[1]
    # Gateway normalizes planning defaults before crossing the strict provider boundary.
    from availability.gateway import Gateway
    db = database; user = users[0]['id']; sid = db.new_session(user)
    db.message(user, sid, 'user', 'Check flights from JFK to Dubai on December 1, 2099.')
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('default-cabin',?,?,'running',?)", (user, sid, time.time()))
    gateway = Gateway(SimpleNamespace(db=db))
    query = gateway.envelope(user, 'default-cabin', [{'domain': 'flights', 'criteria': {k:v for k,v in F.items() if k!='cabin'}}], 'travel').queries[0]
    assert 'cabin' not in query.criteria
    assert {'cabin','passengers'}<=set(criteria('flights', query.criteria)[1])
    source=db.message(user,sid,'user','I always prefer business class for flights.')
    db.put_fact(user,'I always prefer business class for flights.',source,'preference.flight.cabin',evidence='I always prefer business class for flights.')
    db.message(user,sid,'user','Check flights from JFK to Dubai on December 1, 2099.')
    query=gateway.envelope(user,'default-cabin',[{'domain':'flights','criteria':{k:v for k,v in F.items() if k!='cabin'}}],'travel').queries[0]
    assert query.criteria['cabin']=='business'


def test_session_cabin_choice_wins_over_permanent_preference(database,users):
    plans,user,sid,mid=seed(database,users,'For this trip I want premium economy.')
    plans.update(user,sid,mid,DraftUpdate(confirmed=[confirmed('cabin','premium economy',mid,'premium economy')]),[],TODAY)
    database.put_fact(user,'I normally prefer business class.',mid,'preference.flight.cabin',evidence='I normally prefer business class.')
    database.message(user,sid,'user','Check flights from JFK to Dubai on December 1, 2099.')
    run='session-cabin-choice'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,user,sid,time.time()))
    database.event(run,'travel_intent',{'intent':'check_availability'})
    from availability.gateway import Gateway
    gateway=Gateway(SimpleNamespace(db=database))
    query=gateway.envelope(user,run,[{'domain':'flights','criteria':{k:v for k,v in F.items() if k!='cabin'}}],'travel').queries[0]
    assert query.criteria['cabin']=='premium economy'


def test_legacy_pending_flight_keeps_unknown_cabin_missing(database,users):
    from availability.gateway import Gateway
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','Check flights from Phoenix to Mexico.')
    gateway=Gateway(SimpleNamespace(db=database))
    raw={k:v for k,v in F.items() if k!='cabin'}
    task=Task(request_id='legacy-flight-request',user_id=user,session_id=sid,source_message_id=mid,queries=[{'domain':'flights','criteria':raw}])
    result={'results':[{'domain':'flights','criteria':raw,'status':'needs_input','missing_fields':['cabin']}]}
    gateway.store.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)',(task.request_id,user,sid,'travel',task.model_dump_json(),json.dumps(result),time.time()))
    for records in (gateway.pending(user,sid),gateway.recent(user,sid)):
        assert not records[0]['criteria'].get('cabin')
        assert records[0]['status']=='needs_input' and records[0]['missing_fields']==['cabin']
    assert json.loads(gateway.store.one('SELECT result FROM tasks')['result'])==result


async def test_trip_form_execution_keeps_browser_approval_without_dining_delegation(database,users):
    user=users[0]['id'];sid=database.new_session(user);browser=ScriptedBrowser()
    model=ScriptedModel(responses=[call('browser_task',{'task':'Fill the requested trip arrival form at https://example.com/arrival','official_domains':['example.com']},'form'),
        call('update_travel_plan',{'update':{'preparation':[{'category':'forms','title':'Arrival form','status':'requested'}]}},'draft'),
        AIMessage(content='The approved form action completed.')])
    route=AsyncMock(return_value=ResearchDecision(requires_research=False,travel_intent='execute',shopping_recommendations=True,shopping_browser_first=True))
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=route))
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router,browser_tasks=browser)
    service=Service(database,engine);service.memory=Memory(database,SummaryModel())
    try:
        run=(await service.submit(user,sid,'Fill my arrival form for this trip.'))['run_id'];await wait_service(service,run)
        paused=service.active(user)
        assert paused['status']=='approval' and not browser.completed
        assert 'Fill my arrival form for this trip.' in str(model.seen[0])
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(run,))
        assert not {'delegate_dining','delegate_travel'} & set(model.offered)
        await service.resume(user,run,'approve',paused['approval_id']);await wait_service(service,run)
        assert len(browser.completed)==1
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        assert not service.availability.store.rows('SELECT * FROM subscriptions')
    finally:await service.close();await engine.client.close()


async def test_empty_research_explains_gap_without_inventing_options(database, users):
    replies = [call('delegate_travel', {'queries':[{'domain':'hotels','criteria':{'destination':'Portugal'}}]}, 'search'),
               call('update_travel_plan', {'update': {}}, 'save'), AIMessage(content='I could not verify travel windows or prices.')]
    model=ScriptedModel(responses=replies)
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=ResearchDecision(requires_research=True,travel_intent='compare'))))
    create=AsyncMock(return_value=SimpleNamespace(output_text='No verified evidence.',output=[]))
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router,
                  client=SimpleNamespace(responses=SimpleNamespace(create=create)))
    service=Service(database,engine);service.memory=Memory(database,SummaryModel())
    async def failure(user,run,queries,*args,**kwargs):
        result={'results':[{**q,'status':'error','research_only':True} for q in queries],
            'response_sections':[{'kind':'domain_research','title':'Travel research',
                'message':"I couldn't verify travel windows or prices."}]}
        database.event(run,'availability_result',result);return result
    service.availability.delegate=AsyncMock(side_effect=failure)
    uid=users[0]['id'];sid=database.new_session(uid)
    try:
        run=(await service.submit(uid,sid,'Compare travel dates for Portugal.'))['run_id'];await wait_service(service,run)
        create.assert_not_called();service.availability.delegate.assert_awaited_once()
        assert not TravelPlans(database).load(uid, sid)['windows']
        assert database.one('SELECT status FROM runs WHERE id=?', (run,))['status'] == 'completed'
        reply=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant'",(sid,))[-1]['content']
        assert "couldn't verify" in reply and '$' not in reply
    finally:await service.close()


async def test_followup_resumes_saved_draft_after_unrelated_turn(database,users):
    first=[call('delegate_travel',{'queries':[{'domain':'hotels','criteria':{}}]},'search'),
           call('update_travel_plan',{'update':{'destinations':[destination()]}},'draft'),
           AIMessage(content='My pick is [Portugal](https://visitportugal.com/plan). Assuming economy and midrange hotels. What airport would you leave from?')]
    service,model,router,user,sid,run=await run_planning(database,users,'explore','Choose somewhere warm for a trip.',first)
    original=TravelPlans(database).load(user,sid)
    try:
        router.return_value=ResearchDecision(requires_research=False,travel_intent='none')
        model.responses=[AIMessage(content='4')];model.i=0;model.analysis_factory=None
        unrelated=(await service.submit(user,sid,'What is 2+2?'))['run_id'];await wait_service(service,unrelated)
        assert TravelPlans(database).load(user,sid)==original
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_draft_updated'",(unrelated,))
        next_mid=database.one('SELECT MAX(id) n FROM messages')['n']+1
        router.return_value=ResearchDecision(requires_research=True,travel_intent='compare')
        model.responses=[call('delegate_travel',{'queries':[{'domain':'hotels','criteria':{'destination':'Portugal'}}]},'seasons'),
                         call('update_travel_plan',{'update':{'selected':{'destination':'Portugal','source_message_id':next_mid,'evidence':'Portugal sounds good'}}},'select'),
                         AIMessage(content='Portugal is selected for planning; I will keep dates flexible. No booking has been made.')];model.i=0
        followup=(await service.submit(user,sid,'Portugal sounds good; dates are flexible.'))['run_id'];await wait_service(service,followup)
        draft=TravelPlans(database).load(user,sid)
        assert draft['selected']['destination']=='Portugal'
        assert draft['destinations']==original['destinations']
        from test_agent import scoped_model_context
        received=scoped_model_context(model.seen[-1])['travel_draft']
        router.assert_not_awaited()
        assert received['destinations'][0]['name']=='Portugal'
        assert not service.availability.store.rows('SELECT * FROM monitors')
    finally:await service.close()


async def test_concrete_check_overrides_model_observe_only_and_registers_watch(database, users):
    service = service_for(database, [AIMessage(content='Hi')])
    gateway = service.availability
    user = users[0]['id']; sid = database.new_session(user)
    database.message(user, sid, 'user', 'Check Fifth Avenue hotel in New York for two, December 1–3, 2099.')
    run = 'concrete-watch-policy'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)", (run,user,sid,time.time()))
    database.event(run, 'travel_intent', {'intent':'check_availability'})
    gateway.check = AsyncMock(return_value={'results':[{'domain':'hotels','criteria':H,
        'status':'completed','available':False,'query_id':'av-concrete-watch'}], 'research':[]})
    gateway.parent = AsyncMock(return_value='av-main-concrete')
    gateway.api = AsyncMock(return_value={'watch_ids':['av-concrete-watch']})
    try:
        result = await gateway.delegate(user,run,[{'domain':'hotels','criteria':H}],'travel',watch_policy='observe_only')
        assert result['watch_policy'] == 'normal'
        gateway.parent.assert_awaited_once()
        assert result['results'][0]['watch_registered'] is True
        assert gateway.api.call_args.args[1] == '/v1/watches'
        from availability.contracts import describe
        assert 'let you know' in describe(result['results'][0])
        assert 'let you know' not in describe({**result['results'][0], 'watch_registered':False})
    finally:
        await service.close()


@pytest.mark.parametrize('reply',['yes pls do','yes please','yeah','sure','sure, please do','go ahead','please proceed','check both','sounds good','OK','that would be great','please do that','do both','yes go ahead and check both','hotels only','no thanks','what about Japan?'])
async def test_accepted_flights_and_hotels_offer_preserves_both_domains(database,users,reply):
    from availability.followup import accepted_travel_offer
    service=service_for(database,[AIMessage(content='Hi')]);gateway=service.availability
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'user','Costa Rica December 1 to 3, 2099 for two travelers, one room, business class sounds good.')
    database.message(uid,sid,'assistant','I can check flights and hotels for the March window next.')
    mid=database.message(uid,sid,'user',reply)
    run='accepted-offer'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,uid,sid,time.time()))
    source=database.one('SELECT id,content FROM messages WHERE id=?',(mid,))
    try:
        expected=reply not in {'hotels only','no thanks','what about Japan?'}
        assert bool(accepted_travel_offer(database,uid,sid,source)) is expected
        task=gateway.envelope(uid,run,[{'domain':'hotels','criteria':{**H,'destination':'Costa Rica'},'research':True}],'travel')
        assert {q.domain for q in task.queries} == ({'hotels','flights'} if expected else {'hotels'})
        if expected:
            flight=next(q for q in task.queries if q.domain=='flights')
            assert flight.criteria['departure_date']==H['check_in']
            assert flight.criteria['return_date']==H['check_out']
            assert flight.criteria['cabin']=='business'
            assert not flight.criteria.get('origin')
    finally:await service.close()


async def test_affirmative_offer_checks_both_even_when_model_only_requests_hotels(database,users):
    service=service_for(database,[call('delegate_travel',{'queries':[{'domain':'hotels','criteria':H}]},'travel'),AIMessage(content='Here are your options.')])
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(
        ainvoke=AsyncMock(return_value=ResearchDecision(requires_research=False,travel_intent='none'))))
    captured=[]
    async def check(task):
        captured.append(task)
        return {'results':[{'domain':q.domain,'criteria':q.criteria,'query_id':q.query_id,
            **({'status':'needs_input','missing_fields':['origin']} if q.domain=='flights' else
               {'status':'completed','available':True,'options':[{'name':'The Fifth Avenue Hotel','room_type':'Deluxe room','check_in':q.criteria['check_in'],'check_out':q.criteria['check_out']}]})} for q in task.queries],'research':[]}
    service.availability.check=check
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'user','Costa Rica December 1 to 3, 2099 for two travelers, one room, business class.')
    database.message(uid,sid,'assistant','If you want, I can check flights and hotels for the March window next.')
    try:
        run=(await service.submit(uid,sid,'sure, please do'))['run_id']
        await wait_service(service,run)
        assert captured and {q.domain for q in captured[0].queries}=={'hotels','flights'}
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        reply=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id",(sid,))[-1]['content']
        assert 'Which city are you flying from?' in reply
        assert 'Deluxe room' in reply
    finally:await service.close();await service.engine.client.close()


@pytest.mark.parametrize('previous',[
    'Here are flights and hotels I checked yesterday.',
    'I can book flights and hotels for you.',
    'Would you like me to explain the weather?',
])
def test_affirmative_does_not_revive_an_old_or_unrelated_travel_offer(database,users,previous):
    from availability.followup import accepted_travel_offer
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'assistant',previous)
    mid=database.message(uid,sid,'user','yes please')
    source=database.one('SELECT id,content FROM messages WHERE id=?',(mid,))
    assert accepted_travel_offer(database,uid,sid,source)==set()
