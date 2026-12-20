"""Bind model-selected actions to registered tools; never parse user language."""
from availability.capabilities import CAPABILITIES

DOMAIN_TOPIC={'dining':'Dining','hotels':'Travel','flights':'Travel','activities':'Entertainment',
    'destinations':'Travel','cars':'Travel','transfers':'Travel','travel':'Travel'}
SLOTS={'destination':{'city','destination','airport'},'location':{'city','destination','address'},
    'venue':{'restaurant'},'hotel':{'hotel'},'guests':{'adults'},'party_size':{'party_size'},
    'rooms':{'rooms'},'passengers':{'passengers'},'cabin':{'cabin'}}
REASONING={'plan','compare','explain','summarize','create_content','prepare_booking','request_booking',
    'modify_booking','cancel_booking','monitor_availability','stop_monitoring'}


def missing_slots(prediction):
    """An omitted required slot warrants model review, never parser completion."""
    p=prediction.model_dump() if hasattr(prediction,'model_dump') else prediction
    cap=CAPABILITIES.get(p.get('action'))
    if not cap:return []
    found={e['type'] for e in p.get('entities',[]) if e.get('condition','stated')=='stated'}
    return [slot for slot in cap.required if not found&SLOTS.get(slot,{slot})]


def contract(analysis,message_id):
    p=analysis['prediction'];cap=CAPABILITIES.get(p.get('action'))
    if not cap:return None
    bounded=not cap.mutation and p['complexity'] in {'low','medium'} and not set(p['intents'])&REASONING
    return {'schema_version':'model-tool-task-v1','action':cap.name,'domain':cap.domain,
        'topic':DOMAIN_TOPIC[cap.domain],'action_status':'resolved','mutation':cap.mutation,
        'required_parameters':list(cap.required),'entities':p['entities'],
        'source_message_id':message_id,'source_message_ids':sorted({message_id,*[e['source_message'] for e in p['entities']]}),
        'dialogue_act':p['dialogue_act'],'bounded':bounded,'unresolved':[],
        'context_policy':{'scopes':p['memory_scopes'],'authority':'interpreted_task_policy'},
        'parameter_backend':'model_entities','classification_backend':analysis['backend'],
        'action_backend':analysis.get('field_sources',{}).get('action',{}).get('backend',analysis['backend']),
        'action_confidence':p.get('confidence',{}).get('action',0),
        'local_entity_model_called':analysis.get('requested_mode')=='auto' and bool(analysis.get('gliner_attempt'))}
