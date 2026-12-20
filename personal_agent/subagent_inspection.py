"""Owner-scoped specialist payload snapshots. Reads never invoke memory or agents."""
import json
import sqlite3
import time

from . import config
from .eval_capture import redact
from .knowledge.labels import turn_identity


def inspect_calls(db,user,session,message,*,limit=25,offset=0):
    if not 1<=limit<=100 or not 0<=offset<=1000000:raise ValueError('Invalid subagent call page')
    with db.connect() as c:
        source=c.execute('''SELECT m.id,m.content FROM messages m JOIN sessions s ON s.id=m.session_id
            WHERE s.id=? AND s.user_id=? AND m.id=? AND m.role='user' AND m.id>s.context_floor
            AND NOT EXISTS(SELECT 1 FROM context_exclusions e WHERE e.message_id=m.id)''',(session,user,message)).fetchone()
        if not source:raise LookupError('Prompt not found')
        prompt={**dict(source),**turn_identity(c,session,message)}
        parent_mode=c.execute('SELECT requested_mode FROM prompt_analysis WHERE message_id=? AND user_id=? AND session_id=?',(message,user,session)).fetchone()
    result={'session_id':session,'message':prompt,'captured_at':time.time(),'items':[],
        'total':0,'limit':limit,'offset':offset,'has_more':False,
        'limitation':'This shows recorded inputs and tool/research handoffs. It cannot prove which facts influenced the model internally.',
        'redaction':'Credentials are redacted; individual text fields are bounded to 40,000 characters.'}
    path=config.RUNTIME/'availability.sqlite'
    if not path.exists():return redact(result)
    with sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=1) as c:
        c.row_factory=sqlite3.Row
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        queries=[];args=[]
        if 'subagent_calls' in tables:
            queries.append('''SELECT id,run_id,request_id,role,origin,started,completed,status,payload,execution,error,
                'execution_capture' evidence FROM subagent_calls WHERE user_id=? AND session_id=? AND source_message_id=?''')
            args.extend((user,session,message))
        if 'tasks' in tables:
            prior='''SELECT 'legacy:'||t.id id,NULL run_id,t.id request_id,t.role,'historical' origin,t.updated started,
                NULL completed,'saved_task' status,t.envelope payload,t.result execution,NULL error,'historical_task' evidence
                FROM tasks t WHERE t.user_id=? AND t.session_id=? AND json_extract(t.envelope,'$.source_message_id')=?'''
            if 'subagent_calls' in tables:
                prior+=''' AND NOT EXISTS(SELECT 1 FROM subagent_calls a WHERE a.user_id=t.user_id AND a.session_id=t.session_id AND a.request_id=t.id)'''
            queries.append(prior);args.extend((user,session,message))
        if not queries:return redact(result)
        union=' UNION ALL '.join(queries)
        result['total']=c.execute('SELECT COUNT(*) FROM ('+union+')',args).fetchone()[0]
        rows=c.execute('SELECT * FROM ('+union+') ORDER BY started DESC,id LIMIT ? OFFSET ?',(*args,limit,offset)).fetchall()
        for row in rows:
            item=dict(row)
            try:
                item['payload']=json.loads(item['payload'])
                execution=json.loads(item.pop('execution') or '{}')
            except (ValueError,TypeError):
                item.update(payload=None,status='unreadable');execution={}
            item['execution']=execution
            item['memory_trace']=execution.get('memory_trace')
            payload=item.get('payload') or {};trace=item['memory_trace'] or {}
            parent_run=payload.get('parent_run_id') or item['run_id']
            applied=execution.get('analysis_policy') or trace.get('analysis_policy') or (execution.get('response') or {}).get('analysis_policy') or {}
            requested=payload.get('analysis_mode');actual=applied.get('mode')
            item['analysis_policy']={'requested_mode':requested,'parent_mode':parent_mode['requested_mode'] if parent_mode else None,
                'applied_mode':actual,'gliner_allowed':applied.get('gliner_allowed'),'gliner_used':applied.get('gliner_used'),
                'verified':bool(requested and actual==requested and (not parent_mode or parent_mode['requested_mode']==requested)
                    and (requested not in {'llm','laya'} or applied.get('gliner_allowed') is False and applied.get('gliner_used') is False))}
            item['extraction_analysis']=trace.get('extraction_analysis') or (execution.get('response') or {}).get('extraction_analysis') or []
            from .thread_ids import main_thread_id
            parent_thread=payload.get('parent_thread_id') or (main_thread_id(user,session,parent_run) if parent_run else None)
            item['lineage']={'session_id':session,'parent_run_id':parent_run,'parent_thread_id':parent_thread,
                'subagent_thread_id':trace.get('checkpoint_thread_id'),
                'source':'sent_in_payload' if payload.get('parent_thread_id') else 'derived_from_main_audit' if parent_thread else 'not_recorded',
                'verified':bool(parent_thread and trace.get('parent_thread_id')==parent_thread and trace.get('parent_run_id')==parent_run)}
            item['memory_capture']='execution_reported' if item['memory_trace'] else 'payload_only'
            item['duration_seconds']=round(item['completed']-item['started'],3) if item['completed'] else None
            if item['evidence']=='historical_task':
                item['note']='Saved task payload from before per-execution capture. It represents the latest saved task state, not a complete retry history.'
            result['items'].append(item)
        result['has_more']=offset+len(rows)<result['total']
    return redact(result)
