"""Scoped SQLite hot-memory cache with fixed TTL and transactional invalidation."""
import json
import time
from dataclasses import dataclass
from ..layered_memory import digest

SCHEMA_VERSION=3
TTL_SECONDS=360
MISS=object()


def migrate(db):
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM memory_migrations WHERE version=?',(SCHEMA_VERSION,)).fetchone():return
        columns={r['name'] for r in c.execute('PRAGMA table_info(memory_active_registry)')}
        if 'context_version' not in columns:c.execute('ALTER TABLE memory_active_registry ADD COLUMN context_version INTEGER NOT NULL DEFAULT 0')
        c.execute('''CREATE TABLE IF NOT EXISTS memory_context_cache(
            cache_key TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,agent TEXT NOT NULL,kind TEXT NOT NULL,
            payload_json TEXT NOT NULL,memory_revision INTEGER NOT NULL,ontology_version INTEGER NOT NULL,
            created_at REAL NOT NULL,expires_at REAL NOT NULL,last_accessed_at REAL NOT NULL,hit_count INTEGER NOT NULL DEFAULT 0)''')
        c.execute('CREATE INDEX IF NOT EXISTS memory_context_cache_expiry ON memory_context_cache(expires_at)')
        c.execute('CREATE INDEX IF NOT EXISTS memory_context_cache_scope ON memory_context_cache(user_id,session_id,agent,kind)')
        def invalidate(owner):
            return f'DELETE FROM memory_context_cache WHERE user_id={owner}; UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id={owner};'
        # Invalidation is in the same transaction as the change. UPDATE triggers
        # ignore no-op sync/upserts so normal reads do not destroy warm entries.
        owned={name:'user_id' for name in ('facts','memory_l1','memory_l1_embeddings','memory_l2_entities','memory_l2_edges',
            'memory_l3','memory_l3_insights','memory_l3_summaries','memory_profiles','memory_user_settings')}
        related={'memory_l1_metadata':('memory_l1','note_id','id'),'memory_l1_sources':('memory_l1','note_id','id'),
            'memory_l2_evidence':('memory_l2_edges','edge_id','id'),'memory_l2_node_metadata':('memory_l2_entities','entity_id','id')}
        for table in (*owned,*related):
            cols=[r['name'] for r in c.execute('PRAGMA table_info('+table+')')]
            for event in ('INSERT','UPDATE','DELETE'):
                rows=['old','new'] if event=='UPDATE' else ['old' if event=='DELETE' else 'new']
                body=''
                for row in rows:
                    if table in owned:owner=f'{row}.{owned[table]}'
                    else:
                        parent,foreign,key=related[table]
                        owner=f'(SELECT user_id FROM {parent} WHERE {key}={row}.{foreign})'
                    body+=invalidate(owner)
                when=' WHEN '+ ' OR '.join(f'old.{col} IS NOT new.{col}' for col in cols) if event=='UPDATE' else ''
                c.execute(f'CREATE TRIGGER IF NOT EXISTS context_cache_{table}_{event.lower()} AFTER {event} ON {table}{when} BEGIN {body} END')
        for table in ('ontology_versions','memory_ontology_entities','memory_ontology_relationships','memory_ontology_rules','memory_ontology_registry','memory_ontology_current'):
            cols=[r['name'] for r in c.execute('PRAGMA table_info('+table+')')]
            for event in ('INSERT','UPDATE','DELETE'):
                when=' WHEN '+ ' OR '.join(f'old.{col} IS NOT new.{col}' for col in cols) if event=='UPDATE' else ''
                c.execute(f'CREATE TRIGGER IF NOT EXISTS context_cache_{table}_{event.lower()} AFTER {event} ON {table}{when} BEGIN DELETE FROM memory_context_cache; UPDATE memory_active_registry SET context_version=context_version+1; END')
        c.execute('''CREATE TRIGGER IF NOT EXISTS context_cache_user_update AFTER UPDATE OF memory_version,memory_opt_in_after ON users
            WHEN old.memory_version IS NOT new.memory_version OR old.memory_opt_in_after IS NOT new.memory_opt_in_after
            BEGIN DELETE FROM memory_context_cache WHERE user_id=new.id;
            UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id=new.id; END''')
        c.execute('''CREATE TRIGGER IF NOT EXISTS context_cache_session_update AFTER UPDATE OF context_floor,user_id ON sessions
            WHEN old.context_floor IS NOT new.context_floor OR old.user_id IS NOT new.user_id
            BEGIN DELETE FROM memory_context_cache WHERE user_id IN (old.user_id,new.user_id);
            UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id IN (old.user_id,new.user_id); END''')
        for event in ('INSERT','UPDATE','DELETE'):
            body=''
            for row in (['old','new'] if event=='UPDATE' else ['new' if event=='INSERT' else 'old']):
                owner=f'(SELECT s.user_id FROM messages m JOIN sessions s ON s.id=m.session_id WHERE m.id={row}.message_id)'
                body+=invalidate(owner)
            c.execute(f'CREATE TRIGGER IF NOT EXISTS context_cache_exclusion_{event.lower()} AFTER {event} ON context_exclusions BEGIN {body} END')
        for event in ('UPDATE','DELETE'):
            when=' WHEN old.content IS NOT new.content OR old.session_id IS NOT new.session_id OR old.role IS NOT new.role OR old.created IS NOT new.created' if event=='UPDATE' else ''
            body=invalidate('(SELECT user_id FROM sessions WHERE id=old.session_id)')
            if event=='UPDATE':body+=invalidate('(SELECT user_id FROM sessions WHERE id=new.session_id)')
            c.execute(f'CREATE TRIGGER IF NOT EXISTS context_cache_source_{event.lower()} AFTER {event} ON messages{when} BEGIN {body} END')
        c.execute('INSERT INTO memory_migrations VALUES(?,?)',(SCHEMA_VERSION,time.time()))


class ContextCache:
    def __init__(self,db,clock=None):self.db,self.clock=db,clock or time.time

    @staticmethod
    def key(user,session,agent,kind,identity):
        return digest({'format':1,'user':user,'session':session,'agent':agent,'kind':kind,'identity':identity})

    @staticmethod
    def _scope(c,user,session,agent):
        if agent not in {'harness','travel','dining'}:raise PermissionError('Unknown memory cache client')
        if not c.execute('SELECT 1 FROM users WHERE id=?',(user,)).fetchone():raise LookupError('Unknown memory owner')
        if session and not c.execute('SELECT 1 FROM sessions WHERE id=? AND user_id=?',(session,user)).fetchone():raise LookupError('Conversation not found')

    @staticmethod
    def _generation(c,user):
        return (c.execute('SELECT context_version FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()[0],
                c.execute('SELECT COALESCE(MAX(id),0) FROM ontology_versions').fetchone()[0])

    def generation(self,user):
        with self.db.connect() as c:return self._generation(c,user)

    def get(self,key,user,session,agent,kind):
        now=self.clock()
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self._scope(c,user,session,agent)
            row=c.execute('SELECT * FROM memory_context_cache WHERE cache_key=? AND user_id=? AND session_id IS ? AND agent=? AND kind=?',
                          (key,user,session,agent,kind)).fetchone()
            if not row:return MISS
            if row['expires_at']<=now or (row['memory_revision'],row['ontology_version'])!=self._generation(c,user):
                c.execute('DELETE FROM memory_context_cache WHERE cache_key=?',(key,));return MISS
            try:
                payload=json.loads(row['payload_json'])
                if kind=='context' and (not isinstance(payload,dict) or not {'profile','notes','graph','dependency_note_ids','ontology_version','token_count'}<=payload.keys()):raise ValueError('Invalid cached context')
            except (ValueError,TypeError):
                c.execute('DELETE FROM memory_context_cache WHERE cache_key=?',(key,));return MISS
            c.execute('UPDATE memory_context_cache SET last_accessed_at=?,hit_count=hit_count+1 WHERE cache_key=?',(now,key))
            return payload

    @staticmethod
    def _deadline(c,user,now,horizon=TTL_SECONDS):
        # Time-dependent validity must expire a cache even if no write occurs.
        row=c.execute('''SELECT MIN(value) FROM (
            SELECT m.valid_from value FROM memory_l1_metadata m JOIN memory_l1 n ON n.id=m.note_id WHERE n.user_id=? AND m.valid_from>?
            UNION ALL SELECT m.valid_until FROM memory_l1_metadata m JOIN memory_l1 n ON n.id=m.note_id WHERE n.user_id=? AND m.valid_until>?
            UNION ALL SELECT valid_from FROM memory_l2_edges WHERE user_id=? AND valid_from>?
            UNION ALL SELECT valid_until FROM memory_l2_edges WHERE user_id=? AND valid_until>?
            UNION ALL SELECT expires FROM memory_l3_insights WHERE user_id=? AND expires>?
            UNION ALL SELECT valid_until FROM memory_l3_summaries WHERE user_id=? AND valid_until>?)''',
            (user,now,user,now,user,now,user,now,user,now,user,now)).fetchone()[0]
        return min(now+horizon,row) if row is not None else now+horizon

    def put(self,key,user,session,agent,kind,value,generation):
        payload=json.dumps(value,ensure_ascii=False,allow_nan=False);now=self.clock()
        with self.db.connect() as c:
            c.execute('BEGIN IMMEDIATE');self._scope(c,user,session,agent)
            if generation!=self._generation(c,user):return False
            deadline=self._deadline(c,user,now)
            c.execute('''INSERT INTO memory_context_cache VALUES(?,?,?,?,?,?,?,?,?,?,?,0)
                ON CONFLICT(cache_key) DO UPDATE SET payload_json=excluded.payload_json,memory_revision=excluded.memory_revision,
                ontology_version=excluded.ontology_version,created_at=excluded.created_at,expires_at=excluded.expires_at,
                last_accessed_at=excluded.last_accessed_at,hit_count=0''',
                (key,user,session,agent,kind,payload,*generation,now,deadline,now))
            return True

    def purge(self):
        with self.db.connect() as c:return c.execute('DELETE FROM memory_context_cache WHERE expires_at<=?',(self.clock(),)).rowcount

    def status(self,user):
        now=self.clock()
        row=self.db.one('''SELECT COUNT(*) entries,COALESCE(SUM(expires_at>?),0) live_entries,
            COALESCE(SUM(hit_count),0) hit_count,MIN(expires_at) next_expiry FROM memory_context_cache WHERE user_id=?''',(now,user))
        return {'table':'memory_context_cache','ttl_seconds':TTL_SECONDS,**row}
