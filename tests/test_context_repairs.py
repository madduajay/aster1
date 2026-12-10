"""Regression cases for follow-up grounding and unrelated financial memory."""
import json
import pytest
from personal_agent.conversation_context import request_focus, visible_dialogue
from personal_agent.knowledge.spending import spending_task
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.travel_planning import TravelPlans, DraftUpdate
from personal_agent.recovery import RecoveryLedger
from test_transactions import ledger, seed_and_dream


def context(current='sure'):
    return {'current_user_message': {'id': 9, 'role': 'user', 'content': current}, 'recent_messages': [
        {'id': 1, 'role': 'user', 'content': 'What was my spending last month?'},
        {'id': 2, 'role': 'assistant', 'content': 'Would you like a breakdown by category?'},
        {'id': 3, 'role': 'user', 'content': 'I would like a hotel recommendation'},
        {'id': 4, 'role': 'assistant', 'content': 'Which city?'},
        {'id': 5, 'role': 'user', 'content': 'Lisbon'},
        {'id': 6, 'role': 'assistant', 'content': 'Which style: romantic or nightlife?'},
        {'id': 7, 'role': 'user', 'content': 'romantic'},
        {'id': 8, 'role': 'assistant', 'content': 'Would you like specific romantic hotels in Lisbon?'}],
        'unsummarized_messages': []}


def test_focus_retains_acceptance_and_drops_previous_topic():
    value = context()
    assert request_focus(value) == 'I would like a hotel recommendation\nLisbon\nromantic\nsure'
    assert spending_task(value) is None
    dialogue, truncated = visible_dialogue(value)
    assert not truncated and dialogue[-1]['content'].startswith('Would you like specific romantic hotels')
    assert all(row['id'] < 9 for row in dialogue)
    assert request_focus(context('Show my spending last week')) == 'Show my spending last week'


def test_spending_acceptance_and_date_correction_keep_request():
    value = context('yes pls do')
    value['recent_messages'] = value['recent_messages'][:2]
    task = spending_task(value)
    assert task['required'] and task['suggested_arguments'] == {'period': 'last_month'}
    value['current_user_message']['content'] = 'what about last week?'
    assert spending_task(value)['suggested_arguments'] == {'period': 'last_week'}
    value['current_user_message']['content'] = '2026-01-01 to 2026-01-31'
    assert spending_task(value)['suggested_arguments'] == {'start_date': '2026-01-01', 'end_date': '2026-01-31'}


@pytest.mark.parametrize('dates',[
    'Dec 10th - Dec 21st', 'December 10 through December 21',
    'from 2026-12-10 to 2026-12-21', 'check in on December 10 and check out on December 21',
])
def test_date_only_followup_retains_the_hotel_destination(dates):
    value=context(dates)
    value['recent_messages']=value['recent_messages'][:6]
    focus=request_focus(value)
    assert focus.startswith('I would like a hotel recommendation\nLisbon\n')
    assert focus.endswith(dates)
    assert 'spending' not in focus


def test_hotel_context_omits_spending_but_spending_is_still_retrievable(database, ledger):
    seed_and_dream(ledger)
    uid = database.one('SELECT id FROM users ORDER BY username')['id']
    kernel = KnowledgeService(database)
    hotel = kernel.retrieve(uid, request_focus(context()))
    assert hotel['profile'] == '' and not hotel['notes'] and not hotel['graph']
    spending = kernel.retrieve(uid, 'Show my spending by category last month')
    assert spending['notes'] and 'Category totals:' in spending['profile']
    assert 'USD' in json.dumps(spending)


def test_source_quote_wrappers_are_repaired_only_from_visible_complete_messages(database, users):
    uid = users[0]['id']; sid = database.new_session(uid)
    city = database.message(uid, sid, 'user', 'lisbon')
    mood = database.message(uid, sid, 'user', 'romantic')
    patch = DraftUpdate(confirmed=[
        {'field': 'destination', 'value': 'Lisbon', 'source_message_id': city, 'evidence': "User replied 'lisbon' after choosing a city."},
        {'field': 'interests', 'value': 'romantic', 'source_message_id': mood, 'evidence': 'User said: "romantic"'}])
    fixed = TravelPlans(database).resolve_sources(uid, sid, patch)
    assert [item.evidence for item in fixed.confirmed] == ['lisbon', 'romantic']
    ambiguous = database.message(uid, sid, 'user', 'lisbon')
    wrong = patch.model_copy(update={'confirmed': [patch.confirmed[0].model_copy(update={'source_message_id': 999999})]})
    assert TravelPlans(database).resolve_sources(uid, sid, wrong).confirmed[0].source_message_id == 999999


def test_needs_revision_is_a_bounded_failure(database, users):
    uid = users[0]['id']; sid = database.new_session(uid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('repair',?,?,'running',0)", (uid, sid))
    recovery = RecoveryLedger(database, 'repair')
    recovery.record('update_travel_plan', {'quote': 'first'}, {'status': 'needs_revision'})
    assert recovery.before('update_travel_plan', {'quote': 'first'})['status'] == 'recovery_stopped'
    assert 'update_travel_plan' in recovery.state()
