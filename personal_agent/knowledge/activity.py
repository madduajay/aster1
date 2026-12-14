"""Owned non-chat activity ingestion and transaction context for both stages."""
import json
import time
from pydantic import BaseModel,ConfigDict,Field


def migrate(db):
    # SQLite rebuild is necessary to remove the legacy NOT NULL session FK.
    with db.connect() as c:
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=10').fetchone():return
        c.execute('PRAGMA foreign_keys=OFF');c.execute('BEGIN IMMEDIATE')
        try:
            if c.execute('SELECT 1 FROM memory_migrations WHERE version=10').fetchone():
                c.rollback();return
            triggers=[(r[0],r[1]) for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'")]
            views=[(r[0],r[1]) for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='view'")]
            indexes=[r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name='memory_l0' AND sql IS NOT NULL")]
            for name,_ in triggers:c.execute('DROP TRIGGER "'+name+'"')
            for name,_ in views:c.execute('DROP VIEW "'+name+'"')
            c.execute('''CREATE TABLE memory_l0_new(id INTEGER PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),
                session_id TEXT REFERENCES sessions(id),kind TEXT NOT NULL,source_id INTEGER NOT NULL,
                agent TEXT NOT NULL,payload TEXT NOT NULL,eligible INTEGER NOT NULL DEFAULT 1,created REAL NOT NULL,
                UNIQUE(kind,source_id))''')
            c.execute('INSERT INTO memory_l0_new SELECT * FROM memory_l0');c.execute('DROP TABLE memory_l0')
            c.execute('ALTER TABLE memory_l0_new RENAME TO memory_l0')
            for _,sql in views:c.execute(sql)
            for sql in indexes:c.execute(sql)
            for _,sql in triggers:c.execute(sql)
            c.execute('''CREATE TABLE IF NOT EXISTS memory_activity_sources(id INTEGER PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),
                source TEXT NOT NULL,source_key TEXT NOT NULL,payload_json TEXT NOT NULL,
                created_at REAL NOT NULL,UNIQUE(user_id,source,source_key))''')
            c.execute('''CREATE TRIGGER IF NOT EXISTS transaction_l0_capture AFTER INSERT ON transactions BEGIN
                INSERT OR IGNORE INTO memory_activity_sources(user_id,source,source_key,payload_json,created_at)
                    VALUES(new.user_id,'transactions',new.id,json_object('category',new.category,'occurred_on',new.occurred_on,
                    'amount_minor',new.amount_minor,'currency',new.currency),new.created);
                INSERT OR IGNORE INTO memory_l0(user_id,kind,source_id,agent,payload,created)
                    SELECT user_id,'external',id,'transactions',payload_json,created_at FROM memory_activity_sources
                    WHERE user_id=new.user_id AND source='transactions' AND source_key=new.id; END''')
            if c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Activity migration foreign-key violation')
            c.execute('INSERT INTO memory_migrations VALUES(10,?)',(time.time(),));c.commit()
        except BaseException:c.rollback();raise
        finally:c.execute('PRAGMA foreign_keys=ON')


class Activity(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    source:str=Field(min_length=1,max_length=80)
    source_key:str=Field(min_length=1,max_length=160)
    payload:dict


def ingest(db,user,**kwargs):
    from ..memory import SECRET
    value=Activity.model_validate(kwargs);body=json.dumps(value.payload,ensure_ascii=False,allow_nan=False)
    if len(body)>16000 or SECRET.search(body):raise ValueError('Activity payload exceeds policy')
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if not c.execute('SELECT 1 FROM users WHERE id=?',(user,)).fetchone():raise LookupError('Unknown owner')
        old=c.execute('SELECT * FROM memory_activity_sources WHERE user_id=? AND source=? AND source_key=?',
            (user,value.source,value.source_key)).fetchone()
        if old and json.loads(old['payload_json'])!=value.payload:raise ValueError('Idempotency key reused with different activity')
        c.execute('INSERT OR IGNORE INTO memory_activity_sources(user_id,source,source_key,payload_json,created_at) VALUES(?,?,?,?,?)',
            (user,value.source,value.source_key,body,time.time()))
        source=c.execute('SELECT * FROM memory_activity_sources WHERE user_id=? AND source=? AND source_key=?',
            (user,value.source,value.source_key)).fetchone()
        c.execute("INSERT OR IGNORE INTO memory_l0(user_id,kind,source_id,agent,payload,created) VALUES(?,'external',?,?,?,?)",
            (user,source['id'],value.source,body,source['created_at']))
        return {'episode_id':c.execute("SELECT id FROM memory_l0 WHERE kind='external' AND source_id=?",(source['id'],)).fetchone()[0],
            'duplicate':bool(old)}


def transaction_context(db,user):
    rows=db.rows('''SELECT category,currency,COUNT(*) transaction_count,SUM(amount_minor) amount_minor,
        MIN(occurred_on) period_start,MAX(occurred_on) period_end FROM transactions WHERE user_id=?
        GROUP BY category,currency ORDER BY category,currency''',(user,))
    return {'source':'transaction_ledger','snapshot_at':time.time(),'category_totals':rows,
        'instruction':'Observed activity only. Spending totals do not establish cuisine, venue or durable preferences.'}
