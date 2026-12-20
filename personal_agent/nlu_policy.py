"""Application decisions derived from the interpreted task, never authorization."""
CORE_HEADS=('topics','intents','complexity','dialogue_act')
DERIVED_HEADS=('memory_required','memory_scopes','subagents')
ENTITY_TYPES={'restaurant','hotel','product','event','venue','other_entity'}


def apply(prediction,raw=None):
    p=prediction.model_dump() if hasattr(prediction,'model_dump') else dict(prediction)
    scopes=[]
    if any(e['type'] in ENTITY_TYPES and e.get('condition','stated')=='stated' for e in p.get('entities',[])):
        scopes.append('entity_context')
    elif any(t not in {'General','Unknown'} for t in p['topics']) or set(p['intents'])&{'state_preference','correct_preference','forget_memory'}:
        scopes.append('user_context')
    if 'recall_history' in p['intents']:scopes.append('history')
    p.update(memory_scopes=scopes,memory_required=bool(scopes),subagents=[])
    p['confidence']={**p.get('confidence',{}),**{k:1. for k in DERIVED_HEADS}}
    if raw is not None:
        raw.update(memory_scopes=[{'label':v,'confidence':1.} for v in scopes or ['none']],
            memory_required={'label':'yes' if scopes else 'no','confidence':1.},
            subagents=[{'label':'none','confidence':1.}],_route_authority='execution_gate')
        raw.setdefault('_derived_fields',{}).update({k:'task_context_policy' if k!='subagents' else 'execution_gate' for k in DERIVED_HEADS})
    return p
