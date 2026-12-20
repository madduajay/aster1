"""Immutable user publications, durable contexts and event-level coverage.

The publication counter is deliberately separate from users.memory_version
(consent/correction epoch). SQLite is the local transactional implementation;
the manifest is the single commit point for a distributed repository.
"""
import base64
import asyncio
import json
import time

from ..layered_memory import digest
from .entity_scope import normalize

VERSION = 9
REFRESH_SECONDS = 360
MATERIALIZATION_POLICY = 'versioned_context_v1'


def migrate(db):
    with db.connect() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS memory_context_catalog(
            id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            number INTEGER NOT NULL,identity_key TEXT NOT NULL,state_json TEXT NOT NULL,
            retrieval_query TEXT NOT NULL,created_at REAL NOT NULL,
            UNIQUE(user_id,identity_key),UNIQUE(user_id,number));
        CREATE TABLE IF NOT EXISTS memory_context_bindings(
            session_context_id TEXT NOT NULL REFERENCES memory_session_contexts(id) ON DELETE CASCADE,
            context_id TEXT NOT NULL REFERENCES memory_context_catalog(id) ON DELETE CASCADE,
            PRIMARY KEY(session_context_id,context_id));
        CREATE TABLE IF NOT EXISTS memory_publications(
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,version INTEGER NOT NULL,
            stage TEXT NOT NULL,run_id TEXT,created_at REAL NOT NULL,manifest_json TEXT NOT NULL,
            guard_json TEXT NOT NULL,PRIMARY KEY(user_id,version));
        CREATE TABLE IF NOT EXISTS memory_context_versions(
            user_id TEXT NOT NULL,context_id TEXT NOT NULL REFERENCES memory_context_catalog(id),
            version INTEGER NOT NULL,payload_json TEXT NOT NULL,coverage_json TEXT NOT NULL,
            content_hash TEXT NOT NULL,valid_until REAL NOT NULL,
            PRIMARY KEY(user_id,context_id,version),
            FOREIGN KEY(user_id,version) REFERENCES memory_publications(user_id,version) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS memory_publication_heads(
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,version INTEGER NOT NULL,
            FOREIGN KEY(user_id,version) REFERENCES memory_publications(user_id,version));
        CREATE TABLE IF NOT EXISTS memory_stage_baselines(
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,run_id TEXT,
            kind TEXT NOT NULL,through_sequence INTEGER NOT NULL,snapshot_json TEXT NOT NULL,
            created_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_run_inputs(
            run_id TEXT PRIMARY KEY REFERENCES memory_dream_runs(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id),stage TEXT NOT NULL,
            from_sequence INTEGER NOT NULL,through_sequence INTEGER NOT NULL,
            baseline_run_id TEXT,baseline_kind TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS memory_visibility_epochs(
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,epoch INTEGER NOT NULL DEFAULT 0);
        CREATE TRIGGER IF NOT EXISTS version_source_edit AFTER UPDATE OF content,role,session_id ON messages
            WHEN old.content IS NOT new.content OR old.role IS NOT new.role OR old.session_id IS NOT new.session_id
            BEGIN
            INSERT INTO memory_visibility_epochs SELECT user_id,1 FROM sessions WHERE id=old.session_id
                ON CONFLICT(user_id) DO UPDATE SET epoch=epoch+1;
            INSERT INTO memory_visibility_epochs SELECT user_id,1 FROM sessions WHERE id=new.session_id
                ON CONFLICT(user_id) DO UPDATE SET epoch=epoch+1;
            END;
        CREATE TRIGGER IF NOT EXISTS version_source_delete BEFORE DELETE ON messages BEGIN
            INSERT INTO memory_visibility_epochs SELECT user_id,1 FROM sessions WHERE id=old.session_id
                ON CONFLICT(user_id) DO UPDATE SET epoch=epoch+1; END;
        CREATE TRIGGER IF NOT EXISTS version_note_withdrawal AFTER UPDATE OF status ON memory_l1
            WHEN new.status='forgotten' AND old.status IS NOT new.status BEGIN
            INSERT INTO memory_visibility_epochs VALUES(new.user_id,1)
                ON CONFLICT(user_id) DO UPDATE SET epoch=epoch+1; END;
        ''')
        columns={r['name'] for r in c.execute('PRAGMA table_info(memory_run_inputs)')}
        if 'catchup_target' not in columns:c.execute('ALTER TABLE memory_run_inputs ADD COLUMN catchup_target INTEGER NOT NULL DEFAULT 0')
        c.execute('INSERT OR IGNORE INTO memory_migrations VALUES(?,?)', (VERSION,time.time()))


def privacy_guard(c,user):
    """Append-only chat is not an invalidation; corrections/exclusions are.

    The existing transactional context_version includes ordinary memory writes,
    so it cannot be used as the cache's consent token.
    """
    row=c.execute('SELECT memory_version,memory_opt_in_after FROM users WHERE id=?',(user,)).fetchone()
    if not row:raise LookupError('Unknown memory owner')
    visibility=c.execute('SELECT epoch FROM memory_visibility_epochs WHERE user_id=?',(user,)).fetchone()
    return {'consent':list(row),'source_epoch':visibility[0] if visibility else 0,'floors':[list(r) for r in c.execute(
        'SELECT id,context_floor FROM sessions WHERE user_id=? AND context_floor>0 ORDER BY id',(user,))],
        'excluded':[r[0] for r in c.execute('''SELECT x.message_id FROM context_exclusions x
            JOIN messages m ON m.id=x.message_id JOIN sessions s ON s.id=m.session_id
            WHERE s.user_id=? ORDER BY x.message_id''',(user,))]}


def context_identity(state):
    if state.get('routing_status')=='isolated' or not state.get('topic'):return None
    if state.get('scope')=='topic':return ['topic',normalize(state['topic'])]
    if state.get('scope_kind')!='entity':return None
    identities=state.get('entity_identities',[])
    names={normalize(n) for n in state.get('focus_entities',[])}
    if len(identities)!=1 or {normalize(i['name']) for i in identities}!=names:return None
    from .entity_identity import valid_qualifiers
    if any(not valid_qualifiers(i['qualifiers']) for i in identities):return None
    # Citation IDs vary across sessions; actual qualified identity does not.
    return ['entity',normalize(state['topic']),sorted([
        [normalize(i['name']),sorted([q['kind'],q['key'],q['value'].strip().casefold() if q['kind']=='identifier' else normalize(q['value'])] for q in i['qualifiers'])]
        for i in identities])]


def register(c,user,state,query,session_context=None):
    identity=context_identity(state)
    if identity is None:return None
    key=digest(identity)
    existing=c.execute('SELECT * FROM memory_context_catalog WHERE user_id=? AND identity_key=?',(user,key)).fetchone()
    if not existing:
        number=c.execute('SELECT COALESCE(MAX(number),0)+1 FROM memory_context_catalog WHERE user_id=?',(user,)).fetchone()[0]
        ident=digest(['durable-context-v1',user,identity])
        # Keep routing evidence separate from durable task state. Never persist
        # a new trip's dates/budget as the broad context's retrieval definition.
        stable={k:state.get(k) for k in ('topic','scope','scope_kind','focus_entities','entity_identities','label')}
        stable['routing_status']='classified'
        c.execute('INSERT INTO memory_context_catalog VALUES(?,?,?,?,?,?,?)',
            (ident,user,number,key,json.dumps(stable),query,time.time()))
        existing=c.execute('SELECT * FROM memory_context_catalog WHERE id=?',(ident,)).fetchone()
    if session_context:
        if not c.execute('SELECT 1 FROM memory_session_contexts WHERE id=? AND user_id=?',(session_context,user)).fetchone():
            raise LookupError('Context not owned')
        c.execute('INSERT OR IGNORE INTO memory_context_bindings VALUES(?,?)',(session_context,existing['id']))
    return dict(existing)


def catalog_scopes(state,query):
    if state.get('scope_kind')=='entity' and len(state.get('focus_entities',[]))>1:
        return [({**state,'focus_entities':[i['name']],'entity_identities':[i],'label':i['name']},
            i['name']+' '+state['topic']+' '+' '.join(q['value'] for q in i['qualifiers']))
            for i in state.get('entity_identities',[])]
    return [(state,query)]


def bind_resolution(db,user,resolution):
    """Augment existing routing without changing its citation validation."""
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        for scope in [resolution,*resolution.get('supporting_contexts',[])]:
            row=c.execute('SELECT state_json,retrieval_query FROM memory_session_contexts WHERE id=? AND user_id=?',
                (scope['context_id'],user)).fetchone()
            if not row:raise LookupError('Context not owned')
            state=json.loads(row['state_json']);states=catalog_scopes(state,row['retrieval_query'])
            durables=[r for s,q in states if (r:=register(c,user,s,q,scope['context_id']))]
            scope['durable_context_ids']=[r['id'] for r in durables]
            scope['durable_context_labels']=['C'+str(r['number']) for r in durables]
            scope['durable_context_id']=durables[0]['id'] if durables else None
            scope['durable_context_label']='C'+str(durables[0]['number']) if durables else None
        c.execute('UPDATE memory_session_context_turns SET resolution_json=? WHERE user_id=? AND message_id=?',
            (json.dumps(resolution),user,resolution['message_id']))
    return resolution


def seed_catalog(db,user):
    """Discover existing domain metadata without inventing entity identities."""
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        # Bind pre-upgrade contexts too: otherwise pending turns in an older
        # authorized chat would disappear from the cross-chat overlay at cutover.
        from .active_context import identity_sources_valid
        sources={r['id']:dict(r) for r in c.execute('''SELECT m.id,m.role,m.content FROM messages m
            JOIN sessions s ON s.id=m.session_id JOIN users u ON u.id=s.user_id
            WHERE s.user_id=? AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
            AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id)''',(user,))}
        for row in c.execute('SELECT * FROM memory_session_contexts WHERE user_id=? ORDER BY created_at,id',(user,)).fetchall():
            state=json.loads(row['state_json'])
            if not identity_sources_valid(state,sources):continue
            for scoped,query in catalog_scopes(state,row['retrieval_query']):register(c,user,scoped,query,row['id'])
        rows=c.execute('''SELECT DISTINCT m.domain FROM memory_l1_metadata m JOIN memory_l1 n ON n.id=m.note_id
            WHERE n.user_id=? AND n.status='active' UNION SELECT domain FROM memory_l3_summaries WHERE user_id=?''',(user,user)).fetchall()
        for row in rows:
            if row[0] in {'global','unknown',''}:continue
            topic=row[0].replace('_',' ').title()
            from .storage import DOMAIN_TERMS
            vocabulary=' '.join(DOMAIN_TERMS.get(row[0],(topic,)))
            register(c,user,{'topic':topic,'label':topic,'scope':'topic','scope_kind':'topic',
                'focus_entities':[],'entity_identities':[]},vocabulary+' preferences facts interests history')


def event_contexts(db,user):
    """Owned eligible L0 events associated with primary AND supporting contexts.

    An assistant/tool event inherits the most recent user prompt's routing, but
    keeps its own ingestion position, even if it arrives after publication.
    """
    turns={r['message_id']:json.loads(r['resolution_json']) for r in db.rows(
        'SELECT message_id,resolution_json FROM memory_session_context_turns WHERE user_id=?',(user,))}
    bindings={}
    for r in db.rows('''SELECT b.* FROM memory_context_bindings b
        JOIN memory_context_catalog c ON c.id=b.context_id WHERE c.user_id=?''',(user,)):
        bindings.setdefault(r['session_context_id'],set()).add(r['context_id'])
    messages=db.rows('''SELECT m.*,s.context_floor FROM messages m JOIN sessions s ON s.id=m.session_id
        JOIN users u ON u.id=s.user_id WHERE s.user_id=? AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
        AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id) ORDER BY m.id''',(user,))
    roots={};last={};turn_numbers={};counts={}
    # Number all original user turns, even when older evidence is withdrawn.
    # Exclusions affect visibility, never the identity/ordinal of later turns.
    for m in db.rows('''SELECT m.id,m.session_id,m.role FROM messages m JOIN sessions s ON s.id=m.session_id
            WHERE s.user_id=? ORDER BY m.id''',(user,)):
        sid=m['session_id']
        if m['role']=='user':last[sid]=m['id'];counts[sid]=counts.get(sid,0)+1
        roots[m['id']]=last.get(sid);turn_numbers[m['id']]=counts.get(sid,0)
    visible={m['id']:m for m in messages};result=[]
    for row in db.rows('''SELECT e.*,r.ingest_sequence FROM memory_l0 e JOIN memory_l0_records r ON r.episode_id=e.id
        WHERE e.user_id=? AND e.eligible=1 ORDER BY r.ingest_sequence''',(user,)):
        payload=json.loads(row['payload']);mid=row['source_id'] if row['kind']=='message' else payload.get('source_message')
        if mid not in visible:continue
        root=mid if visible[mid]['role']=='user' else roots.get(mid)
        if root not in visible:continue
        resolution=turns.get(root,{})
        contexts=set().union(*(bindings.get(s.get('context_id'),set()) for s in [resolution,*resolution.get('supporting_contexts',[])]))
        for cid in contexts:
            result.append({'user_id':user,'context_id':cid,'conversation_id':row['session_id'],
                'event_sequence':row['ingest_sequence'],'episode_id':row['id'],'message_id':mid,
                'turn':turn_numbers.get(mid,0),'kind':row['kind'],'payload':payload})
    return result


def coverage(db,user,context,through):
    result={}
    for event in event_contexts(db,user):
        if event['context_id']!=context or event['event_sequence']>through:continue
        result[event['conversation_id']]={'through_event_sequence':event['event_sequence'],
            'through_turn':event['turn'],'through_message_id':event['message_id']}
    return result


def processed_frontier(c,user):
    """Contiguous completed coverage, including policy-excluded source positions."""
    owner=c.execute('SELECT memory_opt_in_after FROM users WHERE id=?',(user,)).fetchone()[0]
    visible={r[0] for r in c.execute('''SELECT m.id FROM messages m JOIN sessions s ON s.id=m.session_id
        WHERE s.user_id=? AND m.id>s.context_floor AND m.id>?
        AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id)''',(user,owner))}
    reviewed={r[0]:r[1] for r in c.execute('''SELECT v.episode_id,v.source_payload FROM memory_episode_reviews v
        JOIN memory_dream_runs d ON d.id=v.run_id WHERE v.user_id=? AND d.state='completed' ''',(user,))}
    frontier=0
    for row in c.execute('''SELECT e.*,r.ingest_sequence FROM memory_l0 e JOIN memory_l0_records r ON r.episode_id=e.id
        WHERE e.user_id=? ORDER BY r.ingest_sequence''',(user,)):
        payload=json.loads(row['payload']);mid=row['source_id'] if row['kind']=='message' else payload.get('source_message')
        eligible=row['eligible'] and (row['kind']=='external' or mid in visible)
        if eligible and reviewed.get(row['id'])!=row['payload']:break
        frontier=row['ingest_sequence']
    return frontier


async def build_payloads(kernel,user,*,with_status=False,contexts=None,prepared=False,diagnostics=None):
    """Reuse the existing ranker, selector, graph gates and Context Builder."""
    from .entity_scope import EntityScope
    if not prepared:seed_catalog(kernel.db,user)
    rows=kernel.db.rows('SELECT * FROM memory_context_catalog WHERE user_id=? ORDER BY number',(user,))
    if contexts is not None:
        ids=set(contexts)
        if ids-{row['id'] for row in rows}:raise PermissionError('Foreign publication context')
        rows=[row for row in rows if row['id'] in ids]
    if not prepared:kernel.prepare_contexts(user,[row['retrieval_query'] for row in rows])
    results={};deferred={}
    async def build(row):
        # Share the limit across serving reads for this kernel, not per context.
        async with kernel._snapshot_build_slots:
            started=time.monotonic()
            state=json.loads(row['state_json']);scope=None
            if state['scope']!='topic':
                scope=EntityScope.resolve(kernel.repository,user,state['focus_entities'],state['entity_identities'])
                scope=await kernel.identity_matcher.bind(scope,user,None)
                if scope.identity_status in {'identity_model_unavailable','identity_verification_failed','identity_input_too_large'}:
                    deferred[row['id']]=scope.identity_status
                    if diagnostics is not None:diagnostics[row['id']]={'status':'deferred','reason':scope.identity_status,'total_ms':round((time.monotonic()-started)*1000,2)}
                    return
            from .diagnostics import collector,enabled
            trace={} if enabled() else None;token=collector.set(trace)
            try:
                payload=await kernel.retrieval.aretrieve(user,row['retrieval_query'],None,
                    current_request=row['retrieval_query'],entity_scope=scope)
                if scope is None:payload=kernel.add_agent_memory(user,row['retrieval_query'],payload)
                if scope:payload['entity_identity']={'status':scope.identity_status,'targets':list(scope.identities)}
                if trace is not None:
                    payload['_eval_trace_data']={'schema_version':'1.0','built_at':time.time(),
                        'durable_context_id':row['id'],**trace}
            finally:collector.reset(token)
            reason=payload.get('selection',{}).get('reason')
            if reason in {'timeout','provider_error','invalid_selection','memory_changed'}:
                deferred[row['id']]=reason
            else:results[row['id']]=payload
            if diagnostics is not None:diagnostics[row['id']]={'status':'deferred' if row['id'] in deferred else 'built',
                'reason':reason,'total_ms':round((time.monotonic()-started)*1000,2)}
    try:
        async with asyncio.TaskGroup() as group:
            for row in rows:group.create_task(build(row))
    except ExceptionGroup as exc:
        if len(exc.exceptions)==1:raise exc.exceptions[0] from exc
        raise
    # Completion order must not affect manifests, coverage or diagnostic output.
    results={row['id']:results[row['id']] for row in rows if row['id'] in results}
    deferred={row['id']:deferred[row['id']] for row in rows if row['id'] in deferred}
    return (results,deferred) if with_status else results


async def build_learning_payloads(kernel,user):
    """D1/D2 prepare ALL known contexts; retry only transient failed builds."""
    payloads,deferred=await build_payloads(kernel,user,with_status=True)
    if deferred:
        repaired,remaining=await build_payloads(kernel,user,with_status=True,contexts=deferred)
        payloads.update(repaired);deferred=remaining
    if deferred:
        # Do not advance the publication/watermarks with incomplete selection or
        # identity validation. The prior validated head and raw delta survive.
        raise ValueError('Memory snapshots incomplete; retry learning publication')
    return payloads,{}


def publication_guard(raw):
    return {k:v for k,v in json.loads(raw).items() if k not in {'deferred_contexts','materialization_policy'}}


def commit(c,db,user,payloads,through,stage,run=None,deferred=None):
    """Caller owns BEGIN IMMEDIATE: payloads + manifest + head commit together."""
    now=time.time();head=c.execute('SELECT version FROM memory_publication_heads WHERE user_id=?',(user,)).fetchone()
    previous={}
    if head:
        previous=json.loads(c.execute('SELECT manifest_json FROM memory_publications WHERE user_id=? AND version=?',(user,head[0])).fetchone()[0])
    epoch=privacy_guard(c,user)
    old_metadata=json.loads(c.execute('SELECT guard_json FROM memory_publications WHERE user_id=? AND version=?',(user,head[0])).fetchone()[0]) if head else {}
    old_guard={k:v for k,v in old_metadata.items() if k not in {'deferred_contexts','materialization_policy'}} if head else None
    # Revocation rebuilds the whole manifest; never fall through to old payloads.
    manifest=previous.copy() if epoch==old_guard and old_metadata.get('materialization_policy')==MATERIALIZATION_POLICY else {}
    changes={}
    from .cache import ContextCache
    valid_until=ContextCache._deadline(c,user,now,horizon=315360000)
    for cid,payload in payloads.items():
        payload=dict(payload)
        trace=payload.pop('_eval_trace_data',None)
        if not c.execute('SELECT 1 FROM memory_context_catalog WHERE id=? AND user_id=?',(cid,user)).fetchone():
            raise PermissionError('Foreign publication context')
        marks=coverage(db,user,cid,through)
        fingerprint=digest([{k:v for k,v in payload.items() if k!='_eval_trace_ref'},marks])
        old=c.execute('SELECT content_hash,valid_until FROM memory_context_versions WHERE user_id=? AND context_id=? AND version=?',
            (user,cid,manifest[cid])).fetchone() if cid in manifest else None
        if old and old[0]==fingerprint and old[1]>now:continue
        if not head and not any(payload.get(k) for k in ('profile','notes','graph')):continue
        if trace is not None:
            # Publication may allocate different live fact IDs. Capture AFTER
            # the publisher remaps citations, not against private snapshot IDs.
            from ..eval_capture import capture_retrieval
            reference=capture_retrieval(user,trace)
            if reference:payload['_eval_trace_ref']=reference
        changes[cid]=(payload,marks,fingerprint)
    deferred=deferred or {}
    if not changes and epoch==old_guard and deferred==old_metadata.get('deferred_contexts',{}) and old_metadata.get('materialization_policy')==MATERIALIZATION_POLICY:return head[0] if head else None
    if not head and not changes:return None
    version=(head[0] if head else 0)+1
    manifest.update({cid:version for cid in changes})
    c.execute('INSERT INTO memory_publications VALUES(?,?,?,?,?,?,?)',
        (user,version,stage,run,now,json.dumps(manifest),json.dumps({**epoch,'deferred_contexts':deferred,'materialization_policy':MATERIALIZATION_POLICY})))
    for cid,(payload,marks,fingerprint) in changes.items():
        c.execute('INSERT INTO memory_context_versions VALUES(?,?,?,?,?,?,?)',
            (user,cid,version,json.dumps(payload),json.dumps(marks),fingerprint,valid_until))
    c.execute('INSERT INTO memory_publication_heads VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET version=excluded.version',(user,version))
    return version


def refresh_state(db,user):
    """Inspect snapshot validity under one read transaction, without inference."""
    with db.connect() as c:
        c.execute('BEGIN')
        epoch=privacy_guard(c,user)
        head=c.execute('''SELECT p.* FROM memory_publications p JOIN memory_publication_heads h
            ON h.user_id=p.user_id AND h.version=p.version WHERE p.user_id=?''',(user,)).fetchone()
        head=dict(head) if head else None
        catalog=[dict(r) for r in c.execute('SELECT * FROM memory_context_catalog WHERE user_id=? ORDER BY number',(user,))]
        manifest=json.loads(head['manifest_json']) if head else {}
        metadata=json.loads(head['guard_json']) if head else {}
        invalid_guard=bool(head and epoch!=publication_guard(head['guard_json']))
        policy_current=metadata.get('materialization_policy')==MATERIALIZATION_POLICY
        if not head or not policy_current or invalid_guard:
            dirty={row['id'] for row in catalog}
        else:
            # A failed attempt at a NEW snapshot does not revoke an older,
            # still-valid payload. Its own watermarks govern the turn overlay.
            dirty=set()
            for row in catalog:
                cid=row['id'];version=manifest.get(cid)
                if version is None or not c.execute('''SELECT 1 FROM memory_context_versions
                        WHERE user_id=? AND context_id=? AND version=? AND valid_until>?''',
                        (user,cid,version,time.time())).fetchone():dirty.add(cid)
        return epoch,head,catalog,dirty


async def view(kernel,user,known_version=None,*,materialize=True,required_contexts=None):
    """Reuse valid sparse snapshots; repair only invalid contexts before serving."""
    started=time.monotonic();seed_catalog(kernel.db,user);db=kernel.db
    refresh={'materialized_context_ids':[],'reused_context_ids':[],'attempts':[],
        'generation_retries':0,'publication_race_retries':0}
    deferred={}
    for attempt in range(2):
        epoch,head,catalog,dirty=refresh_state(db,user)
        ids={row['id'] for row in catalog}
        if required_contexts is not None:
            if set(required_contexts)-ids:raise PermissionError('Foreign publication context')
            dirty.intersection_update(required_contexts)
        dirty.intersection_update(ids)
        if not materialize or not dirty:break
        # Settle all derived access paths BEFORE taking the generation token.
        # Hydration must not force a second round of embeddings/selection.
        prep=time.monotonic()
        kernel.prepare_contexts(user,[r['retrieval_query'] for r in catalog if r['id'] in dirty])
        seed_catalog(db,user)
        epoch,head,catalog,dirty=refresh_state(db,user)
        ids={row['id'] for row in catalog};dirty.intersection_update(ids)
        if required_contexts is not None:dirty.intersection_update(required_contexts)
        if not dirty:break
        before=kernel.cache.generation(user);timings={}
        entry={'context_ids':[r['id'] for r in catalog if r['id'] in dirty],
            'prepare_ms':round((time.monotonic()-prep)*1000,2)}
        refresh['attempts'].append(entry)
        payloads,deferred=await build_payloads(kernel,user,with_status=True,contexts=dirty,prepared=True,diagnostics=timings)
        entry['contexts']=timings
        with db.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT version FROM memory_publication_heads WHERE user_id=?',(user,)).fetchone()
            if (current[0] if current else None)!=(head['version'] if head else None):
                entry['outcome']='superseded_by_publication'
                refresh['publication_race_retries']+=1;continue
            if epoch!=privacy_guard(c,user) or before!=kernel.cache._generation(c,user):
                entry['outcome']='source_generation_changed'
                refresh['generation_retries']+=1;continue
            through=c.execute('SELECT light_processed_sequence FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()[0]
            # Valid, unmodified rows stay at their existing sparse versions.
            pending=json.loads(head['guard_json']).get('deferred_contexts',{}) if head else {}
            pending={cid:reason for cid,reason in pending.items() if cid not in dirty}
            commit(c,db,user,payloads,through,'bootstrap' if not head else 'context_refresh',deferred={**pending,**deferred})
            entry['outcome']='published'
        refresh['materialized_context_ids']=list(payloads)
        break
    else:raise ValueError('Memory changed while publishing context; retry')
    with db.connect() as c:
        c.execute('BEGIN')
        h=c.execute('''SELECT p.* FROM memory_publications p JOIN memory_publication_heads h
            ON h.user_id=p.user_id AND h.version=p.version WHERE p.user_id=?''',(user,)).fetchone()
        catalog=[dict(r) for r in c.execute('SELECT id FROM memory_context_catalog WHERE user_id=?',(user,))]
        version=h['version'] if h else None;manifest=json.loads(h['manifest_json']) if h else {}
        policy_current=bool(h and json.loads(h['guard_json']).get('materialization_policy')==MATERIALIZATION_POLICY)
        current_guard=privacy_guard(c,user)
        revoked=bool(h and publication_guard(h['guard_json'])!=current_guard)
        if revoked:manifest={}
        contexts=[]
        for cid,v in manifest.items():
            row=c.execute('''SELECT v.*,k.number,k.state_json FROM memory_context_versions v
                JOIN memory_context_catalog k ON k.id=v.context_id WHERE v.user_id=? AND v.context_id=? AND v.version=?''',(user,cid,v)).fetchone()
            if not row or row['valid_until']<=time.time() or not policy_current:continue
            contexts.append({'user_id':user,'context_id':cid,'context_label':'C'+str(row['number']),
                'version':v,'state':json.loads(row['state_json']),'memory':json.loads(row['payload_json']),
                'watermarks':json.loads(row['coverage_json']),'valid_until':row['valid_until']})
        checked_at=time.time()
        deadline=min([checked_at+REFRESH_SECONDS]+[r['valid_until'] for r in contexts])
        return {'user_id':user,'head_version':version,'created_at':h['created_at'] if h else None,
            'next_check_at':deadline,'checked_at':checked_at,'guard':current_guard,'manifest':manifest,
            'updated_contexts':[cid for cid,v in manifest.items() if known_version is None or v>known_version],
            'contexts':contexts,'catalog_ids':[r['id'] for r in catalog],'not_modified':version==known_version,
            'deferred_contexts':json.loads(h['guard_json']).get('deferred_contexts',{}) if h else deferred,
            'materialization_policy':MATERIALIZATION_POLICY,
            'publication_valid':not revoked and (not h or policy_current),
            'complete':not revoked and all(r['id'] in {v['context_id'] for v in contexts} for r in catalog),
            'unavailable_context_ids':[r['id'] for r in catalog if r['id'] not in {v['context_id'] for v in contexts}],
            'refresh':{**refresh,'reused_context_ids':[r['context_id'] for r in contexts if r['context_id'] not in refresh['materialized_context_ids']],
                'total_ms':round((time.monotonic()-started)*1000,2)}}


# Retain complete processing state, including fact provenance and vector bytes.
BASE_TABLES=('facts','memory_l1','memory_l1_metadata','memory_l1_sources','memory_l1_embeddings',
    'memory_l2_entities','memory_l2_node_metadata','memory_l2_edges','memory_l2_evidence',
    'memory_graph_reviews','memory_l3','memory_l3_insights','memory_l3_summaries','memory_profiles',
    'memory_transaction_sources')


def owned_where(table):
    if table in {'memory_l1_metadata','memory_l1_sources'}:return 'note_id IN (SELECT id FROM memory_l1 WHERE user_id=?)'
    if table=='memory_l2_node_metadata':return 'entity_id IN (SELECT id FROM memory_l2_entities WHERE user_id=?)'
    if table=='memory_l2_evidence':return 'edge_id IN (SELECT id FROM memory_l2_edges WHERE user_id=?)'
    return 'user_id=?'


def snapshot_state(c,user):
    def encode(v):return {'__bytes__':base64.b64encode(v).decode()} if isinstance(v,bytes) else v
    return {table:[{k:encode(v) for k,v in dict(r).items()} for r in c.execute(
        'SELECT * FROM '+table+' WHERE '+owned_where(table),(user,))] for table in BASE_TABLES}


def retain_baseline(c,user,run,through,kind='D2'):
    c.execute('''INSERT INTO memory_stage_baselines VALUES(?,?,?,?,?,?) ON CONFLICT(user_id)
        DO UPDATE SET run_id=excluded.run_id,kind=excluded.kind,through_sequence=excluded.through_sequence,
        snapshot_json=excluded.snapshot_json,created_at=excluded.created_at''',
        (user,run,kind,through,json.dumps(snapshot_state(c,user)),time.time()))


def restore_baseline(db,user):
    """Restore only in the private worker DB, never in the live serving store."""
    baseline=db.one('SELECT * FROM memory_stage_baselines WHERE user_id=?',(user,))
    if not baseline:raise ValueError('D2 baseline not initialized')
    data=json.loads(baseline['snapshot_json'])
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE');c.execute('PRAGMA defer_foreign_keys=ON')
        # The retained baseline is historical data, never authority to undo a
        # withdrawal. Preserve current external-note tombstones and remove
        # archived facts whose owned sources have since been excluded/deleted.
        withdrawn=[dict(r) for r in c.execute("SELECT * FROM memory_l1 WHERE user_id=? AND status='forgotten'",(user,))]
        visible={r[0] for r in c.execute('''SELECT m.id FROM messages m JOIN sessions s ON s.id=m.session_id
            JOIN users u ON u.id=s.user_id WHERE s.user_id=? AND m.id>s.context_floor AND m.id>u.memory_opt_in_after
            AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id)''',(user,))}
        for row in data['facts']:
            if row['source_message'] not in visible:row['status']='forgotten'
        withdrawn_ids={r['id'] for r in withdrawn}
        data['memory_l1']=[r for r in data['memory_l1'] if r['id'] not in withdrawn_ids]+withdrawn
        for table in reversed(BASE_TABLES):c.execute('DELETE FROM '+table+' WHERE '+owned_where(table),(user,))
        for table in BASE_TABLES:
            for row in data[table]:
                row={k:base64.b64decode(v['__bytes__']) if isinstance(v,dict) and '__bytes__' in v else v for k,v in row.items()}
                c.execute('INSERT OR REPLACE INTO '+table+'('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',list(row.values()))
        c.execute('''DELETE FROM memory_episode_reviews WHERE user_id=? AND episode_id IN
            (SELECT episode_id FROM memory_l0_records WHERE user_id=? AND ingest_sequence>?)''',
            (user,user,baseline['through_sequence']))
    return baseline
