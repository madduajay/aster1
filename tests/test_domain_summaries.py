import json
from personal_agent.knowledge.summaries import migrate,spending_summary
from personal_agent.knowledge.storage import publish_summaries
from personal_agent.knowledge.engine import KnowledgeService
from test_synthetic_transactions import ledger,seed_and_dream


def snapshot(db):
    return db.rows("SELECT user_id,text,note_ids,metadata_json,generated_at FROM memory_l3_summaries WHERE domain='synthetic_spending' AND summary_type='spending' ORDER BY user_id")


def test_legacy_migration_preserves_all_25_summaries_and_drops_duplicate(database,ledger):
    seed_and_dream(ledger)
    before=snapshot(database)
    counts={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in ('synthetic_transactions','memory_l1','memory_l2_edges')}
    with database.connect() as c:
        c.execute('CREATE TABLE synthetic_spending_summaries(user_id TEXT PRIMARY KEY,text TEXT,note_ids TEXT,category_totals TEXT,updated REAL,synthetic INTEGER)')
        for row in before:
            c.execute('INSERT INTO synthetic_spending_summaries VALUES(?,?,?,?,?,1)',(row['user_id'],row['text'],row['note_ids'],json.dumps(json.loads(row['metadata_json'])['category_totals']),row['generated_at']))
        c.execute("DELETE FROM memory_l3_summaries WHERE domain='synthetic_spending'")
        c.execute('DELETE FROM memory_migrations WHERE version=5')
    migrate(database)
    assert snapshot(database)==before
    assert not database.one("SELECT 1 FROM sqlite_master WHERE type='table' AND name='synthetic_spending_summaries'")
    assert all(database.one('SELECT COUNT(*) n FROM '+t)['n']==n for t,n in counts.items())
    migrate(database)
    assert snapshot(database)==before
    assert not database.rows('PRAGMA foreign_key_check')


def test_personal_refresh_and_unrelated_changes_preserve_spending(database,ledger):
    seed_and_dream(ledger)
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    before=snapshot(database)
    version=database.one('SELECT memory_version FROM users WHERE id=?',(uid,))['memory_version']
    ontology=database.one('SELECT MAX(id) n FROM ontology_versions')['n']
    database.execute('INSERT INTO memory_l3 VALUES(?,?,?,?,?,?)',(uid,'Personal profile remains separate.','[]',version,ontology,1))
    with database.connect() as c:publish_summaries(c,uid)
    assert snapshot(database)==before
    database.execute('UPDATE memory_l3 SET summary=? WHERE user_id=?',('Updated personal profile.',uid))
    with database.connect() as c:publish_summaries(c,uid)
    assert snapshot(database)==before
    assert database.one("SELECT text FROM memory_l3_summaries WHERE user_id=? AND domain='global' AND summary_type='profile'",(uid,))['text']=='Updated personal profile.'
    database.execute('UPDATE users SET memory_version=memory_version+1 WHERE id=?',(uid,))
    database.execute('DELETE FROM memory_l3 WHERE user_id=?',(uid,))
    assert snapshot(database)==before
    sid=database.new_session(uid);mid=database.message(uid,sid,'user','I prefer green')
    database.execute("INSERT INTO memory_l1(id,user_id,kind,text,memory_key,source_message,evidence,confidence,created,updated) VALUES('unrelated',?,'preference','I prefer green','preference.color',?,'I prefer green',1,1,1)",(uid,mid))
    database.execute("UPDATE memory_l1 SET text='I prefer blue' WHERE id='unrelated'")
    database.execute("DELETE FROM memory_l1 WHERE id='unrelated'")
    assert snapshot(database)==before
    assert 'SYNTHETIC TEST DATA ONLY' in KnowledgeService(database).repository.profile(uid)['text']


def test_changed_supporting_evidence_invalidates_only_its_owner(database,ledger):
    seed_and_dream(ledger)
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    nid=database.one('SELECT note_id FROM memory_transaction_sources WHERE user_id=?',(uid,))['note_id']
    database.execute('UPDATE memory_l1 SET text=text||? WHERE id=?',(' Changed source.',nid))
    assert len(snapshot(database))==24
    with database.connect() as c:assert spending_summary(c,uid) is None
    ledger.run_daily(uid,'2026-12-09')
    assert len(snapshot(database))==25
    edge=database.one("SELECT id FROM memory_l2_edges WHERE user_id=? AND relationship='has_synthetic_spending'",(uid,))['id']
    database.execute('UPDATE memory_l2_edges SET confidence=.9 WHERE id=?',(edge,))
    assert len(snapshot(database))==24


def test_metadata_changes_invalidate_hot_cache(database,ledger):
    seed_and_dream(ledger)
    uid=database.one('SELECT id FROM users ORDER BY username')['id']
    kernel=KnowledgeService(database)
    before=kernel.cache.generation(uid)
    database.execute("UPDATE memory_l3_summaries SET metadata_json=json_set(metadata_json,'$.test',1) WHERE user_id=? AND domain='synthetic_spending' AND summary_type='spending'",(uid,))
    assert kernel.cache.generation(uid)[0]>before[0]
