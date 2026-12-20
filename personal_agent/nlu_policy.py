"""Application decisions derived from the interpreted task, never authorization."""
CORE_HEADS=('topics','intents','complexity','dialogue_act','action')
DERIVED_HEADS=('memory_required','memory_scopes','subagents')
ENTITY_TYPES={'restaurant','hotel','product','event','venue','other_entity'}


def confidence_threshold(mode='auto'):
    from . import config
    return config.NLU_CONFIDENCE if mode=='auto' else config.LAYA_CONFIDENCE if mode=='laya' else .85


def apply(prediction,raw=None):
    p=prediction.model_dump() if hasattr(prediction,'model_dump') else dict(prediction)
    scopes=[]
    if any(e['type'] in ENTITY_TYPES and e.get('condition','stated')=='stated' for e in p.get('entities',[])):
        scopes.append('entity_context')
    elif any(t not in {'General','Unknown'} for t in p['topics']) or set(p['intents'])&{'state_preference','correct_preference','forget_memory'}:
        scopes.append('user_context')
    if 'recall_history' in p['intents']:scopes.append('history')
    p.update(memory_scopes=scopes,memory_required=bool(scopes),subagents=[])
    p.setdefault('action','other')
    p['confidence']={'action':0.,**p.get('confidence',{}),**{k:1. for k in DERIVED_HEADS}}
    if raw is not None:
        raw.update(memory_scopes=[{'label':v,'confidence':1.} for v in scopes or ['none']],
            memory_required={'label':'yes' if scopes else 'no','confidence':1.},
            subagents=[{'label':'none','confidence':1.}],_route_authority='execution_gate')
        raw.setdefault('_derived_fields',{}).update({k:'task_context_policy' if k!='subagents' else 'execution_gate' for k in DERIVED_HEADS})
    return p


REASONING_INTENTS={'compare','explain','plan','summarize'}


def reasoning_route(prediction,threshold,raw=None):
    p=prediction.model_dump() if hasattr(prediction,'model_dump') else prediction
    high=p.get('complexity')=='high' and p.get('confidence',{}).get('complexity',0)>=threshold
    values=(raw or {}).get('intents',[])
    confident_intent=any(v.get('label') in REASONING_INTENTS and v.get('confidence',0)>=threshold for v in values if isinstance(v,dict))
    if not values:confident_intent=bool(set(p.get('intents',[]))&REASONING_INTENTS and p.get('confidence',{}).get('intents',0)>=threshold)
    return high or confident_intent


def route_action(prediction,raw,threshold):
    """Execution policy: System 2 selects its own tools after interpretation."""
    if not reasoning_route(prediction,threshold,raw):return
    prediction['action']='planning_or_reasoning';prediction['confidence']['action']=1.
    raw['action']={'label':'planning_or_reasoning','confidence':1.}
    raw.setdefault('_derived_fields',{})['action']='confident_system2_route'
