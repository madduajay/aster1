import json
from types import SimpleNamespace
import pytest
from aster_eval.evaluators.task_input import task_input
from aster_eval.evaluators.registry import tool_outcomes
from aster_eval.evaluators.tool_results import business_failures
from aster_eval.observe import Observer


def test_judge_input_retains_assistant_offer_and_constraints():
    record = SimpleNamespace(prompts=['sure'], contexts=[{'conversation': [
        {'id': 1, 'role': 'user', 'content': 'Recommend romantic hotels in Lisbon'},
        {'id': 2, 'role': 'assistant', 'content': 'Would you like three hotel suggestions?'}],
        'shared_memory': {'profile': 'Unrelated stored memory'}}])
    result = json.loads(task_input(record))
    assert result['current_request'] == 'sure'
    assert result['preceding_dialogue'][0]['content'] == 'Recommend romantic hotels in Lisbon'
    assert 'three hotel suggestions' in result['preceding_dialogue'][-1]['content']
    assert 'Unrelated stored memory' not in task_input(record)
    assert len(task_input(record, budget=400)) <= 400
    record.contexts = []
    assert task_input(record) == 'sure'


@pytest.mark.asyncio
@pytest.mark.parametrize('status', ['blocked', 'needs_revision', 'requires_correction', 'rejected'])
async def test_returned_function_is_not_a_successful_business_outcome(status):
    record = SimpleNamespace(tools=[{'name': 'update_travel_plan', 'status': 'completed',
                                    'result': json.dumps({'status': status})}])
    result = await tool_outcomes(None, record)
    assert result['status'] == 'FAIL' and status in result['reason']


def test_observer_preserves_execution_status_and_records_business_status():
    tools = Observer.tools_from([
        {'kind': 'tool_start', 'payload': {'call_id': 'a', 'name': 'draft', 'arguments': {}}},
        {'kind': 'tool_end', 'payload': {'call_id': 'a', 'status': 'success', 'result': '{"status":"needs_revision"}'}}])
    assert tools[0]['status'] == 'completed'
    assert tools[0]['business_failures'] == ['needs_revision']
    assert business_failures({'results': [{'status': 'failed'}]}) == ['failed']


@pytest.mark.asyncio
async def test_new_capture_contains_real_dialogue_without_source_writes(tmp_path, monkeypatch):
    from test_observe import source
    from personal_agent.eval_capture import capture_context, capture_event, _workers
    db, sid = source(tmp_path, monkeypatch)
    observer = Observer(tmp_path)
    (tmp_path/'eval-observer-config.json').write_text('{"enabled":true}')
    first = db.message('u', sid, 'user', 'Romantic hotels in Lisbon')
    offer = db.message('u', sid, 'assistant', 'Would you like three suggestions?')
    mid = db.message('u', sid, 'user', 'sure')
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('r','u',?,'completed',1)", (sid,))
    db.event('r', 'request_message', {'message_id': mid}); db.event('r', 'answer', 'Three hotels')
    before = db.rows('SELECT * FROM messages')
    capture_context('u', sid, 'r', mid, {'profile': '', 'notes': [], 'graph': [], 'token_count': 50}, harness_context={
        'current_user_message': {'id': mid, 'role': 'user', 'content': 'sure'},
        'recent_messages': [{'id': first, 'role': 'user', 'content': 'Romantic hotels in Lisbon'},
                            {'id': offer, 'role': 'assistant', 'content': 'Would you like three suggestions?'}]})
    capture_event('u', 'r', 'trace_begin', {}); capture_event('u', 'r', 'trace_end', {})
    _workers[tmp_path].queue.join()
    await observer.tick()
    record = json.loads(next((tmp_path/'eval-observations').glob('*/report.json')).read_text())['runs'][0]
    assert record['contexts'][0]['conversation'][-1]['id'] == offer
    assert record['contexts'][0]['shared_memory']['token_count'] == 50
    assert db.rows('SELECT * FROM messages') == before
