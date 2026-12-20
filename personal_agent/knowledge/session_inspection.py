"""Stored conversation memory and original prompt handoffs. Never builds memory."""
import json
import sqlite3
import time
from .. import config
from ..eval_capture import redact
from .labels import session_resolution,turn_identity

ACTIVE_SECONDS=1800


def session_activity(db,user,session=None):
    """Small change detector for a visible dashboard, not a memory-cache poll."""
    with db.connect() as c:
        c.execute('BEGIN');owner=_owner(c,user,session)
        newest=c.execute('''SELECT s.id,s.title,COALESCE(MAX(m.created),s.created) last_activity,
            COALESCE(MAX(m.id),0) last_message_id,COUNT(m.id) message_count
            FROM sessions s LEFT JOIN messages m ON m.session_id=s.id AND m.id>s.context_floor
            AND m.id NOT IN (SELECT message_id FROM context_exclusions)
            WHERE s.user_id=? GROUP BY s.id ORDER BY last_activity DESC,s.id LIMIT 1''',(user,)).fetchone()
        totals=c.execute('''SELECT COUNT(*) sessions,COALESCE(MAX(s.created),0) last_session,
            (SELECT COUNT(*) FROM messages m JOIN sessions p ON p.id=m.session_id WHERE p.user_id=?
                AND m.id>p.context_floor AND m.id NOT IN (SELECT message_id FROM context_exclusions)) messages
            FROM sessions s WHERE s.user_id=?''',(user,user)).fetchone()
        selected=None
        if session:
            selected=dict(c.execute('''SELECT s.id,COALESCE(MAX(m.id),0) last_message_id,COUNT(m.id) message_count
                FROM sessions s LEFT JOIN messages m ON m.session_id=s.id AND m.id>s.context_floor
                AND m.id NOT IN (SELECT message_id FROM context_exclusions) WHERE s.id=? AND s.user_id=?
                GROUP BY s.id''',(session,user)).fetchone())
        from ..layered_memory import digest
        return {'user':owner,'captured_at':time.time(),'latest':dict(newest) if newest else None,'selected':selected,
            'version':digest({'totals':dict(totals),'latest':dict(newest) if newest else None,'selected':selected})}


def _owner(c,user,session=None):
    owner=c.execute('SELECT id,username FROM users WHERE id=?',(user,)).fetchone()
    if not owner:raise LookupError('Unknown memory owner')
    if session and not c.execute('SELECT 1 FROM sessions WHERE id=? AND user_id=?',(session,user)).fetchone():
        raise LookupError('Conversation not found')
    return dict(owner)


def _cache(c,user,session,now):
    generation=c.execute('SELECT context_version FROM memory_active_registry WHERE user_id=?',(user,)).fetchone()
    ontology=c.execute('SELECT COALESCE(MAX(id),0) FROM ontology_versions').fetchone()[0]
    result=[]
    for row in c.execute('SELECT * FROM memory_context_cache WHERE user_id=? AND session_id IS ? ORDER BY created_at DESC,cache_key',(user,session)):
        item=dict(row);raw=item.pop('payload_json')
        item['state']='expired' if item['expires_at']<=now else 'invalidated' if not generation or (item['memory_revision'],item['ontology_version'])!=(generation[0],ontology) else 'live'
        item['remaining_seconds']=max(0,int(item['expires_at']-now))
        try:item['contents']=redact(json.loads(raw))
        except (ValueError,TypeError):item.update(state='unreadable',contents=None)
        turn=c.execute("""SELECT resolution_json,cache_json FROM memory_session_context_turns WHERE user_id=? AND session_id IS ?
            AND (json_extract(cache_json,'$.cache_key')=? OR EXISTS(
                SELECT 1 FROM json_each(cache_json,'$.contexts') WHERE json_extract(value,'$.cache_key')=?))
            ORDER BY message_id DESC LIMIT 1""",(user,session,item['cache_key'],item['cache_key'])).fetchone()
        resolved=session_resolution(json.loads(turn['resolution_json'])) if turn else None
        if resolved and turn['cache_json']:
            lookup=next((r for r in json.loads(turn['cache_json']).get('contexts',[]) if r.get('cache_key')==item['cache_key']),None)
            if lookup and lookup['context_id']!=resolved['context_id']:
                resolved=next((r for r in resolved.get('supporting_contexts',[]) if r['context_id']==lookup['context_id']),None)
        item['resolved_context']=redact(resolved)
        result.append(item)
    return result


def list_sessions(db,user,limit=25,offset=0,query='',active_only=True):
    if not 1<=limit<=100 or not 0<=offset<=1000000 or len(query)>200:raise ValueError('Invalid conversation page')
    now=time.time()
    with db.connect() as c:
        c.execute('BEGIN');owner=_owner(c,user)
        where='s.user_id=?';args=[user]
        if query:
            where+=" AND (instr(lower(s.title),lower(?))>0 OR instr(s.id,?)>0 OR EXISTS(SELECT 1 FROM messages q WHERE q.session_id=s.id AND q.id>s.context_floor AND q.id NOT IN (SELECT message_id FROM context_exclusions) AND instr(lower(q.content),lower(?))>0))"
            args.extend([query,query,query])
        base='''SELECT s.id,s.title,s.created,s.summary,s.covered,s.context_floor,
            COALESCE(MAX(m.created),s.created) last_activity,
            SUM(CASE WHEN m.role='user' THEN 1 ELSE 0 END) prompt_count,
            COUNT(m.id) message_count,
            (SELECT r.status FROM runs r WHERE r.user_id=s.user_id AND r.session_id=s.id ORDER BY r.created DESC LIMIT 1) run_status,
            EXISTS(SELECT 1 FROM runs r WHERE r.user_id=s.user_id AND r.session_id=s.id AND r.status IN ('running','resuming','approval','input')) has_active_run
            FROM sessions s LEFT JOIN messages m ON m.session_id=s.id AND m.id>s.context_floor
            AND m.id NOT IN (SELECT message_id FROM context_exclusions) WHERE '''+where+' GROUP BY s.id'
        eligible=' WHERE last_activity>=? OR has_active_run' if active_only else ''
        if active_only:args.append(now-ACTIVE_SECONDS)
        total=c.execute('SELECT COUNT(*) FROM ('+base+')'+eligible,args).fetchone()[0]
        items=[dict(r) for r in c.execute('SELECT * FROM ('+base+')'+eligible+' ORDER BY last_activity DESC,id LIMIT ? OFFSET ?',(*args,limit,offset))]
        for item in items:
            item.pop('summary');item.pop('covered');item.pop('context_floor')
            item['active']=bool(item['has_active_run'] or item['last_activity']>=now-ACTIVE_SECONDS)
            item['live_context_entries']=sum(r['kind']=='context' and r['state']=='live' for r in _cache(c,user,item['id'],now))
        settings=c.execute('SELECT timezone FROM memory_user_settings WHERE user_id=?',(user,)).fetchone()
        return {'user':owner,'captured_at':now,'timezone':settings[0] if settings else config.TIMEZONE,
            'active_window_seconds':ACTIVE_SECONDS,'active_only':active_only,'items':items,'total':total,
            'limit':limit,'offset':offset,'has_more':offset+len(items)<total}


def inspect_session(db,user,session,limit=50,before_message=None):
    if not 1<=limit<=100 or before_message is not None and before_message<1:raise ValueError('Invalid turn page')
    now=time.time()
    with db.connect() as c:
        c.execute('BEGIN');owner=_owner(c,user,session)
        state=dict(c.execute('SELECT * FROM sessions WHERE id=? AND user_id=?',(session,user)).fetchone())
        where='session_id=? AND id>? AND id NOT IN (SELECT message_id FROM context_exclusions)';args=[session,state['context_floor']]
        total=c.execute('SELECT COUNT(*) FROM messages WHERE '+where,args).fetchone()[0]
        if before_message is not None:where+=' AND id<?';args.append(before_message)
        messages=[dict(r) for r in c.execute('SELECT id,role,content,created FROM messages WHERE '+where+' ORDER BY id DESC LIMIT ?',(*args,limit+1))]
        has_more=len(messages)>limit;messages=list(reversed(messages[:limit]))
        for message in messages:
            if message['role']=='user':
                from ..nlu_schema import stored
                message['analysis']=stored(db,user,session,message['id'])
            message.update(turn_identity(c,session,message['id']))
            message['content']=redact(message['content'])
            row=c.execute('SELECT resolution_json,cache_json FROM memory_session_context_turns WHERE user_id=? AND session_id=? AND message_id=?',(user,session,message['id'])).fetchone()
            if row:
                resolution=session_resolution(json.loads(row['resolution_json']),turn_identity(c,session,message['id']));cache=json.loads(row['cache_json']) if row['cache_json'] else None
                message['memory_lookup']={k:resolution[k] for k in ('context_id','context_label','label','transition','revision','method')}
                message['memory_lookup'].update({k:resolution.get(k) for k in ('durable_context_id','durable_context_label','durable_context_labels','turn_number','turn_label')})
                message['memory_lookup']['lookup_result']=cache.get('lookup_result') if cache else 'pending'
        runs=[dict(r) for r in c.execute('SELECT id,status,created,error FROM runs WHERE user_id=? AND session_id=? ORDER BY created DESC LIMIT 10',(user,session))]
        draft=c.execute('SELECT draft,updated,source_message_id FROM travel_plans WHERE user_id=? AND session_id=?',(user,session)).fetchone()
        if draft:
            draft=dict(draft)
            try:draft['draft']=redact(json.loads(draft['draft']))
            except ValueError:draft['draft']=None
        snapshots=[dict(r) for r in c.execute('SELECT covered,summary FROM summary_snapshots WHERE session_id=? ORDER BY covered DESC LIMIT 3',(session,))]
        return {'user':owner,'session':{**state,'summary':redact(state['summary'])},'captured_at':now,
            'messages':messages,'message_count':total,'has_older_messages':has_more,
            'next_before_message':messages[0]['id'] if has_more and messages else None,
            'short_term':{'summary':redact(state['summary']),'covered_through_message':state['covered'],
                'summary_snapshots':redact(snapshots),'travel_draft':draft,'runs':runs},
            'cache_entries':_cache(c,user,session,now),'user_wide_cache_entries':_cache(c,user,None,now),
            'inspection_only':True}


def prompt_memory(db,user,session,message):
    with db.connect() as c:
        c.execute('BEGIN');owner=_owner(c,user,session)
        source=c.execute('''SELECT m.id,m.role,m.content,m.created FROM messages m JOIN sessions s ON s.id=m.session_id
            WHERE m.id=? AND m.session_id=? AND s.user_id=? AND m.role='user' AND m.id>s.context_floor
            AND m.id NOT IN (SELECT message_id FROM context_exclusions)''',(message,session,user)).fetchone()
        if not source:raise LookupError('Prompt not found')
        # Only capture rows joined to this owner's real runs may be returned.
        allowed={r[0] for r in c.execute('SELECT id FROM runs WHERE user_id=? AND session_id=?',(user,session))}
        turn=c.execute('SELECT resolution_json,cache_json FROM memory_session_context_turns WHERE user_id=? AND session_id=? AND message_id=?',(user,session,message)).fetchone()
        identity=turn_identity(c,session,message)
        source={**dict(source),**identity}
    result={'user':owner,'session_id':session,'message':redact(dict(source)),'captured_at':time.time(),
        'status':'unavailable','snapshots':[],'additional_memory_calls':[],
        'limitation':'This records memory supplied to the harness and memory-tool results; it cannot prove which facts influenced the model internally.',
        'retention_days':7}
    result['resolution']=session_resolution(json.loads(turn['resolution_json']),identity) if turn else None
    result['lookup']=json.loads(turn['cache_json']) if turn and turn['cache_json'] else None
    from ..nlu_schema import stored
    result['analysis']=stored(db,user,session,message)
    path=config.RUNTIME/'eval-context-capture.sqlite'
    if not path.exists():result['reason']='No original memory handoff was captured for this prompt.';return result
    try:
        with sqlite3.connect(f'file:{path}?mode=ro',uri=True,timeout=.3) as capture:
            capture.row_factory=sqlite3.Row
            rows=capture.execute('''SELECT run_id,message_id,payload,captured_at FROM contexts
                WHERE user_id=? AND session_id=? AND (message_id=? OR EXISTS(
                    SELECT 1 FROM json_each(contexts.payload,'$.short_term.active_request_messages')
                    WHERE json_extract(value,'$.id')=?)) ORDER BY captured_at''',(user,session,message,message)).fetchall()
            for row in rows:
                if row['run_id'] not in allowed:continue
                payload=json.loads(row['payload']);modern=payload.get('memory_snapshot_version')==1
                result['snapshots'].append({'run_id':row['run_id'],'message_id':row['message_id'],
                    'captured_at':row['captured_at'],'complete':modern,
                    'delivery':payload.get('delivery','recorded_handoff'),'supplied_to_harness':payload.get('supplied_to_harness'),
                    'short_term':payload.get('short_term',{'recent_messages':payload.get('conversation',[]),
                        'summary':None,'capture_note':'Older capture: bounded recent dialogue only; summary and legacy facts were not captured.'}),
                    'shared_memory':payload.get('shared_memory',payload if '_eval_capture_version' not in payload else None),
                    'legacy_facts':payload.get('legacy_facts'),'legacy_profile':payload.get('legacy_profile'),
                    'session_recall':payload.get('session_recall'),'cache':payload.get('_eval_trace'),
                    'resolved_context':session_resolution(payload.get('resolved_context')),
                    'memory_publication':payload.get('memory_publication'),
                    'uncovered_memory_events':payload.get('uncovered_memory_events',[]),
                    'task_context':payload.get('task_context',{})})
            for run in {s['run_id'] for s in result['snapshots']}:
                starts={}
                for row in capture.execute("SELECT kind,payload,created FROM trace_events WHERE user_id=? AND run_id=? AND kind IN ('tool_start','tool_end','tool_error') ORDER BY id",(user,run)):
                    payload=json.loads(row['payload']);call=payload.get('call_id')
                    if row['kind']=='tool_start' and payload.get('name') in {'retrieve_shared_memory','aggregate_spending'}:
                        starts[call]={'run_id':run,'scope':'run','tool':payload['name'],'arguments':payload.get('arguments'),
                            'created_at':row['created'],'status':'started'}
                    elif call in starts and row['kind']!='tool_start':
                        starts[call].update(status='error' if row['kind']=='tool_error' else 'returned',result=payload.get('result'),error=payload.get('error'))
                result['additional_memory_calls'].extend(starts.values())
        result['status']='captured' if result['snapshots'] else 'unavailable'
        if not result['snapshots']:result['reason']='No original handoff is available. It may predate capture or be outside the seven-day retention window.'
    except (sqlite3.Error,ValueError,TypeError):
        result.update(status='unavailable',reason='Saved capture could not be read; no memory was rebuilt.',snapshots=[],additional_memory_calls=[])
    return redact(result)
