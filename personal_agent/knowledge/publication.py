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


def _sync(c,shadow,table,where,args,transform=lambda r:r,replace_owned=False):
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
        current=c.execute('SELECT * FROM '+table+' WHERE '+clause,k).fetchone()
        if current:
            # Rows selected by another owner must never be overwritten by ID.
            if k not in existing and 'user_id' in columns:
                if not replace_owned or current['user_id']!=row['user_id']:raise ValueError('Foreign publication ID collision')
            nonpk=[col for col in columns if col not in pk]
            c.execute('UPDATE '+table+' SET '+','.join(col+'=?' for col in nonpk)+' WHERE '+clause,[row[col] for col in nonpk]+list(k))
        else:c.execute('INSERT INTO '+table+'('+','.join(columns)+') VALUES('+','.join('?' for _ in columns)+')',values)


def publish(db,shadow,user,job,baseline,lease,payloads=None,deferred=None):
    from .storage import StorageDesign,worker_lease
    from .cadence import completed
    mapping={}
    def remap(value,field=''):
        if field=='source_fact' and isinstance(value,int):
            return int(mapping.get('fact:'+str(value),'fact:'+str(value)).split(':')[1])
        if isinstance(value,str):
            if field in {'id','note_id','note_ids','dependency_note_ids'} and value in mapping:return mapping[value]
            if field in {'note_ids','edge_ids','payload'} and value.startswith(('[','{')):
                try:
                    original=json.loads(value);updated=remap(original,field)
                    return json.dumps(updated,ensure_ascii=False) if updated!=original else value
                except ValueError:pass
        if isinstance(value,list):return [remap(x,field) for x in value]
        if isinstance(value,dict):return {mapping.get(k,k):remap(v,k) for k,v in value.items()}
        return value
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE');c.execute('PRAGMA defer_foreign_keys=ON')
        StorageDesign.guard(c,user,job)
        current=c.execute('SELECT memory_version,memory_opt_in_after FROM users WHERE id=?',(user,)).fetchone()
        if tuple(current)!=baseline['user']:raise ValueError('A newer user correction invalidated the learning snapshot')
        if private_revision(c,user)!=baseline['private_revision']:raise ValueError('Published memory changed during learning')
        if c.execute('SELECT MAX(id) FROM ontology_versions').fetchone()[0]!=baseline['ontology']:raise ValueError('Ontology changed during learning')
        facade=PublishingDatabase(db,c)
        stage=c.execute('SELECT stage FROM memory_dream_runs WHERE id=?',(job,)).fetchone()[0]
        if stage=='D2':
            wanted={(r['source_message'],r['memory_key'],r['text']) for r in shadow.execute(
                "SELECT * FROM facts WHERE user_id=? AND status='active'",(user,))}
            for row in c.execute("SELECT * FROM facts WHERE user_id=? AND status='active'",(user,)).fetchall():
                if (row['source_message'],row['memory_key'],row['text']) not in wanted:
                    c.execute("UPDATE facts SET status='superseded' WHERE id=? AND user_id=?",(row['id'],user))
        # Preserve private extraction/consolidation child lineage before rows
        # referencing those run IDs are published.
        for row in shadow.execute('SELECT * FROM memory_dream_runs WHERE user_id=? AND substr(id,1,?)=?',
                (user,len(job)+1,job+':')):
            columns=list(row.keys())
            c.execute('INSERT OR IGNORE INTO memory_dream_runs('+','.join(columns)+') VALUES('+','.join('?' for _ in columns)+')',tuple(row))
        # Allocate new fact IDs in the live DB, so another user's concurrent fact
        # insert cannot collide with an ID allocated by the private snapshot.
        for f in shadow.execute("SELECT * FROM facts WHERE user_id=? AND status='active'",(user,)).fetchall():
            prior=c.execute('SELECT * FROM facts WHERE id=? AND user_id=?',(f['id'],user)).fetchone()
            if prior and dict(prior)==dict(f):continue
            fid,_=facade.put_fact(user,f['text'],f['source_message'],f['memory_key'],importance=f['importance'],evidence=f['evidence'],origin=f['origin'],conn=c)
            mapping['fact:'+str(f['id'])]='fact:'+str(fid)
        def note(row):
            return remap(row)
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
        # A recovered source may still have a legacy review from a failed run.
        # Replace that owned row with the newly validated, committed review;
        # keep the generic foreign-owner collision protection everywhere else.
        _sync(c,shadow,'memory_episode_reviews','user_id=? AND run_id=?',(user,job),remap,replace_owned=True)
        _sync(c,shadow,'memory_graph_reviews','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_dream_proposals','run_id=?',(job,),remap)
        _sync(c,shadow,'ontology_proposals','user_id=? AND run_id=?',(user,job),remap)
        _sync(c,shadow,'memory_l3','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_l3_insights','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_transaction_sources','user_id=?',(user,),remap)
        _sync(c,shadow,'memory_l3_summaries','user_id=?',(user,),remap)
        c.execute('UPDATE memory_l3_summaries SET memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE user_id=?',(user,user))
        if stage=='D2':
            for day in shadow.execute('SELECT day,projected_at FROM transaction_days WHERE user_id=? AND projected_at IS NOT NULL',(user,)):
                c.execute('UPDATE transaction_days SET projected_at=? WHERE user_id=? AND day=?',(day['projected_at'],user,day['day']))
        # Profile validation is reused against live accepted evidence before it
        # is made visible; all updates remain in this single transaction.
        profile=c.execute('SELECT * FROM memory_l3 WHERE user_id=?',(user,)).fetchone()
        if profile:
            c.execute('UPDATE memory_l3 SET memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE user_id=?',(user,user))
            from .storage import publish_summaries
            publish_summaries(c,user,job)
        stage=c.execute('SELECT stage FROM memory_dream_runs WHERE id=?',(job,)).fetchone()[0]
        inputs=c.execute('SELECT * FROM memory_run_inputs WHERE run_id=?',(job,)).fetchone()
        if stage=='D2' and inputs:
            # The D2 cutoff is fixed. D1 work beyond it must be picked up again
            # against this newly published baseline, not silently marked covered.
            c.execute('''DELETE FROM memory_episode_reviews WHERE user_id=? AND episode_id IN
                (SELECT episode_id FROM memory_l0_records WHERE user_id=? AND ingest_sequence>?)''',
                (user,user,inputs['through_sequence']))
            c.execute('UPDATE memory_active_registry SET light_processed_sequence=? WHERE user_id=?',
                (inputs['through_sequence'],user))
        c.execute("UPDATE memory_dream_runs SET state='completed',completed=?,error=NULL,memory_version=(SELECT memory_version FROM users WHERE id=?) WHERE id=?",(time.time(),user,job))
        stats=shadow.execute('SELECT nodes_created,edges_created FROM memory_dreaming_execution WHERE run_id=?',(job,)).fetchone()
        c.execute('UPDATE memory_dreaming_execution SET nodes_created=?,edges_created=? WHERE run_id=?',(*stats,job))
        StorageDesign.complete(c,user,job)
        if stage=='D2' and inputs:
            # Replay reviews were produced by private extraction child jobs;
            # attach their exact source coverage to this committed live run.
            for r in shadow.execute('''SELECT v.* FROM memory_episode_reviews v JOIN memory_l0_records e
                ON e.episode_id=v.episode_id WHERE v.user_id=? AND e.ingest_sequence>? AND e.ingest_sequence<=?''',
                (user,inputs['from_sequence'],inputs['through_sequence'])):
                c.execute('INSERT OR REPLACE INTO memory_episode_reviews VALUES(?,?,?,?,?,?,?,?,?)',
                    tuple(job if k=='run_id' else remap(r[k],k) for k in r.keys()))
            from .versions import retain_baseline
            retain_baseline(c,user,job,inputs['through_sequence'])
        if payloads is not None:
            from .versions import commit,register
            for row in shadow.execute('SELECT * FROM memory_context_catalog WHERE user_id=?',(user,)):
                register(c,user,json.loads(row['state_json']),row['retrieval_query'])
            through=(inputs['through_sequence'] if stage=='D2' and inputs else
                c.execute('SELECT light_processed_sequence FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()[0])
            # Fact IDs allocated in the private database can change on commit.
            payloads=remap(payloads)
            commit(c,db,user,payloads,through,stage,job,deferred)
        deep_complete=True
        if stage=='D2':
            from ..layered_memory import MemoryStore
            from .cadence import graph_pending
            from types import SimpleNamespace
            target=c.execute('SELECT daily_target FROM memory_learning_cycles WHERE user_id=?',(user,)).fetchone()[0]
            deep_complete=not graph_pending(SimpleNamespace(db=facade,store=MemoryStore(facade)),user,target)
        if stage=='D1' or deep_complete:completed(c,user,stage)
        if stage=='D1' and inputs:
            from .cadence import pending_through
            if pending_through(facade,user,inputs['catchup_target']):
                c.execute('UPDATE memory_learning_cycles SET next_light_at=? WHERE user_id=?',(time.time(),user))
        c.execute("UPDATE memory_note_inbox SET state='reviewed' WHERE user_id=? AND source_message IN (SELECT e.source_id FROM memory_episode_reviews v JOIN memory_l0 e ON e.id=v.episode_id WHERE v.run_id=?)",(user,job))
        c.execute('DELETE FROM memory_context_cache WHERE user_id=?',(user,))
        c.execute('UPDATE memory_active_registry SET context_version=context_version+1 WHERE user_id=?',(user,))
        if stage=='D2' and deep_complete:
            from .agent_memory import contribute
            contribute(facade,user,job)


async def run_snapshot(agent,user,stage,job,episode_ids=None,note_ids=None,through_sequence=None):
    """Incoming chat turns do not block learning; corrections invalidate stale work."""
    from ..dreaming_agents import DreamingAgent
    from .storage import StorageDesign,worker_lease
    from .repository import SQLiteRepository
    from .writer import MemoryWriter
    from .graph import GraphEngine
    from .ontology import OntologyManager
    db=agent.db;store=agent.store
    store.drain(limit=5000)
    existing=db.one('SELECT state,attempts FROM memory_dream_runs WHERE id=? AND user_id=?',(job,user))
    if existing and existing['state']=='completed':return {'status':'already_completed'}
    if existing and existing['attempts']>=3:
        raise RuntimeError('Dreaming retry budget exhausted; schedule a recovery generation')
    from .cadence import pending_through
    cycle=db.one('SELECT daily_target,daily_day,deep_day FROM memory_learning_cycles WHERE user_id=?',(user,))
    latest=db.one('SELECT latest_committed_sequence FROM memory_active_registry WHERE user_id=?',(user,))['latest_committed_sequence']
    target=(through_sequence if through_sequence is not None else cycle['daily_target']
        if stage=='D2' and cycle and cycle['daily_day'] and cycle['deep_day']!=cycle['daily_day'] else latest)
    if not isinstance(target,int) or not 0<=target<=latest:raise ValueError('Invalid learning cutoff')
    catchup_target=target
    if stage=='D2' and pending_through(db,user,target):raise ValueError('D2 requires successful D1 catch-up for this user')
    if stage=='D1' and episode_ids is None:
        episode_ids=[e['id'] for e in store.episodes(user,limit=1000) if db.one(
            'SELECT ingest_sequence FROM memory_l0_records WHERE episode_id=?',(e['id'],))['ingest_sequence']<=target][:12]
    captured=store.snapshot(user,stage,job,episode_ids,note_ids)
    if stage=='D1':episode_ids=[e['id'] for e in captured['episodes']]
    storage=StorageDesign(db);lease=storage.acquire(user,job)
    token=worker_lease.set((job,lease))
    db.execute("UPDATE memory_dream_runs SET attempts=attempts+1,state='running',error=NULL WHERE id=?",(job,))
    try:
        from .versions import retain_baseline,processed_frontier
        with db.connect() as c:
            c.execute('BEGIN IMMEDIATE');StorageDesign.guard(c,user,job)
            prior=c.execute('SELECT * FROM memory_stage_baselines WHERE user_id=?',(user,)).fetchone()
            if not prior:
                through=processed_frontier(c,user)
                retain_baseline(c,user,None,through,'migration_bootstrap')
                prior=c.execute('SELECT * FROM memory_stage_baselines WHERE user_id=?',(user,)).fetchone()
            if stage=='D1':
                r=c.execute('SELECT to_sequence FROM memory_dreaming_execution WHERE run_id=?',(job,)).fetchone()
                start=processed_frontier(c,user)
                target=r[0] if episode_ids and r and r[0] is not None else start
                latest_run=c.execute("SELECT id FROM memory_dream_runs WHERE user_id=? AND state='completed' AND stage IN ('D1','D2') ORDER BY completed DESC,id DESC LIMIT 1",(user,)).fetchone()
                baseline_run=latest_run[0] if latest_run else None;baseline_kind='latest_working_state'
            else:
                start=prior['through_sequence'];baseline_run=prior['run_id'];baseline_kind=prior['kind']
            target=max(target,prior['through_sequence']) if stage=='D2' else target
            c.execute('INSERT OR IGNORE INTO memory_run_inputs VALUES(?,?,?,?,?,?,?,?)',
                (job,user,stage,start,target,baseline_run,baseline_kind,catchup_target))
            target=c.execute('SELECT through_sequence FROM memory_run_inputs WHERE run_id=?',(job,)).fetchone()[0]
        async def heartbeat():
            while True:
                await asyncio.sleep(30)
                with db.connect() as c:
                    c.execute('BEGIN IMMEDIATE');StorageDesign.guard(c,user,job)
        heartbeat_task=asyncio.create_task(heartbeat())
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
            if stage=='D2':
                from .versions import restore_baseline
                restore_baseline(shadow,user)
                # Reuse the existing extraction/graph/profile validators. Raw
                # replay is confined to this private DB and fixed D2 interval.
                batch_number=0
                while True:
                    raw=[e['id'] for e in worker.store.episodes(user,limit=1000) if shadow.one(
                        'SELECT ingest_sequence FROM memory_l0_records WHERE episode_id=?',(e['id'],))['ingest_sequence']<=target][:12]
                    if not raw:break
                    child=job+':replay:'+str(batch_number);batch_number+=1
                    await worker._run(user,'D1',child,raw)
                # D2's graph batches are selected from the restored/replayed
                # state, not live D1 note IDs captured before restoration.
                note_ids=None
            result=await worker._run(user,stage,job,episode_ids,note_ids)
            if stage=='D2':
                batch_number=0
                while worker.store.consolidation_notes(user,limit=1):
                    before_notes=[r['id'] for r in worker.store.consolidation_notes(user,limit=1000)]
                    batch_number+=1
                    await worker._run(user,'D2',job+':consolidate:'+str(batch_number))
                    if before_notes==[r['id'] for r in worker.store.consolidation_notes(user,limit=1000)]:
                        raise RuntimeError('D2 consolidation made no progress')
                # Existing ledger→L1/L2/L3 projection participates in the same
                # atomic D2 publication and retained baseline, not a later race.
                if shadow.one('SELECT 1 FROM transaction_users WHERE user_id=? AND enabled=1',(user,)):
                    from .transactions import Transactions
                    from datetime import datetime
                    from zoneinfo import ZoneInfo
                    from .. import config
                    settings=shadow.one('SELECT timezone FROM memory_user_settings WHERE user_id=?',(user,))
                    day=datetime.now(ZoneInfo(settings['timezone'] if settings else config.TIMEZONE)).date().isoformat()
                    ledger=Transactions(shadow);ledger.ensure_ontology();ledger._publish_memories(user,day)
            from .engine import KnowledgeService
            from .versions import build_learning_payloads
            version_kernel=KnowledgeService(shadow,client=agent.client,identity_model=getattr(agent,'identity_model',None),
                selector_model=getattr(agent,'selector_model',None))
            payloads,deferred=await build_learning_payloads(version_kernel,user)
            worker_lease.set((job,lease))
            def commit():
                with shadow.connect() as snapshot:publish(db,snapshot,user,job,baseline,lease,payloads,deferred)
            await asyncio.to_thread(commit)
            return {**result,'published':True,'source_watermark':db.one('SELECT source_watermark FROM memory_dream_runs WHERE id=?',(job,))['source_watermark']}
    except BaseException as exc:
        controlled={'Published memory changed during learning':'private_state_conflict',
            'Ontology changed during learning':'ontology_conflict',
            'A newer user correction invalidated the learning snapshot':'consent_conflict',
            'Stale dreaming lease; writes rejected':'lease_expired',
            'Stale dreaming fencing token; writes rejected':'stale_worker',
            'Dreaming model-call budget exhausted':'model_call_budget',
            'Graph review made no progress after four repair attempts':'graph_review_stalled',
            'Extraction coverage incomplete; omitted sources remain pending':'extraction_coverage',
            'Dreaming agent did not finish its review':'review_incomplete',
            'Memory snapshots incomplete; retry learning publication':'snapshot_incomplete'}
        code=controlled.get(str(exc),type(exc).__name__)
        worker_lease.set((job,lease));storage.release_failed(user,job,lease,code)
        raise
    finally:
        if 'heartbeat_task' in locals():
            heartbeat_task.cancel();await asyncio.gather(heartbeat_task,return_exceptions=True)
        worker_lease.reset(token)
