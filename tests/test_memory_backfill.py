import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

from personal_agent import config,memory_backfill


async def test_profile_only_failures_retry_and_cannot_report_completion(database,monkeypatch):
    with sqlite3.connect(database.path) as source,sqlite3.connect(config.RUNTIME/'application.sqlite') as target:source.backup(target)
    prior=SimpleNamespace(schedule=SimpleNamespace(state=SimpleNamespace(paused=False)))
    schedule=SimpleNamespace(describe=AsyncMock(return_value=prior),pause=AsyncMock(),unpause=AsyncMock())
    temporal=SimpleNamespace(get_schedule_handle=lambda name:schedule)
    monkeypatch.setattr(memory_backfill,'Client',SimpleNamespace(connect=AsyncMock(return_value=temporal)))
    monkeypatch.setattr(memory_backfill,'Database',lambda:database)
    monkeypatch.setattr(config,'keychain_key',lambda:'synthetic-key')
    monkeypatch.setattr(memory_backfill,'ChatOpenAI',lambda **kw:object())
    monkeypatch.setattr(memory_backfill,'AsyncOpenAI',lambda **kw:SimpleNamespace(close=AsyncMock()))
    runner=AsyncMock(side_effect=RuntimeError('synthetic model failure'))
    monkeypatch.setattr(memory_backfill,'DreamingAgent',lambda *args:SimpleNamespace(run=runner))
    await memory_backfill.run(['user01'],profiles_only=True)
    report=json.loads(next(config.RUNTIME.glob('memory-repair-*.json')).read_text())
    assert report['users'][0]['status']=='incomplete_review_failure'
    assert runner.await_count==3
    assert all(j['status']=='failed' for j in report['users'][0]['jobs'])
    schedule.unpause.assert_awaited_once()
