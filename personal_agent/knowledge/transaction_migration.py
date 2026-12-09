"""Version 6: normal transaction terminology without changing source identities."""
import json
import time


def normal_text(text):
    return (text.replace('SYNTHETIC TEST DATA ONLY: ','')
        .replace('SYNTHETIC TEST DATA ONLY — not actual purchases: ','')
        .replace(' generated transactions. Not actual user spending or a preference.',' transactions.')
        .replace(' generated USD transactions',' USD transactions')
        .replace('Largest synthetic categories:','Largest spending categories:')
        .replace(' Do not infer real preferences, wealth or behavior from this generated data.',''))


def migrate(db):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=6').fetchone():return
        # Domain invalidation triggers legitimately remove summaries while sources
        # change. Restore their exact citations/profile content after normalization.
        summaries=[dict(r) for r in c.execute('SELECT * FROM memory_l3_summaries')]
        keys=[(r['user_id'],'spending' if r['domain']=='synthetic_spending' else r['domain'],r['summary_type']) for r in summaries]
        if len(keys)!=len(set(keys)):raise ValueError('Conflicting legacy and current spending summaries')
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for old,new in [('synthetic_transactions','transactions'),('synthetic_transaction_users','transaction_users'),('synthetic_transaction_days','transaction_days')]:
            if old in tables:
                if new in tables:
                    # Replaying old migrations after bookkeeping repair can recreate
                    # empty legacy tables. Never replace populated canonical data.
                    if c.execute('SELECT COUNT(*) FROM '+old).fetchone()[0]==0:
                        c.execute('DROP TABLE '+old)
                        continue
                    raise ValueError('Conflicting transaction tables')
                c.execute('ALTER TABLE '+old+' RENAME TO '+new)
        for table in ('transactions','memory_transaction_sources'):
            if any(r['name']=='synthetic' for r in c.execute('PRAGMA table_info('+table+')')):
                c.execute('ALTER TABLE '+table+' DROP COLUMN synthetic')
        c.execute('DROP INDEX IF EXISTS synthetic_transactions_user_date')
        c.execute('CREATE INDEX IF NOT EXISTS transactions_user_date ON transactions(user_id,occurred_on,category)')
        c.execute("UPDATE transactions SET merchant=substr(merchant,6) WHERE merchant LIKE 'Demo %'")

        row=c.execute('SELECT * FROM ontology_versions ORDER BY id DESC LIMIT 1').fetchone()
        schema=json.loads(row['schema_json']);version=row['id']
        if 'SyntheticSpendingPeriod' in schema['entities'] or 'has_synthetic_spending' in schema['relationships']:
            period=schema['entities'].pop('SyntheticSpendingPeriod',{'properties':{}})
            period['description']='USD spending aggregate for an explicit date range.'
            period.setdefault('properties',{}).pop('synthetic',None)
            schema['entities']['SpendingPeriod']=period
            if 'SpendingCategory' in schema['entities']:
                schema['entities']['SpendingCategory']['description']='A transaction spending category; not an inferred preference.'
            if 'has_synthetic_spending' in schema['relationships']:
                schema['relationships']['has_spending']=schema['relationships'].pop('has_synthetic_spending')
            for definition in schema['relationships'].values():
                for key in ('subjects','objects'):
                    definition[key]=['SpendingPeriod' if t=='SyntheticSpendingPeriod' else t for t in definition[key]]
            from .ontology import OntologySchema
            from .storage import normalize_ontology
            OntologySchema.model_validate(schema)
            version+=1
            c.execute('INSERT INTO ontology_versions VALUES(?,?,?,?,?)',(version,row['id'],json.dumps(schema),time.time(),'transaction-labels-v1'))
            normalize_ontology(c,c.execute('SELECT * FROM ontology_versions WHERE id=?',(version,)).fetchone())

        for n in c.execute('SELECT n.* FROM memory_l1 n JOIN memory_transaction_sources t ON t.note_id=n.id AND t.user_id=n.user_id').fetchall():
            text=normal_text(n['text']);evidence=normal_text(n['evidence'])
            c.execute('UPDATE memory_l1 SET text=?,evidence=?,memory_key=? WHERE id=?',
                (text,evidence,n['memory_key'].replace('synthetic.spending.','spending.'),n['id']))
            c.execute('DELETE FROM memory_l1_fts WHERE note_id=?',(n['id'],))
            c.execute('INSERT INTO memory_l1_fts VALUES(?,?)',(n['id'],text))
            if text!=n['text']:c.execute('DELETE FROM memory_l1_embeddings WHERE note_id=?',(n['id'],))
            c.execute("UPDATE memory_l1_metadata SET domain='spending',source_type='transactions' WHERE note_id=?",(n['id'],))
        for node in c.execute("SELECT * FROM memory_l2_entities WHERE entity_type='SyntheticSpendingPeriod'").fetchall():
            props=json.loads(node['properties']);props.pop('synthetic',None)
            c.execute("UPDATE memory_l2_entities SET entity_type='SpendingPeriod',label=?,properties=?,ontology_version=? WHERE id=?",
                (node['label'].replace(' synthetic spending',' spending'),json.dumps(props),version,node['id']))
            c.execute("UPDATE memory_l2_node_metadata SET domain='spending' WHERE entity_id=?",(node['id'],))
        for edge in c.execute('''SELECT DISTINCT e.* FROM memory_l2_edges e JOIN memory_l2_evidence v ON v.edge_id=e.id
            JOIN memory_transaction_sources t ON t.note_id=v.note_id AND t.user_id=e.user_id''').fetchall():
            props=json.loads(edge['properties']);props.pop('synthetic',None)
            c.execute('UPDATE memory_l2_edges SET relationship=?,properties=?,ontology_version=? WHERE id=?',
                ('has_spending' if edge['relationship']=='has_synthetic_spending' else edge['relationship'],json.dumps(props),version,edge['id']))
        c.execute("DELETE FROM memory_l3_summaries WHERE domain='synthetic_spending'")
        for summary in summaries:
            if summary['domain'] in {'synthetic_spending','spending'} and summary['summary_type']=='spending':
                summary['domain']='spending';summary['text']=normal_text(summary['text'])
                summary['sentences']=json.dumps([normal_text(s) for s in json.loads(summary['sentences'])])
                metadata=json.loads(summary['metadata_json']);metadata.pop('synthetic',None)
                summary['metadata_json']=json.dumps(metadata);summary['ontology_version']=version
            columns=list(summary)
            updates=','.join('"'+k+'"=excluded."'+k+'"' for k in columns if k not in {'user_id','domain','summary_type'})
            c.execute('INSERT INTO memory_l3_summaries('+','.join('"'+k+'"' for k in columns)+') VALUES('+','.join('?' for _ in columns)+') ON CONFLICT(user_id,domain,summary_type) DO UPDATE SET '+updates,list(summary.values()))
        c.execute('DELETE FROM memory_context_cache')
        c.execute('UPDATE memory_active_registry SET context_version=context_version+1')
        if c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Transaction label migration foreign-key violation')
        c.execute('INSERT INTO memory_migrations VALUES(6,?)',(time.time(),))
