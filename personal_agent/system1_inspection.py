"""Read-only, owner-scoped DeepAgent checkpoint execution audit and legacy inspection."""
import json
import time

from .eval_capture import redact
from .harness_turns import legacy_records


def inspect_turn(db,user,session,message):
    visible={m['id']:m for m in db.visible_messages(user,session)}
    if message not in visible or visible[message]['role']!='user':raise LookupError('Prompt not found')
    legacy=legacy_records(db,user,session,max(visible,default=0))
    from .harness_turns import valid_records
    audit={}
    for event in db.rows("SELECT e.payload FROM events e JOIN runs r ON r.id=e.run_id WHERE r.user_id=? AND r.session_id=? AND e.kind='harness_turn_audit' ORDER BY e.id",(user,session)):
        row=json.loads(event['payload']);audit[row['source_message_id']]=row
    records=legacy+valid_records(db,user,session,audit.values(),max(visible,default=0))
    for record in records:
        if record.get('execution_architecture')!='deepagent_system1_v2':continue
        reference=db.one("SELECT payload FROM events WHERE run_id=? AND kind='harness_response_committed' AND json_extract(payload,'$.source_message_id')=? ORDER BY id DESC LIMIT 1",(record['run_id'],record['source_message_id']))
        response=visible.get(json.loads(reference['payload'])['message_id']) if reference else None
        record['response']={'message_id':response['id'],'content':response['content']} if response else None
        record.pop('source_hashes',None);record.pop('privacy_guard',None)
    valid={r['source_message_id']:r for r in records};record=valid.get(message)
    saved=(db.one('SELECT message_id FROM system1_turns WHERE user_id=? AND session_id=? AND message_id=?',(user,session,message))
        if db.one("SELECT name FROM sqlite_master WHERE type='table' AND name='system1_turns'") else None)
    result={'journal_status':'recorded' if record else 'hidden' if saved else 'not_recorded',
        'record':record,'handoffs':[],'reuse':{'used_by_this_prompt':[],'this_prompt_results_used_later':[]},
        'inspection_only':True,'captured_at':time.time(),
        'stores':{'conversation':'Shared short-term conversation memory',
            'journal':'Legacy System 1 records · historical inspection only',
            'checkpoint':'Main DeepAgent execution checkpoints · separate from conversation memory'},
        'limitation':'Recorded inputs and tool execution evidence show what was supplied or reused; they cannot prove which facts influenced an LLM answer.'}
    if record and record.get('execution_architecture')=='deepagent_system1_v2':
        result['stores']['journal']='No separate System 1 journal; state belongs to the main DeepAgent checkpoint'
    if (saved or message in audit) and not record:
        result.update(reason='The journal is hidden because source visibility, content or privacy settings changed.',main_status='not_available')
        return result
    events=db.rows('''SELECT e.id,e.kind,e.payload,r.id run_id,r.status run_status FROM events e JOIN runs r ON r.id=e.run_id
        WHERE r.user_id=? AND r.session_id=? AND e.kind IN
        ('system1_handoff','system1_model_handoff','system1_result_reused') ORDER BY e.id''',(user,session))
    graphs=[];models=[]
    for event in events:
        data=json.loads(event['payload']);current=data.get('current_message_id')
        if event['kind']=='system1_result_reused':
            reference=data.get('reference') or {};origin=reference.get('source_message_id')
            if origin not in valid or current not in visible:continue
            reused={'event_id':event['id'],'run_id':event['run_id'],'consumer_message_id':current,
                'tool':data['tool'],'created_at':data.get('created_at'),**reference}
            if current==message:result['reuse']['used_by_this_prompt'].append(reused)
            if origin==message:result['reuse']['this_prompt_results_used_later'].append(reused)
        elif current==message or message in data.get('journal_message_ids',[]):
            item={**data,'event_id':event['id'],'run_id':event['run_id'],'run_status':event['run_status'],
                'journal_message_ids':[mid for mid in data.get('journal_message_ids',[]) if mid in valid]}
            (graphs if event['kind']=='system1_handoff' else models).append(item)
    for graph in graphs:
        matched=[m for m in models if m['run_id']==graph['run_id'] and m.get('current_message_id')==graph.get('current_message_id')]
        call_ids=set(graph.get('completed_call_ids',[]))
        evidence=[{'source_message_id':r['source_message_id'],'context':r.get('resolved_context'),
            'resolved_task':r.get('resolved_task'),'tool_call':call,'response':r.get('response'),
            'memory_reference':r.get('memory_reference')} for r in records for call in r.get('tool_calls',[])
            if call['call_id'] in call_ids]
        result['handoffs'].append({**graph,'relationship':'this_prompt' if graph.get('current_message_id')==message else 'historical_evidence',
            'status':'resume_reference_only' if graph['delivery']=='resume_reference_only' else 'submitted_to_model' if matched else
                'middleware_completed_without_model' if graph['delivery']=='system1_middleware' else 'submitted_to_graph',
            'model_submission_at':matched[0].get('created_at') if matched else None,'completed_evidence':evidence})
    own=[h for h in result['handoffs'] if h['relationship']=='this_prompt']
    result['main_status']=('submitted_to_model' if any(h['status']=='submitted_to_model' for h in own) else
        own[-1]['status'] if own else 'not_invoked' if record and record['status']=='handled_by_system1' else 'not_recorded')
    if not record:result['reason']='No durable System 1 journal was recorded for this prompt. Older turns are not reconstructed.'
    return redact(result,max_string=None)
