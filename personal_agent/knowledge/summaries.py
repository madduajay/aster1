"""Shared L3 domain summaries, with source-scoped invalidation."""
import json
import time

SPENDING_DOMAIN='synthetic_spending'
SPENDING_TYPE='spending'


def save_spending(c,user,text,note_ids,category_totals,updated,run=None):
    owner=c.execute('SELECT memory_version FROM users WHERE id=?',(user,)).fetchone()
    if not owner:raise LookupError('Unknown summary owner')
    edges=[];nodes=set()
    for nid in note_ids:
        for row in c.execute('''SELECT g.id,g.subject_id,g.object_id FROM memory_l2_edges g
            JOIN memory_l2_evidence e ON e.edge_id=g.id WHERE g.user_id=? AND e.note_id=? AND g.valid_until IS NULL''',(user,nid)):
            edges.append(row['id']);nodes.update((row['subject_id'],row['object_id']))
    periods=c.execute('SELECT MIN(period_start),MAX(period_end) FROM memory_transaction_sources WHERE user_id=?',(user,)).fetchone()
    metadata={'synthetic':True,'category_totals':category_totals,'period_start':periods[0],'period_end':periods[1]}
    version=c.execute('SELECT MAX(id) FROM ontology_versions').fetchone()[0]
    c.execute('''INSERT INTO memory_l3_summaries(user_id,domain,summary_type,text,sentences,note_ids,node_ids,edge_ids,
        dreaming_run_id,confidence,generated_at,memory_version,ontology_version,status,metadata_json)
        VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?,'active',?)
        ON CONFLICT(user_id,domain,summary_type) DO UPDATE SET text=excluded.text,sentences=excluded.sentences,
        note_ids=excluded.note_ids,node_ids=excluded.node_ids,edge_ids=excluded.edge_ids,dreaming_run_id=excluded.dreaming_run_id,
        confidence=excluded.confidence,generated_at=excluded.generated_at,memory_version=excluded.memory_version,
        ontology_version=excluded.ontology_version,status='active',valid_until=NULL,metadata_json=excluded.metadata_json''',
        (user,SPENDING_DOMAIN,SPENDING_TYPE,text,json.dumps([text]),json.dumps(note_ids),json.dumps(sorted(nodes)),json.dumps(sorted(set(edges))),
         run,updated,owner['memory_version'],version,json.dumps(metadata)))


def spending_summary(c,user):
    row=c.execute("SELECT * FROM memory_l3_summaries WHERE user_id=? AND domain=? AND summary_type=? AND status='active' AND (valid_until IS NULL OR valid_until>?)",(user,SPENDING_DOMAIN,SPENDING_TYPE,time.time())).fetchone()
    if not row:return None
    metadata=json.loads(row['metadata_json'])
    return {**dict(row),'updated':row['generated_at'],'synthetic':metadata.get('synthetic',False),
            'category_totals':metadata.get('category_totals',{}),'note_ids':json.loads(row['note_ids'])}


def migrate(db):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=5').fetchone():return
        columns={r['name'] for r in c.execute('PRAGMA table_info(memory_l3_summaries)')}
        if 'metadata_json' not in columns:c.execute("ALTER TABLE memory_l3_summaries ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'")
        # Include the new metadata column in the existing cache update trigger.
        trigger=c.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name='context_cache_memory_l3_summaries_update'").fetchone()
        if trigger and 'old.metadata_json' not in trigger[0]:
            c.execute('DROP TRIGGER context_cache_memory_l3_summaries_update')
            c.execute(trigger[0].replace(' BEGIN',' OR old.metadata_json IS NOT new.metadata_json BEGIN',1))
        # Reinstall the existing storage triggers with domain-aware invalidation.
        from .storage import _install_triggers
        for r in c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'storage_%'").fetchall():
            c.execute('DROP TRIGGER "'+r['name'].replace('"','""')+'"')
        _install_triggers(c)
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='synthetic_spending_summaries'").fetchone():
            for row in c.execute('SELECT * FROM synthetic_spending_summaries').fetchall():
                old=json.loads(row['category_totals'])
                save_spending(c,row['user_id'],row['text'],json.loads(row['note_ids']),old,row['updated'])
                saved=spending_summary(c,row['user_id'])
                if not saved or saved['text']!=row['text'] or saved['category_totals']!=old or saved['note_ids']!=json.loads(row['note_ids']):
                    raise ValueError('L3 spending migration verification failed')
            c.execute('DROP TABLE synthetic_spending_summaries')
        c.execute('DELETE FROM memory_context_cache')
        c.execute('UPDATE memory_active_registry SET context_version=context_version+1')
        if c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('L3 migration foreign-key check failed')
        c.execute('INSERT INTO memory_migrations VALUES(5,?)',(time.time(),))
