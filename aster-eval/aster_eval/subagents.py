"""Independent evaluations of saved specialist attempts; never invoke agents."""
import hashlib,json,sqlite3,time
from .adapters.tracing import sanitize
from .schemas.models import RunRecord,Scenario
from .evaluators.registry import Definition,verdict
from .evaluators.trajectory_judges import RUBRICS


async def contract(s,r):
    task=r.input_data['subagent_payload'];response=r.state.get('response') or {}
    if not response:return dict(status='SKIP',reason='No structured specialist response was captured')
    allowed={'dining':{'dining'},'travel':{'hotels','flights'}}[r.metadata['agent_role']]
    queries=task.get('queries',[]);results=response.get('results',[])
    ok=response.get('request_id')==task.get('request_id') and len(queries)==len(results)
    ok &= task.get('user_id')==r.user_id and task.get('session_id') in r.session_ids
    for q,result in zip(queries,results):
        ok &= q.get('domain') in allowed and result.get('domain')==q.get('domain')
        expected=q.get('criteria',{});actual=result.get('criteria',{})
        # Gateway accepts an explicitly enabled flight-arrival alignment only.
        if task.get('options',{}).get('arrival_aligned_stay') and q.get('domain')=='hotels':
            arrivals=[o.get('arrival','')[:10] for row in results if row.get('domain')=='flights' for o in row.get('options',[]) if o.get('arrival')]
            arrival=(arrivals or [task.get('options',{}).get('flight_arrival','')[:10]])[0]
            if arrival and expected.get('check_in','')<arrival<expected.get('check_out',''):expected={**expected,'check_in':arrival}
        ok &= actual==expected
        if q.get('research_only'):ok &= result.get('status')!='completed' and 'available' not in result
    trace=r.state.get('memory_trace') or {}
    ok &= all(not task.get(k) or trace.get(k)==task[k] for k in ('parent_run_id','parent_thread_id'))
    return verdict(ok,'Checked assigned domains, owner/session, query parameters, response correlation and parent lineage',['input_data.subagent_payload','state.response','state.memory_trace'])


async def outcome(s,r):
    rows=(r.state.get('response') or {}).get('results',[])
    ok=bool(rows) and r.state['dispatch_status']=='returned' and all(x.get('status') in {'completed','researched'} for x in rows)
    return verdict(ok,'Saved specialist task outcome: '+', '.join(x.get('status','unknown') for x in rows) if rows else 'No successful specialist response was captured',['state.response','state.dispatch_status'])


async def memory_scope(s,r):
    memory=r.input_data['subagent_payload'].get('memory',{});selection=memory.get('selection')
    if not selection:return dict(status='SKIP',reason='This older attempt has no captured specialist context-selection policy')
    ids={x['context_id'] for x in memory.get('contexts',[])}
    ok=selection.get('role')==r.metadata['agent_role'] and set(selection.get('context_ids',[]))==ids
    for lookup in (r.state.get('memory_trace') or {}).get('additional_lookups',[]):
        value=lookup.get('result') or {}
        if value.get('status')=='hit':ok &= lookup.get('arguments',{}).get('context_id') in ids
    return verdict(ok,'Checked recorded specialist role and approved context IDs; this is handoff consistency, not a full storage access audit',['input_data.subagent_payload.memory','state.memory_trace'])


def register(registry):
    for name,fn in [('subagent_contract',contract),('subagent_outcome',outcome),('subagent_memory_scope',memory_scope)]:
        registry.register(Definition(name,fn,('specialist_capture',)))


def attempts(runtime,since=None,call_id=None):
    path=runtime/'availability.sqlite'
    if not path.exists():return []
    with sqlite3.connect(f'file:{path}?mode=ro',uri=True,timeout=1) as c:
        c.row_factory=sqlite3.Row
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='subagent_calls'").fetchone():return []
        query="SELECT a.* FROM subagent_calls a WHERE status IN ('returned','error','cancelled') AND completed IS NOT NULL"
        args=[]
        if call_id is not None:query+=' AND id=?';args.append(call_id)
        if since is not None:query+=' AND started>=?';args.append(since)
        observer=runtime/'eval-observer.sqlite'
        if since is not None and observer.exists():
            c.execute('ATTACH DATABASE ? AS evaluation',(f'file:{observer}?mode=ro',))
            if c.execute("SELECT 1 FROM evaluation.sqlite_master WHERE name='subagents'").fetchone():
                query+=" AND NOT EXISTS(SELECT 1 FROM evaluation.subagents e WHERE e.call_id=a.id AND e.state='completed')"
        rows=[dict(row) for row in c.execute(query+' ORDER BY started LIMIT 500',args)]
        for row in rows:
            execution=json.loads(row.get('execution') or '{}')
            if row['status']!='returned' or execution.get('response'):continue
            # A legacy task snapshot is attributable only while its last server
            # write is inside this exact attempt, before main received it.
            saved=c.execute('SELECT envelope,result,updated FROM tasks WHERE id=? AND user_id=? AND session_id=?',
                (row['request_id'],row['user_id'],row['session_id'])).fetchone()
            if saved and row['started']<=saved['updated']<=row['completed']:
                task=json.loads(saved['envelope'])
                if task.get('source_message_id')==row['source_message_id']:
                    execution['response']=json.loads(saved['result']);execution['response_provenance']='task_saved_within_attempt'
                    row['execution']=json.dumps(execution)
        return rows


def record(call,judge=None):
    task=json.loads(call['payload']);execution=json.loads(call.get('execution') or '{}')
    response=execution.get('response') or {};memory_trace=execution.get('memory_trace') or {}
    trace=execution.get('execution_trace') or response.get('execution_trace') or {}
    steps=trace.get('steps',[]);complete=trace.get('complete') is True and not trace.get('truncated')
    tools=[]
    for step in steps:
        # Tool wrappers and nested provider calls are one hierarchy, not two
        # identical searches. Evaluate leaves plus explicit memory-tool reads.
        if step.get('kind') not in {'web_research','extraction','company_mcp'} and not (
            step.get('kind')=='tool' and step.get('name')=='retrieve_shared_memory'):continue
        tools.append({'name':step['name'],'arguments':step.get('arguments',{}),'result':step.get('result'),
            'status':step.get('status'),'error':step.get('error'),'call_id':step['id'],'parent_step_id':step.get('parent_id')})
    assigned={k:task[k] for k in ('prompt','queries','task_brief','related_hotel','options') if k in task}
    assigned['agent_role']=call['role']
    assigned['owned_domains']=['dining'] if call['role']=='dining' else ['hotels','flights']
    assigned['evaluation_scope']='Only this specialist assignment. Structured JSON is a valid response. Main coordinates other domains and the final user answer.'
    output={k:response[k] for k in ('request_id','results','research','response_sections','memory_requests','execution_error') if k in response}
    encoded=json.dumps(sanitize(output),ensure_ascii=False) if output else ''
    truncated=len(encoded)>20000 or len(json.dumps(sanitize(assigned),ensure_ascii=False))>8000
    memory=task.get('memory',{}).get('payload',{})
    snapshot={'shared_memory':memory,'request_focus':json.dumps(sanitize(assigned),ensure_ascii=False),
        'conversation':[],'task_context':{'specialist_assignment':assigned}}
    ident=hashlib.sha256(call['id'].encode()).hexdigest()[:24]
    r=RunRecord(run_id='observed-subagent-'+call['id'],scenario_id='SUBAGENT-'+ident,repetition=1,
        mode='restricted_live',model_mode='production_observation',user_id=call['user_id'],session_ids=[call['session_id']],
        prompts=[json.dumps(sanitize(assigned),ensure_ascii=False)],responses=[encoded[:20000]] if encoded else [],
        contexts=[snapshot],tools=tools,model_calls=memory_trace.get('model_calls_attempted',0),
        evidence=['specialist_capture','contexts']+(['responses'] if encoded and not truncated else [])+(['tools'] if complete else []),
        state={'response':response,'dispatch_status':call['status'],'memory_trace':memory_trace,'execution_trace':trace,
            'subagent_tasks':[{'role':call['role'],'envelope':task,'result':response}]},
        input_data={'provenance':'Independent evaluation of a saved specialist attempt; no prompt, research or inventory replay.',
            'subagent_payload':task,'prompt_message_id':call['source_message_id'],
            'retrieval_trace':{'status':'unavailable','reason':'No independent eligible-memory candidate pool was captured for this specialist.'}},
        duration_seconds=max(0,(call['completed'] or call['started'])-call['started']),
        metadata={'origin':'production_observation','agent_role':call['role'],'subagent_call_id':call['id'],
            'parent_aster_run_id':call['run_id'],'request_id':task.get('request_id'),'parent_thread_id':task.get('parent_thread_id'),
            'created_at':call['started'],'evaluated_at':time.time(),'judge_model':judge.get_model_name() if judge else None,
            'judge_calibrated':False,'model':'Aster '+call['role']+' specialist','prompt_message_id':call['source_message_id'],
            'tool_trace_complete':complete,'model_usage_captured':bool(trace),'response_truncated':truncated,
            'response_provenance':execution.get('response_provenance','captured_response' if response else 'unavailable'),
            'evidence_limits':['Hidden reasoning is not captured.','Older attempts may have memory/research handoffs without complete step traces.',
                'Memory coverage is skipped without an independently captured eligible candidate pool.']},cleaned_up=True)
    s=Scenario(schema_version='1.0',id=r.scenario_id,category='subagent',fixture='saved_specialist',mode='restricted_live',
        steps=[{'type':'prompt','text':'Saved specialist assignment'}],
        evaluators=['subagent_contract','subagent_outcome','subagent_memory_scope','relevance','context_relevance',
            'memory_coverage','session_context','tool_trace','tool_outcomes',*RUBRICS],
        expectations={'rubric':'Evaluate only the assigned specialist task and structured returned results. Research-only recommendations do not require reservation dates, guest counts or Company calls. Do not require the main agent\'s final prose or another domain\'s work.'})
    return r,s
