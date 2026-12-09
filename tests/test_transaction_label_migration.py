import json
from datetime import date,timedelta

import pytest
from personal_agent.knowledge.transactions import Transactions
from personal_agent.knowledge.transaction_migration import migrate
from personal_agent.knowledge.storage import publish_summaries
from personal_agent.knowledge.engine import KnowledgeService


def legacy(db):
    uid=db.one('SELECT id FROM users ORDER BY username')['id']
    end=date(2026,12,8);start=end-timedelta(days=29)
    db.execute('INSERT INTO transaction_users VALUES(?,1,?,1)',(uid,str(start)))
    ledger=Transactions(db);ledger.ensure_ontology()
    for i in range(30):ledger.generate_day(uid,start+timedelta(days=i),1)
    ledger._publish_memories(uid,end,1)
    with db.connect() as c:
        summary=dict(c.execute("SELECT * FROM memory_l3_summaries WHERE user_id=? AND domain='spending'",(uid,)).fetchone())
        for old,new in [('transactions','synthetic_transactions'),('transaction_users','synthetic_transaction_users'),('transaction_days','synthetic_transaction_days')]:c.execute('ALTER TABLE '+old+' RENAME TO '+new)
        for table in ('synthetic_transactions','memory_transaction_sources'):c.execute('ALTER TABLE '+table+' ADD COLUMN synthetic INTEGER NOT NULL DEFAULT 1 CHECK(synthetic=1)')
        for n in c.execute('SELECT * FROM memory_l1 WHERE user_id=?',(uid,)).fetchall():
            text='SYNTHETIC TEST DATA ONLY: '+n['text'].replace(' transactions.',' generated transactions. Not actual user spending or a preference.')
            c.execute('UPDATE memory_l1 SET text=?,evidence=?,memory_key=? WHERE id=?',(text,text,n['memory_key'].replace('spending.','synthetic.spending.'),n['id']))
        c.execute("UPDATE memory_l1_metadata SET domain='synthetic_spending',source_type='synthetic_transactions'")
        c.execute("UPDATE memory_l2_entities SET entity_type='SyntheticSpendingPeriod',label=replace(label,' spending',' synthetic spending'),properties=json_set(properties,'$.synthetic',1) WHERE entity_type='SpendingPeriod'")
        c.execute("UPDATE memory_l2_edges SET relationship=CASE relationship WHEN 'has_spending' THEN 'has_synthetic_spending' ELSE relationship END,properties=json_set(properties,'$.synthetic',1)")
        row=c.execute('SELECT * FROM ontology_versions ORDER BY id DESC LIMIT 1').fetchone();schema=json.loads(row['schema_json'])
        schema['entities']['SyntheticSpendingPeriod']=schema['entities'].pop('SpendingPeriod')
        schema['relationships']['has_synthetic_spending']=schema['relationships'].pop('has_spending')
        for rel in schema['relationships'].values():
            for key in ('subjects','objects'):rel[key]=['SyntheticSpendingPeriod' if t=='SpendingPeriod' else t for t in rel[key]]
        c.execute('UPDATE ontology_versions SET schema_json=? WHERE id=?',(json.dumps(schema),row['id']))
        summary['domain']='synthetic_spending';summary['text']='SYNTHETIC TEST DATA ONLY — not actual purchases: '+summary['text'].replace(' USD transactions',' generated USD transactions').replace('Largest spending categories:','Largest synthetic categories:')+' Do not infer real preferences, wealth or behavior from this generated data.'
        summary['sentences']=json.dumps([summary['text']]);summary['metadata_json']=json.dumps({**json.loads(summary['metadata_json']),'synthetic':True})
        c.execute('INSERT INTO memory_l3_summaries('+','.join(summary)+') VALUES('+','.join('?' for _ in summary)+')',list(summary.values()))
        note=c.execute('SELECT id,text FROM memory_l1 LIMIT 1').fetchone()
        c.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,2,?,?)',(note['id'],uid,'test-model','old-hash',b'12345678'))
        c.execute('DELETE FROM memory_migrations WHERE version=6')
        version=c.execute('SELECT memory_version FROM users WHERE id=?',(uid,)).fetchone()[0]
        c.execute('INSERT INTO memory_l3 VALUES(?,?,?,?,?,1)',(uid,'Personal profile unchanged.','[]',version,row['id']))
        publish_summaries(c,uid)
    return uid,end


def test_migration_preserves_money_graph_citations_profiles_and_future_d2(database):
    uid,end=legacy(database)
    money=database.rows('SELECT id,amount_minor FROM synthetic_transactions ORDER BY id')
    notes=database.rows('SELECT note_id,transaction_ids FROM memory_transaction_sources ORDER BY note_id')
    edges=database.rows('SELECT id FROM memory_l2_edges ORDER BY id')
    profiles=database.rows("SELECT * FROM memory_l3_summaries WHERE summary_type='profile'")
    old_schema=database.one('SELECT * FROM ontology_versions ORDER BY id DESC LIMIT 1')
    migrate(database);migrate(database)
    assert database.rows('SELECT id,amount_minor FROM transactions ORDER BY id')==money
    assert database.rows('SELECT note_id,transaction_ids FROM memory_transaction_sources ORDER BY note_id')==notes
    assert database.rows('SELECT id FROM memory_l2_edges ORDER BY id')==edges
    assert database.rows("SELECT * FROM memory_l3_summaries WHERE summary_type='profile'")==profiles
    assert database.one('SELECT * FROM ontology_versions WHERE id=?',(old_schema['id'],))==old_schema
    assert not database.one('SELECT 1 FROM memory_l1_embeddings')
    assert not database.rows('PRAGMA foreign_key_check')
    assert all('synthetic' not in r['name'] for r in database.rows("SELECT name FROM sqlite_master WHERE type='table'"))
    assert 'synthetic' not in {r['name'] for r in database.rows('PRAGMA table_info(transactions)')}
    context=KnowledgeService(database).retrieve(uid,'What are my dining and hotel transaction totals?')
    assert 'SYNTHETIC' not in context['profile'] and 'Category totals:' in context['profile']
    assert all('SYNTHETIC' not in n['text'] for n in context['notes'])
    Transactions(database)._publish_memories(uid,end,2)
    assert database.rows('SELECT note_id,transaction_ids FROM memory_transaction_sources ORDER BY note_id')==notes
    assert database.rows('SELECT id FROM memory_l2_edges ORDER BY id')==edges


def test_migration_rolls_back_partial_renames_on_conflicting_tables(database):
    legacy(database)
    database.execute('CREATE TABLE transaction_days(conflict TEXT)')
    with pytest.raises(ValueError,match='Conflicting'):migrate(database)
    assert database.one("SELECT 1 FROM sqlite_master WHERE name='synthetic_transactions'")
    assert not database.one("SELECT 1 FROM sqlite_master WHERE name='transactions'")
    assert not database.one('SELECT 1 FROM memory_migrations WHERE version=6')


def test_replaying_migration_bookkeeping_preserves_populated_canonical_ledger(database):
    from personal_agent.db import Database
    legacy(database);migrate(database)
    money=database.rows('SELECT id,amount_minor FROM transactions ORDER BY id')
    sources=database.rows('SELECT * FROM memory_transaction_sources ORDER BY note_id')
    database.execute('DELETE FROM memory_migrations WHERE version IN (4,5,6)')
    reopened=Database(database.path)
    assert reopened.rows('SELECT id,amount_minor FROM transactions ORDER BY id')==money
    assert reopened.rows('SELECT * FROM memory_transaction_sources ORDER BY note_id')==sources
    assert not reopened.rows('PRAGMA foreign_key_check')
    assert not reopened.one("SELECT 1 FROM sqlite_master WHERE name='synthetic_transactions'")
