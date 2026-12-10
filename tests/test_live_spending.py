"""Live ledger calculations and transport ownership; no paid model calls."""
from datetime import date, datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from personal_agent import config
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.security import MemorySecurity
from personal_agent.knowledge.session_history import candidate
from personal_agent.knowledge.spending import SpendingRequest, aggregate_transactions, resolve_range
from personal_agent.memory_client import MemoryGateway


NOW = datetime(2026, 12, 9, 20, tzinfo=timezone.utc)


def transaction(db, uid, tid, day, amount, category='dining'):
    db.execute('INSERT INTO transactions(id,user_id,occurred_on,merchant,amount_minor,currency,category,generator_version,created) '
               'VALUES(?,?,?,?,?,?,?,?,?)', (tid, uid, day, 'Merchant', amount, 'USD', category, 1, NOW.timestamp()))


@pytest.mark.parametrize('options,today,expected', [
    ({'period': 'last_week'}, '2026-12-09', ('2026-11-30', '2026-12-06')),
    ({'period': 'last month'}, '2026-12-09', ('2026-11-01', '2026-11-30')),
    ({'period': 'last_month'}, '2027-01-03', ('2026-12-01', '2026-12-31')),
    ({'period': 'last_month'}, '2024-03-31', ('2024-02-01', '2024-02-29')),
    ({'period': 'last_week'}, '2027-01-01', ('2026-12-21', '2026-12-27')),
    ({'period': 'this_month'}, '2026-12-09', ('2026-12-01', '2026-12-09')),
    ({'period': 'past 7 days'}, '2026-12-09', ('2026-12-03', '2026-12-09')),
    ({'period': 'past 2 weeks'}, '2026-12-09', ('2026-11-26', '2026-12-09')),
    ({'period': 'past 2 months'}, '2026-12-09', ('2026-10-10', '2026-12-09')),
    ({'period': 'last_year'}, '2026-12-09', ('2025-01-01', '2025-12-31')),
    ({'start_date': '2020-02-29', 'end_date': '2026-12-09'}, '2026-12-09', ('2020-02-29', '2026-12-09')),
    ({'start_date': '2026-12-01', 'end_date': '2026-12-01'}, '2026-12-09', ('2026-12-01', '2026-12-01')),
])
def test_calendar_and_arbitrary_inclusive_ranges(options, today, expected):
    start, end, _ = resolve_range(SpendingRequest(**options), date.fromisoformat(today))
    assert (start.isoformat(), end.isoformat()) == expected


@pytest.mark.parametrize('options', [
    {}, {'period': 'some time'}, {'period': 'past 0 days'}, {'period': 'past 1201 years'},
    {'start_date': '2026-12-01'}, {'end_date': '2026-12-01'},
    {'start_date': '2026-12-10', 'end_date': '2026-12-01'},
    {'start_date': '2026-02-30', 'end_date': '2026-03-01'},
    {'start_date': '20261201', 'end_date': '20261209'},
    {'period': 'last_week', 'start_date': '2026-12-01', 'end_date': '2026-12-09'},
    {'period': 'all_time', 'categories': ["dining' OR 1=1 --"]},
    {'period': 'all_time', 'user_id': 'someone_else'},
    {'period': 'all_time', 'now': '2020-01-01'},
    {'period': 'all_time', 'categories': 'dining'},
])
def test_invalid_arguments_fail_closed(options):
    with pytest.raises(ValueError):
        resolve_range(SpendingRequest.model_validate(options), date(2026, 12, 9))


def test_exact_boundary_totals_live_updates_no_d2_or_cache(database, users):
    uid, other = users[0]['id'], users[1]['id']
    transaction(database, uid, 'before', '2026-11-29', 900)
    transaction(database, uid, 'start', '2026-11-30', 101)
    transaction(database, uid, 'middle', '2026-12-03', 202)
    transaction(database, uid, 'end', '2026-12-06', 10000, 'hotel')
    transaction(database, uid, 'after', '2026-12-07', 800)
    transaction(database, other, 'foreign', '2026-12-03', 999999)
    request = SpendingRequest(period='last_week')
    result = aggregate_transactions(database, uid, request, now=NOW)
    assert result['aggregation'] == 'live_sql' and result['read_only']
    assert result['totals'] == [{'currency': 'USD', 'count': 3, 'amount_minor': 10303}]
    assert result['category_totals'] == [
        {'category': 'hotel', 'currency': 'USD', 'count': 1, 'amount_minor': 10000},
        {'category': 'dining', 'currency': 'USD', 'count': 2, 'amount_minor': 303}]
    assert result['matching_range'] == {'start_date': '2026-11-30', 'end_date': '2026-12-06'}
    # More rows than the existing raw-ledger read limit; all must contribute.
    for i in range(501):
        transaction(database, uid, f'live-{i}', '2026-12-04', 1)
    refreshed = aggregate_transactions(database, uid, request, now=NOW)
    assert refreshed['transaction_count'] == 504
    assert refreshed['totals'][0]['amount_minor'] == 10804
    for table in ('memory_l1', 'memory_l2_edges', 'memory_l3_summaries', 'memory_context_cache'):
        assert database.one(f'SELECT COUNT(*) n FROM {table}')['n'] == 0
    filtered = aggregate_transactions(database, uid, SpendingRequest(period='last_week', categories=['Dining', 'dining']), now=NOW)
    assert filtered['categories'] == ['dining'] and filtered['totals'][0]['amount_minor'] == 804


def test_empty_range_and_user_clock(database, users):
    uid = users[0]['id']
    database.execute('INSERT INTO memory_user_settings(user_id,timezone) VALUES(?,?)', (uid, 'Pacific/Honolulu'))
    transaction(database, uid, 'sunday', '2026-12-06', 123)
    # Monday UTC is still Sunday in Honolulu: previous week ends Nov 29.
    now = datetime(2026, 12, 7, 2, tzinfo=timezone.utc)
    result = aggregate_transactions(database, uid, SpendingRequest(period='last_week'), now=now)
    assert result['range']['start_date'] == '2026-11-23'
    assert result['range']['end_date'] == '2026-11-29'
    assert result['range']['timezone'] == 'Pacific/Honolulu'
    assert result['status'] == 'empty' and result['totals'] == [] and result['transaction_count'] == 0
    assert result['available_range']['start_date'] == '2026-12-06'
    assert result['matching_range'] == {'start_date': None, 'end_date': None}


@pytest.mark.asyncio
async def test_authenticated_remote_service_and_role_scope(database, users):
    uid, other = users[0]['id'], users[1]['id']
    transaction(database, uid, 'owned', '2026-11-01', 111)
    transaction(database, other, 'private', '2026-11-01', 999)
    kernel = KnowledgeService(database)
    app = create_app(kernel)
    options = {'start_date': '2026-11-01', 'end_date': '2026-11-30'}
    async with app.router.lifespan_context(app):
        gateway = MemoryGateway(url='https://memory.test', transport=httpx.ASGITransport(app=app))
        result = await gateway.acall('aggregate_transactions', uid, **options)
        embedded = kernel.call('aggregate_transactions', uid, kwargs=options)
        assert {k: v for k, v in result.items() if k != 'as_of'} == {k: v for k, v in embedded.items() if k != 'as_of'}
        assert result['totals'][0]['amount_minor'] == 111
        for role in ('travel', 'dining'):
            specialist = MemoryGateway(url='https://memory.test', role=role, transport=httpx.ASGITransport(app=app))
            with pytest.raises(PermissionError):
                await specialist.acall('aggregate_transactions', uid, **options)
    with TestClient(app, base_url='https://memory.test') as client:
        headers = MemorySecurity(config.RUNTIME).headers(uid)
        assert client.post('/v1/aggregate_transactions', json={'kwargs': options}).status_code == 403
        for extra in ({'user_id': other}, {'now': NOW.isoformat()}):
            assert client.post('/v1/aggregate_transactions', headers=headers,
                               json={'kwargs': {**options, **extra}}).status_code == 409


@pytest.mark.parametrize('text', [
    'Show my spending by category last week', 'What was my spending last month?',
    'How much did I spend on dining in November?', 'List my transactions from 2026-11-01 to 2026-11-30',
])
def test_actual_spending_does_not_become_chat_history(text):
    assert not candidate(text)


def test_spending_conversation_recall_is_preserved():
    assert candidate('What did I ask about spending last month?')
    assert candidate('What did I discuss in my last chat?')
