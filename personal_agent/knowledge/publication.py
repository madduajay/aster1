"""Run LLM consolidation off-line against a snapshot; publish its delta atomically."""
import json
import asyncio
import hashlib
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from ..db import Database


class TransactionConnection:
    """Existing validators may nest transactions; publication owns the outer one."""
    def __init__(self,connection):self.connection=connection
    def execute(self,sql,*args):
        if sql.strip().upper().startswith('BEGIN'):return self.connection.execute('SELECT 1')
        return self.connection.execute(sql,*args)
    def __getattr__(self,name):return getattr(self.connection,name)


class PublishingDatabase(Database):
    def __init__(self,source,connection):self.path=source.path;self.connection=TransactionConnection(connection)
    @contextmanager
    def connect(self):yield self.connection


def _rows(c,table,where,args):return [dict(r) for r in c.execute('SELECT * FROM '+table+' WHERE '+where,args)]


def private_revision(c,user):
    """Compare private state, not cache epochs changed by other users' aggregates."""
    state={}
    for table in ['facts','memory_l1','memory_l1_embeddings','memory_l2_entities','memory_l2_edges','memory_l3','memory_l3_insights','memory_user_settings']:
        state[table]=_rows(c,table,'user_id=?',(user,))
    state['metadata']=_rows(c,'memory_l1_metadata','note_id IN (SELECT id FROM memory_l1 WHERE user_id=?)',(user,))
    state['exclusions']=[tuple(r) for r in c.execute('SELECT x.* FROM context_exclusions x JOIN messages m ON m.id=x.message_id JOIN sessions s ON s.id=m.session_id WHERE s.user_id=? ORDER BY x.message_id',(user,))]
    state['floors']=[tuple(r) for r in c.execute('SELECT id,context_floor FROM sessions WHERE user_id=? AND context_floor>0 ORDER BY id',(user,))]
    for key in state:
        state[key]=sorted(state[key],key=lambda row:json.dumps(row,sort_keys=True,default=lambda b:b.hex()))
    return hashlib.sha256(json.dumps(state,sort_keys=True,default=lambda b:b.hex()).encode()).hexdigest()


def _sync(c,shadow,table,where,args,transform=lambda r:r):
    """Publish only changed rows; foreign-key checks are deferred until commit."""
    info=c.execute('PRAGMA table_info('+table+')').fetchall()
    columns=[r['name'] for r in info];pk=[r['name'] for r in sorted(info,key=lambda r:r['pk']) if r['pk']]
    if not pk:raise ValueError('Publication table lacks a primary key')
    key=lambda row:tuple(row[k] for k in pk)
    existing={key(r):r for r in _rows(c,table,where,args)}
    wanted={key(v):v for r in _rows(shadow,table,where,args) for v in [transform(r)]}
    clause=' AND '.join(k+'=?' for k in pk)
    for k in existing.keys()-wanted.keys():c.execute('DELETE FROM '+table+' WHERE '+clause,k)
    for k,row in wanted.items():
        if existing.get(k)==row:continue
        values=[row[col] for col in columns]
        if c.execute('SELECT 1 FROM '+table+' WHERE '+clause,k).fetchone():
            # Rows selected by another owner must never be overwritten by ID.
            if k not in existing and 'user_id' in columns:raise ValueError('Foreign publication ID collision')
            nonpk=[col for col in columns if col not in pk]
            c.execute('UPDATE '+table+' SET '+','.join(col+'=?' for col in nonpk)+' WHERE '+clause,[row[col] for col in nonpk]+list(k))
        else:c.execute('INSERT INTO '+table+'('+','.join(columns)+') VALUES('+','.join('?' for _ in columns)+')',values)


def publish(db,shadow,user,job,baseline,lease):
    from .storage import StorageDesign,worker_lease
    from .cadence import completed
    mapping={}
    def remap(value,field=''):
        if isinstance(value,str):
            if field in {'id','note_id','note_ids','dependency_note_ids'} and value in mapping:return mapping[value]
            if field in {'note_ids','edge_ids','payload'} and value.startswith(('[','{')):
                try:
                    original=json.loads(value);updated=remap(original,field)
                    return json.dumps(updated,ensure_ascii=False) if updated!=original else value
                except ValueError:pass
        if isinstance(value,list):return [remap(x,field) for x in value]
        if isinstance(value,dict):return {k:remap(v,k) for k,v in value.items()}
        return value
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE');c.execute('PRAGMA defer_foreign_keys=ON')
        StorageDesign.guard(c,user,job)
        current=c.execute('SELECT memory_version,memory_opt_in_after FROM users WHERE id=?',(user,)).fetchone()
        if tuple(current)!=baseline['user']:raise ValueError('A newer user correction invalidated the learning snapshot')
        if private_revision(c,user)!=baseline['private_revision']:raise ValueError('Published memory changed during learning')
        if c.execute('SELECT MAX(id) FROM ontology_versions').fetchone()[0]!=baseline['ontology']:raise ValueError('Ontology changed during learning')
        facade=PublishingDatabase(db,c)
        # Allocate new fact IDs in the live DB, so another user's concurrent fact
        # insert cannot collide with an ID allocated by the private snapshot.
        for f in shadow.execute("SELECT * FROM facts WHERE user_id=? AND status='active'",(user,)).fetchall():
            prior=c.execute('SELECT * FROM facts WHERE id=? AND user_id=?',(f['id'],user)).fetchone()
            if prior and dict(prior)==dict(f):continue
            fid,_=facade.put_fact(user,f['text'],f['source_message'],f['memory_key'],importance=f['importance'],evidence=f['evidence'],origin=f['origin'],conn=c)
            mapping['fact:'+str(f['id'])]='fact:'+str(fid)
        def note(row):
            row=remap(row)
            if row['source_fact'] is not None:
                row['source_fact']=int(mapping.get('fact:'+str(row['source_fact']),'fact:'+str(row['source_fact'])).split(':')[1])
            return row
        for row in shadow.execute('SELECT * FROM ontology_versions WHERE id>? ORDER BY id',(baseline['ontology'],)).fetchall():
            c.execute('INSERT INTO ontology_versions VALUES(?,?,?,?,?)',tuple(row))
            from .storage import normalize_ontology
            normalize_ontology(c,row)
        _sync(c,shadow,'memory_l1','user_id=?',(user,),note)
        for table,key in [('memory_l1_metadata','note_id'),('memory_l1_sources','note_id')]:
            _sync(c,shadow,table,key+' IN (SELECT id FROM memory_l1 WHERE user_id=?)',(user,),remap)
        _sync(c,shadow,'memory_l1_embeddings','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_l2_entities','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_l2_node_metadata','entity_id IN (SELECT id FROM memory_l2_entities WHERE user_id=?)',(user,),remap)
        _sync(c,shadow,'memory_l2_edges','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_l2_evidence','edge_id IN (SELECT id FROM memory_l2_edges WHERE user_id=?)',(user,),remap)
        _sync(c,shadow,'memory_episode_reviews','user_id=? AND run_id=?',(user,job),remap)
        _sync(c,shadow,'memory_graph_reviews','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_dream_proposals','run_id=?',(job,),remap)
        _sync(c,shadow,'ontology_proposals','user_id=? AND run_id=?',(user,job),remap)
        _sync(c,shadow,'memory_l3','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_l3_insights','user_id=?',(user,),remap)
        # Profile validation is reused against live accepted evidence before it
        # is made visible; all updates remain in this single transaction.
        profile=c.execute('SELECT * FROM memory_l3 WHERE user_id=?',(user,)).fetchone()
        if profile:
            c.execute('UPDATE memory_l3 SET memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE user_id=?',(user,user))
            from .storage import publish_summaries
            publish_summaries(c,user,job)
        stage=c.execute('SELECT stage FROM memory_dream_runs WHERE id=?',(job,)).fetchone()[0]
        c.execute("UPDATE memory_dream_runs SET state='completed',completed=?,error=NULL,memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE id=?",(time.time(),user,job))
        stats=shadow.execute('SELECT nodes_created,edges_created FROM memory_dreaming_execution WHERE run_id=?',(job,)).fetchone()
        c.execute('UPDATE memory_dreaming_execution SET nodes_created=?,edges_created=? WHERE run_id=?',(*stats,job))
        StorageDesign.complete(c,user,job)
        deep_complete=True
        if stage=='D2':
            from ..layered_memory import MemoryStore
            from .cadence import graph_pending
            from types import SimpleNamespace
            target=c.execute('SELECT daily_target FROM memory_learning_cycles WHERE user_id=?',(user,)).fetchone()[0]
            deep_complete=not graph_pending(SimpleNamespace(db=facade,store=MemoryStore(facade)),user,target)
        if stage=='D1' or deep_complete:completed(c,user,stage)
        c.execute("UPDATE memory_note_inbox SET state='reviewed' WHERE user_id=? AND source_message IN (SELECT e.source_id FROM memory_episode_reviews v JOIN memory_l0 e ON e.id=v.episode_id WHERE v.run_id=?)",(user,job))
        c.execute('DELETE FROM memory_context_cache WHERE user_id=?',(user,))
        c.execute('UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id=?',(user,))
        if stage=='D2' and deep_complete:
            from .agent_memory import contribute
            contribute(facade,user,job)


async def run_snapshot(agent,user,stage,job,episode_ids=None,note_ids=None):
    """Incoming chat turns do not block learning; corrections invalidate stale work."""
    from ..dreaming_agents import DreamingAgent
    from .storage import StorageDesign,worker_lease
    from .repository import SQLiteRepository
    from .writer import MemoryWriter
    from .graph import GraphEngine
    from .ontology import OntologyManager
    db=agent.db;store=agent.store
    existing=db.one('SELECT state FROM memory_dream_runs WHERE id=? AND user_id=?',(job,user))
    if existing and existing['state']=='completed':return {'status':'already_completed'}
    store.snapshot(user,stage,job,episode_ids,note_ids)
    storage=StorageDesign(db);lease=storage.acquire(user,job)
    token=worker_lease.set((job,lease))
    db.execute("UPDATE memory_dream_runs SET attempts=attempts+1,state='running',error=NULL WHERE id=?",(job,))
    try:
        with tempfile.TemporaryDirectory(prefix='aster-learning-') as temp:
            path=Path(temp)/'snapshot.sqlite'
            def backup():
                with db.connect() as source,sqlite3.connect(path) as target:source.backup(target)
                path.chmod(0o600)
            await asyncio.to_thread(backup)
            shadow=Database.__new__(Database);shadow.path=path
            shadow.execute('UPDATE memory_active_registry SET lease_expires_at=0 WHERE user_id=?',(user,))
            shadow.execute('UPDATE memory_dream_runs SET attempts=MAX(0,attempts-1) WHERE id=?',(job,))
            # Use the copy's baseline, not a value that could have changed after backup.
            baseline={'user':tuple(shadow.one('SELECT memory_version,memory_opt_in_after FROM users WHERE id=?',(user,)).values()),'ontology':shadow.one('SELECT MAX(id) v FROM ontology_versions')['v'],'context_revision':shadow.one('SELECT context_version FROM memory_active_registry WHERE user_id=?',(user,))['context_version']}
            with shadow.connect() as initial:baseline['private_revision']=private_revision(initial,user)
            worker=DreamingAgent(shadow,agent.model,agent.client);worker._checkpoint_root=db.path.parent
            if hasattr(agent,'writer'):
                repo=SQLiteRepository(shadow)
                worker.writer=MemoryWriter(repo,agent.model,None)
                worker.graph_engine=GraphEngine(repo);worker.ontology_manager=OntologyManager(repo)
            result=await worker._run(user,stage,job,episode_ids,note_ids)
            worker_lease.set((job,lease))
            def commit():
                with shadow.connect() as snapshot:publish(db,snapshot,user,job,baseline,lease)
            await asyncio.to_thread(commit)
            return {**result,'published':True,'source_watermark':db.one('SELECT source_watermark FROM memory_dream_runs WHERE id=?',(job,))['source_watermark']}
    except BaseException as exc:
        worker_lease.set((job,lease));storage.release_failed(user,job,lease,type(exc).__name__)
        raise
    finally:worker_lease.reset(token)
