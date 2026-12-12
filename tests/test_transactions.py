import json
from datetime import date, datetime, timezone
import pytest
from personal_agent.knowledge.transactions import Transactions, CATEGORIES, migrate
from personal_agent.knowledge.engine import KnowledgeService

@pytest.fixture
def ledger(database):
    for i in range(11,26):
        database.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',(f'transaction-user-{i}',f'user{i:02}','unused-test-password-hash'))
    return Transactions(database)

def seed_and_dream(ledger):
    result=ledger.enable_all(now=NOW)
    for item in result['results']:ledger.run_daily(item['user_id'],'2026-12-08')
    return result

NOW=datetime(2026,12,8,20,tzinfo=timezone.utc).timestamp()

def test_seed_all_users_exact_totals_and_idempotence(database,ledger):
    result=seed_and_dream(ledger)
    assert result['users']==25
    assert 1500<=result['transactions']<=3000
    first=database.rows('SELECT id,amount_minor FROM transactions ORDER BY id')
    ledger.enable_all(now=NOW)
    assert database.rows('SELECT id,amount_minor FROM transactions ORDER BY id')==first
    for user in database.rows('SELECT id FROM users'):
        uid=user['id']
        notes=database.rows('SELECT n.* FROM memory_l1 n JOIN memory_transaction_sources t ON t.note_id=n.id WHERE n.user_id=?',(uid,))
        assert len(notes)==len(CATEGORIES)
        assert all(n['source_message'] is None and 'SYNTHETIC' not in n['text'] for n in notes)
        summary=database.one("SELECT *,json_extract(metadata_json,'$.category_totals') category_totals FROM memory_l3_summaries WHERE domain='spending' AND summary_type='spending' AND user_id=?",(uid,))
        totals=json.loads(summary['category_totals'])
        for category,value in totals.items():
            actual=database.one('SELECT SUM(amount_minor) total,COUNT(*) n FROM transactions WHERE user_id=? AND category=?',(uid,category))
            assert value['amount_minor']==actual['total'] and value['count']==actual['n']
        for source in database.rows('SELECT * FROM memory_transaction_sources WHERE user_id=?',(uid,)):
            ids=json.loads(source['transaction_ids'])
            assert all(database.one('SELECT user_id FROM transactions WHERE id=?',(tid,))['user_id']==uid for tid in ids)
    assert database.rows('PRAGMA foreign_key_check')==[]
    assert database.one('SELECT COUNT(*) n FROM messages')['n']==0
    assert database.one('SELECT COUNT(*) n FROM sessions')['n']==0

@pytest.mark.asyncio
async def test_retrieval_trace_graph_isolation_and_source_survival(database,ledger):
    seed_and_dream(ledger)
    kernel=KnowledgeService(database)
    users=database.rows('SELECT id FROM users ORDER BY username')
    uid,other=users[0]['id'],users[1]['id']
    kernel.repository.store.reconcile(uid)
    notes=kernel.repository.notes(uid)
    assert len(notes)==13
    edges=kernel.repository.graph_rows(uid,[n['id'] for n in notes])
    assert len(edges)==26
    assert all(e['user_id']==uid for e in edges)
    foreign={n['id'] for n in kernel.repository.notes(other)}
    context=kernel.retrieve(uid,'What are my dining and hotel spending totals?',budget=12000)
    assert context['notes'] and context['graph']
    assert not foreign.intersection(context['dependency_note_ids'])
    assert 'SYNTHETIC' not in context['profile']
    assert all('SYNTHETIC' not in n['text'] for n in context['notes'])
    # Existing graph/context evidence bookkeeping accepts proper external notes.
    sid=database.new_session(uid);mid=database.message(uid,sid,'assistant','Spending summary')
    kernel.repository.store.record_response(uid,mid,context['dependency_note_ids'])
    assert database.one('SELECT COUNT(*) n FROM memory_response_notes')['n']>0


def test_daily_schedule_respects_timezone_disabled_and_active(database,ledger):
    seed_and_dream(ledger)
    users=database.rows('SELECT id FROM users ORDER BY username');uid=users[0]['id']
    tomorrow=NOW+86400
    jobs=ledger.due(tomorrow)
    assert len(jobs)==25
    job=next(j for j in jobs if j['user_id']==uid)
    result=ledger.run_daily(uid,job['day'])
    assert 2<=result['added']<=4
    assert not any(j['user_id']==uid for j in ledger.due(tomorrow))
    assert ledger.run_daily(uid,job['day'])['added']==0
    database.execute('INSERT OR REPLACE INTO memory_user_settings(user_id,enabled,timezone,d2_hour) VALUES(?,0,?,2)',(users[1]['id'],'America/Phoenix'))
    assert not any(j['user_id']==users[1]['id'] for j in ledger.due(tomorrow))
    database.execute('INSERT OR REPLACE INTO memory_user_settings(user_id,enabled,timezone,d2_hour) VALUES(?,1,?,23)',(users[2]['id'],'America/Phoenix'))
    assert not any(j['user_id']==users[2]['id'] for j in ledger.due(tomorrow))
    # A crash after generation leaves an unprojected day eligible for retry.
    target=users[3]['id'];ledger.generate_day(target,'2026-12-09',tomorrow)
    assert any(j['user_id']==target for j in ledger.due(tomorrow))


def test_migration_preserves_existing_memory_and_triggers(database):
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer Marriott hotels')
    database.put_fact(uid,'I prefer Marriott hotels',mid,'preference.hotel',evidence='I prefer Marriott hotels')
    from personal_agent.layered_memory import MemoryStore
    store=MemoryStore(database);store.sync_facts(uid)
    before=database.rows('SELECT * FROM memory_l1')
    # Exercise the actual rebuild on an already populated database.
    database.execute('DELETE FROM memory_migrations WHERE version IN (4,5,6)')
    with database.connect() as c:
        for table in ('memory_transaction_sources','synthetic_spending_summaries','transactions','transaction_days','transaction_users'):c.execute('DROP TABLE IF EXISTS '+table)
    migrate(database)
    from personal_agent.knowledge.summaries import migrate as migrate_summaries
    from personal_agent.knowledge.transaction_migration import migrate as migrate_labels
    migrate_summaries(database);migrate_labels(database)
    assert database.rows('SELECT * FROM memory_l1')==before
    assert database.rows('PRAGMA foreign_key_check')==[]
    assert database.one('SELECT COUNT(*) n FROM aster_l1_memory_notes')['n']==len(before)
    database.message(uid,sid,'user','A new message')
    assert database.one('SELECT COUNT(*) n FROM memory_outbox')['n']>0


def test_seed_leaves_all_memory_creation_to_d2(database,ledger):
    ledger.enable_all(now=NOW)
    assert database.one('SELECT COUNT(*) n FROM transactions')['n']>0
    assert database.one('SELECT COUNT(*) n FROM memory_transaction_sources')['n']==0
    assert database.one('SELECT COUNT(*) n FROM memory_l2_edges')['n']==0
    assert database.one("SELECT COUNT(*) n FROM memory_l3_summaries WHERE domain='spending' AND summary_type='spending'")['n']==0
    assert len(ledger.due(NOW))==25


def test_daily_rollup_invalidates_vectors_for_changed_spending_notes(database,ledger):
    seed_and_dream(ledger)
    note=database.one('SELECT n.* FROM memory_l1 n JOIN memory_transaction_sources t ON t.note_id=n.id LIMIT 1')
    database.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,2,?,?)',(note['id'],note['user_id'],'test-model','old-content-hash',b'12345678'))
    ledger.run_daily(note['user_id'],'2026-12-09')
    assert not database.one('SELECT 1 FROM memory_l1_embeddings WHERE note_id=?',(note['id'],))


@pytest.mark.asyncio
async def test_temporal_d2_transaction_phase(database,ledger,monkeypatch):
    from types import SimpleNamespace
    from personal_agent.memory_temporal import MemoryTemporal
    ledger.enable_all(now=NOW)
    monkeypatch.setattr('personal_agent.knowledge.transactions.time.time',lambda:NOW)
    kernel=KnowledgeService(database)
    worker=MemoryTemporal(SimpleNamespace(layered_memory=kernel,memory=kernel.writer.legacy))
    job=ledger.due(NOW)[0]
    result=await worker.dream(job)
    assert result['status']=='completed' and result['notes']==13
    assert database.one('SELECT COUNT(*) n FROM memory_l1 WHERE user_id=?',(job['user_id'],))['n']==13
    assert (await worker.dream(job))['status']=='deferred'


def test_existing_user_graph_identity_is_preserved(database,ledger):
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    database.execute('INSERT INTO memory_l2_entities VALUES(?,?,?,?,?,1)',('existing-person-id',uid,'Person','User',json.dumps({'name':'Existing name'})))
    seed_and_dream(ledger)
    person=database.one("SELECT * FROM memory_l2_entities WHERE user_id=? AND entity_type='Person' AND label='User'",(uid,))
    assert person['id']=='existing-person-id'
    assert json.loads(person['properties'])=={'name':'Existing name'}
    assert len(database.rows("SELECT id FROM memory_l2_edges WHERE user_id=? AND subject_id=? AND relationship='has_spending'",(uid,person['id'])))==13


def test_external_provenance_required_and_active_chat_allowed(database,ledger):
    ledger.enable_all(now=NOW)
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    database.execute("INSERT INTO memory_l1(id,user_id,kind,text,memory_key,evidence,confidence,created,updated) VALUES('orphan',?,'event','Unsupported synthetic note','synthetic.orphan','Unsupported synthetic note',1,?,?)",(uid,NOW,NOW))
    from personal_agent.layered_memory import MemoryStore
    MemoryStore(database).reconcile(uid)
    assert not database.one("SELECT 1 FROM memory_l1 WHERE id='orphan'")
    sid=database.new_session(uid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('active-synthetic-test',?,?,'running',?)",(uid,sid,NOW))
    assert any(j['user_id']==uid for j in ledger.due(NOW))
    assert ledger.run_daily(uid,'2026-12-08')['status']=='completed'


def test_forgetting_synthetic_category_does_not_exclude_unrelated_chat(database,ledger):
    seed_and_dream(ledger)
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    nid=database.one("SELECT note_id FROM memory_transaction_sources WHERE user_id=? AND category='dining'",(uid,))['note_id']
    from personal_agent.layered_memory import MemoryStore
    MemoryStore(database).forget_note(uid,nid)
    assert not database.one('SELECT 1 FROM context_exclusions')
    ledger.run_daily(uid,'2026-12-09')
    notes=KnowledgeService(database).repository.notes(uid)
    assert nid not in {n['id'] for n in notes}
    summary=database.one("SELECT *,json_extract(metadata_json,'$.category_totals') category_totals FROM memory_l3_summaries WHERE domain='spending' AND summary_type='spending' AND user_id=?",(uid,))
    assert 'dining' not in json.loads(summary['category_totals'])
    assert nid not in json.loads(summary['note_ids'])
