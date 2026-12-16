"""Join captured specialist attempts with their own evaluation reports, read only."""
import json,sqlite3
from . import config
from .eval_capture import redact


def origin_key(row):
    meta=row.get('metadata',{})
    return (row.get('user_id'),(row.get('session_ids') or [None])[0],
        meta.get('parent_aster_run_id') or meta.get('aster_run_id'),
        meta.get('prompt_message_id') or row.get('input_data',{}).get('prompt_message_id'))


def parent_prompts(rows,entries,database=None):
    """Resolve the original user message, never the specialist's rewritten task."""
    parents={};messages={};runs={}
    for key,_,_,row in entries:
        meta=row.get('metadata',{})
        if meta.get('subagent_call_id') or not meta.get('aster_run_id'):continue
        identity=origin_key(row);previous=parents.get(identity)
        if previous is None or meta.get('evaluated_at',0)>previous[1].get('metadata',{}).get('evaluated_at',0):parents[identity]=(key,row)
    identities={origin_key(row) for row in rows}
    if database is not None:
        ids=list({mid for _,_,_,mid in identities if isinstance(mid,int)})
        with database.connect() as c:
            for offset in range(0,len(ids),500):
                batch=ids[offset:offset+500];marks=','.join('?' for _ in batch)
                for row in c.execute(f'''SELECT m.id,m.content,m.created,m.session_id,s.user_id,u.username
                    FROM messages m JOIN sessions s ON s.id=m.session_id JOIN users u ON u.id=s.user_id
                    WHERE m.id IN ({marks}) AND m.role='user' AND m.id>s.context_floor
                    AND NOT EXISTS(SELECT 1 FROM context_exclusions e WHERE e.message_id=m.id)''',batch):
                    messages[(row['user_id'],row['session_id'],row['id'])]=dict(row)
            run_ids=list({run for _,_,run,_ in identities if run})
            for offset in range(0,len(run_ids),500):
                batch=run_ids[offset:offset+500];marks=','.join('?' for _ in batch)
                runs.update((r['id'],r['session_id']) for r in c.execute(f'SELECT id,session_id FROM runs WHERE id IN ({marks})',batch))
    result={}
    for identity in identities:
        user,session,run,mid=identity;parent=parents.get(identity)
        value={'message_id':mid,'user_id':user,'conversation_id':session,'run_id':run,
            'report_id':None,'content':None,'source':'unavailable'}
        message=messages.get((user,session,mid))
        if database is not None:
            if message and (run not in runs or runs[run]==session):
                value.update(content=message['content'],username=message['username'],created_at=message['created'],source='saved_user_message')
        elif parent and parent[1].get('prompts'):
            value.update(content=parent[1]['prompts'][0],source='parent_evaluation_report',
                created_at=parent[1].get('metadata',{}).get('created_at'))
        if value['content'] is not None and parent:value['report_id']=parent[0]
        result[identity]=redact(value)
    return result


def attach(report,entries,database=None):
    meta=report.get('metadata',{});user=report.get('user_id')
    parent=meta.get('parent_aster_run_id') or meta.get('aster_run_id')
    mid=meta.get('prompt_message_id') or report.get('input_data',{}).get('prompt_message_id')
    session=(report.get('session_ids') or [None])[0]
    related=[(key,row) for key,_,_,row in entries if row.get('user_id')==user and
        (row.get('session_ids') or [None])[0]==session]
    origin=parent_prompts([report],entries,database)[origin_key(report)]
    report['parent_report_id']=origin['report_id'] if meta.get('subagent_call_id') else None
    if meta.get('subagent_call_id'):report['parent_prompt']=origin
    calls=[]
    if database is not None and user and session and mid:
        from .subagent_inspection import inspect_calls
        try:
            page=inspect_calls(database,user,session,mid,limit=100)
            calls=page['items'];report['subagent_pagination']={k:page[k] for k in ('total','limit','has_more')}
        except LookupError:report['subagent_unavailable']='The original prompt is no longer visible to its owner.'
    if meta.get('subagent_call_id'):calls=[c for c in calls if c['id']==meta['subagent_call_id']]
    # Old reports can retain payloads even when per-attempt capture did not exist.
    if not calls and 'subagent_unavailable' not in report:
        for i,item in enumerate(report.get('state',{}).get('subagent_tasks',[])):
            task=item.get('envelope',{})
            if task.get('user_id')!=user or task.get('session_id')!=session:continue
            calls.append({'id':'snapshot-'+str(i),'role':item.get('role'),'payload':task,
                'execution':{'response':item.get('result',{}),'memory_trace':item.get('result',{}).get('memory_trace'),
                    'execution_trace':item.get('result',{}).get('execution_trace')},
                'status':'saved_task','evidence':'historical_task'})
    calls=[call for call in calls if not parent or not call.get('run_id') or call['run_id']==parent]
    states={};since=None;enabled=False
    try:
        enabled=json.loads((config.RUNTIME/'eval-observer-config.json').read_text()).get('enabled',False)
        with sqlite3.connect(f'file:{config.RUNTIME/"eval-observer.sqlite"}?mode=ro',uri=True,timeout=.1) as c:
            states=dict(c.execute('SELECT call_id,state FROM subagents'))
            setting=c.execute("SELECT value FROM settings WHERE key='subagent_since'").fetchone()
            since=float(setting[0]) if setting else None
    except (OSError,ValueError,sqlite3.Error):pass
    for call in calls:
        call['parent_prompt']=origin
        matches=[(key,row) for key,row in related if row.get('metadata',{}).get('subagent_call_id')==call['id']
            and row.get('metadata',{}).get('parent_aster_run_id')==parent]
        matches.sort(key=lambda x:x[1].get('metadata',{}).get('evaluated_at',0),reverse=True)
        if matches:
            key,row=matches[0]
            if not call.get('execution',{}).get('response') and row.get('state',{}).get('response'):
                call.setdefault('execution',{})['response']=row['state']['response']
                call['response_provenance']=row.get('metadata',{}).get('response_provenance')
            call['evaluation']={'id':key,'run_id':row['run_id'],'evaluations':row.get('evaluations',[]),
                'judge_model':row.get('metadata',{}).get('judge_model'),'evaluated_at':row.get('metadata',{}).get('evaluated_at'),
                'input_data':{k:row.get('input_data',{}).get(k,{}) for k in ('deepeval_judges','trajectory_judges')}}
            call['evaluation_state']='evaluated'
        else:
            call['evaluation']=None
            call['evaluation_state']=states.get(call['id']) or ('queued' if enabled and since is not None and call.get('completed') and call.get('started',0)>=since else 'not_evaluated')
    report['subagent_runs']=redact(calls)
    report['agent_role']=meta.get('agent_role','main' if meta.get('aster_run_id') else 'other')
    return report
