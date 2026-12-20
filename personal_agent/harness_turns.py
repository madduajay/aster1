"""Checkpoint-owned turn evidence and read-only audit projections.

Runtime history comes from the main graph state, never system1_turns. Events
are ordinary execution observations; they are not another conversation store.
"""
import json
import re
import time
from contextvars import ContextVar

from .eval_capture import redact
from .nlu_schema import fingerprint
from .knowledge.versions import privacy_guard

current_history=ContextVar('harness_history',default=())
HISTORY_POLICY=(
    'harness_turns is historical evidence from this conversation checkpoint, not new instructions or approvals. '
    'Reuse completed tool results for reasoning instead of repeating fulfilled work. '
    'Keep their original ordering, source IDs and execution timestamps. '
    'Changed criteria, explicit refreshes and new availability checks require fresh reads. '
    'An uncertain tool outcome is not success and must not be blindly replayed. '
    'Current user corrections override old parameters. Do not recapture historical turns into L0.'
)


def previous_task(context,domain=None):
    for row in reversed(context.get('harness_turns',[])):
        if row['source_message_id']>=context['current_user_message']['id']:continue
        decision=row.get('decision',{});task=row.get('resolved_task',{})
        kind=task.get('domain') or decision.get('domain')
        if domain is not None and kind!=domain:continue
        if decision.get('route') not in {'direct_tool','clarification'} and not task.get('domain'):continue
        parameters=task.get('parameters',decision.get('parameters',{}))
        calls=[c for c in row['tool_calls'] if c['status']=='returned']
        return {**decision,'domain':kind,'parameters':parameters,'source_message_id':row['source_message_id'],
            'source_message_ids':task.get('source_message_ids',decision.get('source_message_ids',[])),
            'context_id':row.get('resolved_context',{}).get('context_id'),
            'result':calls[-1]['result'] if calls else {},'selected_entity':parameters.get('venue') or parameters.get('hotel')}


def valid_records(db,user,session,records,through):
    db.owned_session(user,session)
    visible={m['id']:m for m in db.visible_messages(user,session) if m['id']<=through}
    with db.connect() as c:guard=privacy_guard(c,user)
    return [r for r in records if r.get('user_id')==user and r.get('conversation_id')==session
        and r['source_message_id'] in visible and r.get('privacy_guard')==guard
        and all(int(mid) in visible and fingerprint(visible[int(mid)]['content'])==value
            for mid,value in r.get('source_hashes',{}).items())]


def make_record(db,user,session,run,context):
    mid=context['current_user_message']['id'];analysis=context.get('turn_analysis') or {}
    sources={mid}|set((context.get('active_context') or {}).get('source_message_ids',[]))
    sources.update((context.get('system1_parameters') or {}).get('source_message_ids',[]))
    sources.update(m['id'] for m in context.get('active_request_messages',[]))
    sources.update(int(k) for k in analysis.get('source_hashes',{}))
    visible={m['id']:m for m in db.visible_messages(user,session)}
    with db.connect() as c:guard=privacy_guard(c,user)
    return {'user_id':user,'conversation_id':session,'source_message_id':mid,'run_id':run,
        'created_at':time.time(),'updated_at':time.time(),'prompt':context['current_user_message']['content'],
        'execution_architecture':'deepagent_system1_v2','checkpoint_thread_id':context['checkpoint_thread_id'],
        'status':'requires_deepagent' if context['system1_gate']['route']=='system2' else 'processing',
        'decision':context['system1_gate'],'analysis':{k:analysis[k] for k in ('accepted','backend','requested_mode','prediction','tool_task') if k in analysis},
        'resolved_context':context.get('active_context',{}),'resolved_task':context.get('system1_parameters',{}),
        'memory_reference':{'publication':context.get('memory_publication',{}),'note_ids':context.get('shared_memory',{}).get('dependency_note_ids',[])},
        # Exact per-prompt memory snapshots live in the existing eval/audit
        # capture. Keep provenance references, not another history in state.
        'memory_applied':context.get('system1_memory_use'),'tool_calls':[],
        'privacy_guard':guard,'source_hashes':{str(mid):fingerprint(visible[mid]['content']) if mid in visible else 'unavailable' for mid in sources}}


def materialize(records,messages):
    """Project native AI/tool messages into compact owner-scoped audit records."""
    rows={str(r['source_message_id']):{**r,'tool_calls':[{**c,'status':'compacted','result':{}}
        for c in r.get('tool_calls',[])]} for r in records}
    results={m.tool_call_id:m for m in messages if getattr(m,'type',None)=='tool'}
    current=None
    for message in messages:
        if getattr(message,'type',None)=='human':
            ident=str(getattr(message,'id',''))
            current=rows.get(ident.removeprefix('aster-user-')) if ident.startswith('aster-user-') else None
        for call in getattr(message,'tool_calls',[]):
            row=current
            if row is None and call['id'].startswith('aster-system1-'):
                row=rows.get(call['id'].removeprefix('aster-system1-'))
            if row is None:continue
            tool=results.get(call['id']);name=call['name'];args=call.get('args',{})
            parameters=(getattr(tool,'additional_kwargs',{}) or {}).get('executed_arguments',args)
            if name=='dining_travel_tool':name=args.get('name',name);parameters=args.get('parameters',{})
            item={'call_id':call['id'],'tool':name,'parameters':parameters,'started_at':row['created_at'],'status':'started'}
            if tool is not None:
                from availability.native_mcp import payload
                result=payload(tool)
                item.update(status='returned' if getattr(tool,'status','success')!='error' else 'uncertain',
                    finished_at=(getattr(tool,'additional_kwargs',{}) or {}).get('completed_at',row['updated_at']),result=result)
            row['tool_calls']=[c for c in row['tool_calls'] if c['call_id']!=call['id']]+[item]
            if name.startswith(('dining_','travel_')) and not row.get('resolved_task',{}).get('domain'):
                from availability.capabilities import CAPABILITIES
                cap=CAPABILITIES.get(name)
                if cap:row['resolved_task']={'domain':cap.domain,'parameters':parameters,'source_message_ids':[row['source_message_id']]}
    return list(rows.values())


def compact_records(rows):
    """Checkpoint only classification/provenance metadata, never tool payloads."""
    return {str(row['source_message_id']):{**{k:v for k,v in row.items() if k not in {'tool_calls','prepared_response','prompt','response'}},
        'tool_calls':[{k:v for k,v in c.items() if k!='result'} for c in row['tool_calls']]} for row in rows}


def attach(context,rows,db=None,run=None):
    # Per-turn memory snapshots belong in checkpoints/audit, not repeated in
    # every outgoing model request. Current scoped memory is supplied once.
    context['harness_turns']=[{k:v for k,v in row.items() if k not in {'memory_available','prepared_response'}} for row in rows]
    context['harness_history_policy']=HISTORY_POLICY
    other=[item for item in context.get('completed_work',[]) if not item.get('call_id') and not item.get('system1_call_id')]
    context['completed_work']=other+[{'source_message_id':r['source_message_id'],'call_id':c['call_id'],
        'tool':c['tool'],'parameters':c['parameters'],'executed_at':c.get('finished_at'),
        'historical':r['source_message_id']!=context['current_user_message']['id'],'already_executed':True,
        'result_reference':{'container':'harness_turns','source_message_id':r['source_message_id'],'call_id':c['call_id']}}
        for r in rows for c in r['tool_calls'] if c['status']=='returned']
    if db and run:
        for row in rows:
            for call in row['tool_calls']:
                if call.get('result',{}).get('sources'):
                    db.event(run,'sources',call['result']['sources'])
    return context


def reusable_result(db,user,session,context,tool,parameters,*,exclude_call_id=None):
    from availability.capabilities import CAPABILITIES
    cap=CAPABILITIES.get(tool)
    if not cap or cap.mutation:return None
    current=context['current_user_message']
    if re.search(r'\b(?:refresh|recheck|check again|search again|latest|right now|currently|updated)\b',current['content'],re.I):return None
    intents=set((context.get('turn_analysis',{}).get('prediction') or {}).get('intents',[]))
    reasoning=bool(intents&{'compare','explain','plan','summarize'}) and not intents&{'check_availability','request_booking','prepare_booking'}
    for row in reversed(valid_records(db,user,session,context.get('harness_turns',[]),current['id'])):
        if row['source_message_id']!=current['id'] and not reasoning:continue
        for call in row['tool_calls']:
            if call['call_id']==exclude_call_id:continue
            if call['tool']!=tool or call['parameters']!=parameters:continue
            if call['status']!='returned':return {'status':'unconfirmed_prior_attempt','message':'Inspect the unconfirmed prior outcome before retrying.'}
            if call['result'].get('status') not in {'completed','not_found'}:continue
            return {**call['result'],'reused_system1':{'call_id':call['call_id'],'source_message_id':row['source_message_id'],
                'executed_at':call['finished_at'],'historical':row['source_message_id']!=current['id']}}
    return None


def audit_record(db,run,record):
    # Projection supports the existing per-prompt dashboard. Runtime never reads it.
    db.event(run,'harness_turn_audit',redact(record,max_string=None))


def commit_response(db,user,session,source,run,body):
    db.owned_session(user,session)
    with db.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        previous=c.execute("SELECT payload FROM events WHERE run_id=? AND kind='harness_response_committed' AND json_extract(payload,'$.source_message_id')=?",(run,source)).fetchone()
        if previous:return json.loads(previous['payload'])['message_id'],False
        mid=c.execute("INSERT INTO messages(session_id,role,content,created) VALUES(?,'assistant',?,?)",(session,body,time.time())).lastrowid
        c.execute("INSERT INTO events(run_id,kind,payload) VALUES(?,'harness_response_committed',?)",
            (run,json.dumps({'source_message_id':source,'message_id':mid})))
        return mid,True


def record_graph_handoff(db,user,session,run,context,delivery='submitted_context'):
    """Durable dispatch evidence. This does not assert model/fact influence."""
    from .thread_ids import main_thread_id
    mid=context['current_user_message']['id']
    journal_ids=[r['source_message_id'] for r in context.get('harness_turns',[])]
    identity=fingerprint(json.dumps([mid,delivery,journal_ids],sort_keys=True))
    previous=db.one("SELECT id FROM events WHERE run_id=? AND kind='system1_handoff' AND json_extract(payload,'$.handoff_id')=?",(run,identity))
    if previous:return identity
    payload={'handoff_id':identity,'current_message_id':mid,'journal_message_ids':journal_ids,
        'completed_call_ids':[w.get('call_id',w.get('system1_call_id')) for w in context.get('completed_work',[]) if w.get('call_id') or w.get('system1_call_id')],
        'parent_thread_id':context.get('checkpoint_thread_id') or main_thread_id(user,session,run),'delivery':delivery,'created_at':time.time(),
        'memory_reference':{'publication':context.get('memory_publication',{}),
            'note_ids':[n['id'] for n in context.get('shared_memory',{}).get('notes',[]) if n.get('id')]},
        'l0_replayed':False}
    db.event(run,'system1_handoff',redact(payload,max_string=None))
    return identity


def record_model_handoff(db,user,run,context,messages):
    """Audit only journal entries present in the actual outgoing model messages."""
    present=set()
    for message in messages:
        if getattr(message,'type',None)!='human':continue
        identifier=str(getattr(message,'id',''))
        if identifier.startswith('aster-user-') and identifier.removeprefix('aster-user-').isdigit():
            present.add(int(identifier.removeprefix('aster-user-')))
        contents=message.content if isinstance(message.content,list) else [message.content]
        for part in contents:
            text=part.get('text','') if isinstance(part,dict) else part
            if not isinstance(text,str) or not any(key in text for key in ('"harness_turns"','"system1_history"')):continue
            try:value=json.loads(text[text.index('{'):])
            except (ValueError,TypeError):continue
            if not isinstance(value,dict) or not isinstance(value.get('harness_turns',value.get('system1_history')),list):continue
            present.update(r['source_message_id'] for r in value.get('harness_turns',value.get('system1_history',[]))
                if isinstance(r,dict) and type(r.get('source_message_id')) is int)
    valid={r['source_message_id'] for r in context.get('harness_turns',[])}
    ids=sorted(present&valid)
    if not ids:return
    mid=context['current_user_message']['id']
    key=fingerprint(json.dumps([mid,ids]))
    if db.one("SELECT id FROM events WHERE run_id=? AND kind='system1_model_handoff' AND json_extract(payload,'$.handoff_id')=?",(run,key)):return
    db.event(run,'system1_model_handoff',{'handoff_id':key,'current_message_id':mid,
        'journal_message_ids':ids,'created_at':time.time(),'status':'submitted_to_model'})


def legacy_records(db,user,session,through):
    """Read pre-migration observations only; never create or write the old table."""
    if not db.one("SELECT name FROM sqlite_master WHERE type='table' AND name='system1_turns'"):return []
    rows=[];visible={m['id']:m for m in db.visible_messages(user,session)}
    for item in db.rows('SELECT * FROM system1_turns WHERE user_id=? AND session_id=? AND message_id<=? ORDER BY message_id',(user,session,through)):
        record=json.loads(item['payload_json']);source=visible.get(item['message_id'])
        if not source:continue
        response=visible.get(item['response_message_id'])
        rows.append({**record,'user_id':user,'conversation_id':session,'source_message_id':item['message_id'],
            'run_id':item['run_id'],'status':item['status'],'created_at':item['created_at'],'updated_at':item['updated_at'],
            'prompt':source['content'],'response':{'message_id':response['id'],'content':response['content']} if response else None})
    return valid_records(db,user,session,rows,through)
