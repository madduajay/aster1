"""Field-level selection and constrained repair. No model calls or persistence."""
import re
from copy import deepcopy
from typing import Literal

from pydantic import BaseModel,ConfigDict,Field,create_model

from .nlu_schema import Prediction,Entity,DOMAIN_ENTITIES,INTENTS

HEADS=('topics','intents','complexity','memory_required','memory_scopes','subagents','dialogue_act')
LISTS={'topics','intents','memory_scopes','subagents'}
REFERENCES=re.compile(r'\b(?:that|those|it|same|above|again|there|these|them|previous|earlier)\b',re.I)
NEGATION=re.compile(r"\b(?:not|no|never|without|except|avoid|exclude|instead|don't|dont)\b",re.I)
NEGATED_ACTION=re.compile(r"\b(?:don't|do not|never|not|avoid)\s+(?:book|reserve|cancel|buy|purchase|modify|monitor)\b",re.I)
NAMED={'restaurant','hotel','product','person','organization','venue','event','model','website','other_entity'}
GENERIC_NAMES={'restaurant','restaurants','dining venue','dining venues','hotel','hotels','product','products',
    'venue','venues','event','events','person','people','organization','organizations','model','models'}


class EntityCondition(BaseModel):
    model_config=ConfigDict(extra='forbid')
    type:str
    source_message:int
    start:int
    end:int
    condition:Literal['stated','excluded','unknown']
    confidence:float=Field(ge=0,le=1)


def entity_key(entity):
    if isinstance(entity,Entity):entity=entity.model_dump()
    return (entity['source_message'],entity['start'],entity['end'],entity['type'])


def patch_schema(fields):
    """The provider cannot return heads that were not requested for repair."""
    definitions={}
    for name in fields:
        if name=='entities':definitions[name]=(list[Entity],Field(max_length=80))
        elif name=='entity_conditions':definitions[name]=(list[EntityCondition],Field(max_length=80))
        else:
            score=create_model('Resolve_'+name,__config__=ConfigDict(extra='forbid'),
                value=(Prediction.model_fields[name].annotation,...),confidence=(float,Field(ge=0,le=1)))
            definitions[name]=(score,...)
    return create_model('TurnFieldRepair',__config__=ConfigDict(extra='forbid'),**definitions)


def select(p,raw,text,threshold,*,entity_review=False,backend='gliner',score_type='model_score_uncalibrated'):
    base=p.model_dump();sources={};pending={};retained={};candidates={};discarded=[]
    for head in HEADS:
        values=raw.get(head)
        values=values if isinstance(values,list) else [values] if isinstance(values,dict) else []
        if head in LISTS and values:
            high=[];low=[];scores={}
            for item in values:
                label=item['label'];score=item['confidence']
                (high if score>=threshold else low).append(label);scores[label]=score
            if head=='topics':
                specific=[v for v in high if v not in {'Unknown','General'}]
                if specific:
                    for label in [v for v in high+low if v in {'Unknown','General'}]:
                        discarded.append({'field':head,'value':label,'reason':'fallback_label_with_specific_topic','confidence':scores[label]})
                    high=specific;low=[v for v in low if v not in {'Unknown','General'}]
                else:low=list(dict.fromkeys(low+high));high=[]
            if head=='intents' and 'unknown' in high:
                high.remove('unknown');low.append('unknown')
            none='none' in high
            meaningful=[v for v in high if v!='none']
            if none and meaningful:low.append('none')
            high=meaningful
            base[head]=high
            scores={v:scores[v] for v in high}
            if not low and (high or none):
                confidence=min(scores.values()) if scores else next(v['confidence'] for v in values if v['label']=='none')
                sources[head]={'backend':backend,'confidence':confidence,'score_type':score_type,
                    'status':'resolved','value_scores':scores}
                base['confidence'][head]=confidence
            else:
                pending[head]='uncertain_labels';retained[head]=high;candidates[head]=low
                sources[head]={'backend':backend if high else 'pending','status':'pending',
                    'value_scores':scores,'retained_values':high}
        elif p.confidence[head]>=threshold:
            sources[head]={'backend':backend,'confidence':p.confidence[head],
                'score_type':score_type,'status':'resolved'}
        else:pending[head]='low_confidence';sources[head]={'backend':'pending','status':'pending'}

    def review(head,reason):
        pending[head]=reason;retained.pop(head,None)
        sources[head]={'backend':'pending','status':'pending','reason':reason}

    for head in raw.get('_coverage_review_heads',[]):
        if head not in LISTS:continue
        high=base[head];scores=sources[head].get('value_scores',{})
        retained[head]=high
        candidates[head]=[v for v in raw.get('_label_candidates',{}).get(head,[]) if v not in high]
        pending[head]='multilabel_coverage_requires_review'
        sources[head]={'backend':backend if high else 'pending','status':'pending',
            'value_scores':{v:scores[v] for v in high},'retained_values':high}
    for head in raw.get('_review_heads',[]):
        if head in HEADS:review(head,'local_label_capacity_or_coverage')
    reference=bool(REFERENCES.search(text));negative=bool(NEGATION.search(text))
    if reference and not raw.get('_conversation_context'):
        # A text-only model cannot qualify a pronoun's topic/agent from history.
        for head in ('topics','subagents','dialogue_act'):review(head,'requires_conversation_reference')
    if NEGATED_ACTION.search(text):review('intents','negated_action_requires_interpretation')
    if backend=='laya' and 'topics' in pending and not raw.get('_route_authority'):
        supported={agent for topic,agent in [('Dining','dining'),('Travel','travel')]
            if topic in retained.get('topics',[])}
        if not supported:
            review('subagents','unresolved_topic_requires_agent_review')
        elif not base['subagents'] and set(base['intents'])&{'research','recommend','compare','plan',
                'check_availability','prepare_booking','request_booking','modify_booking','cancel_booking'}:
            review('subagents','conflicting_topic_and_subagent')
        else:
            # An uncertain additional topic cannot erase a separately confident,
            # corroborated specialist. Uncorroborated suggestions still need review.
            scores=sources['subagents'].get('value_scores',{})
            keep=[v for v in base['subagents'] if v in supported]
            uncertain=list(dict.fromkeys([*candidates.get('subagents',[]),
                *[v for v in base['subagents'] if v not in supported]]))
            if uncertain or 'subagents' in pending:
                base['subagents']=keep;retained['subagents']=keep;candidates['subagents']=uncertain
                pending['subagents']='uncertain_topics_require_agent_review'
                sources['subagents']={'backend':backend if keep else 'pending','status':'pending',
                    'value_scores':{v:scores[v] for v in keep},'retained_values':keep}
    if 'topics' not in pending and 'subagents' not in pending and not (raw.get('_capability_action') or raw.get('_route_authority')):
        expected={agent for topic,agent in [('Dining','dining'),('Travel','travel')] if topic in base['topics']}
        actions={'research','recommend','compare','plan','check_availability','prepare_booking','request_booking','modify_booking','cancel_booking'}
        if set(base['subagents'])-expected or expected and set(base['intents'])&actions and not set(base['subagents'])&expected:
            review('subagents','conflicting_topic_and_subagent')
    if 'memory_required' not in pending and 'memory_scopes' not in pending and base['memory_required']!=bool(base['memory_scopes']):
        head=min(('memory_required','memory_scopes'),key=lambda k:base['confidence'][k])
        review(head,'inconsistent_memory_fields')
    for head,parent in raw.get('_derived_fields',{}).items():
        if head in sources:sources[head]['derived_from']=parent
    for head,check in raw.get('_verification_checks',{}).items():
        if head in sources:sources[head]['verification']=check

    locked_entities=[];uncertain=[];conditions=[];entity_sources=[]
    for e in base['entities']:
        generic=e['type'] in NAMED and e['text'].casefold().strip() in GENERIC_NAMES
        if e['confidence']<threshold or generic:
            uncertain.append(e);continue
        if negative:
            conditions.append({k:e[k] for k in ('type','source_message','start','end')});e={**e,'condition':'unknown'}
        locked_entities.append(e)
        entity_sources.append({**{k:e[k] for k in ('type','source_message','start','end')},
            'backend':backend,'score_type':score_type,'confidence':e['confidence'],
            'condition_backend':'pending' if negative else backend})
    base['entities']=locked_entities
    aliases={'Transactions':'Spending','Entertainment':'Events'}
    uncovered=any(aliases.get(topic,topic) not in DOMAIN_ENTITIES for topic in base['topics'])
    if uncertain or entity_review or uncovered or 'topics' in pending and not retained.get('topics'):
        pending['entities']='uncertain_or_uncovered_entity_spans'
    if conditions:pending['entity_conditions']='entity_polarity_requires_interpretation'
    if raw.get('_route_authority'):
        from .nlu_policy import DERIVED_HEADS
        for head in DERIVED_HEADS:
            pending.pop(head,None);retained.pop(head,None);candidates.pop(head,None)
            sources[head]={'backend':'capability_policy','derived_from':raw['_derived_fields'][head],
                'status':'resolved','confidence':1.,'score_type':'derived_policy'}
    return {'base':base,'field_sources':sources,'pending':pending,'retained':retained,'candidates':candidates,
        'locked_entities':locked_entities,'uncertain_entities':uncertain,'entity_conditions':conditions,
        'entity_sources':entity_sources,'discarded_candidates':discarded,
        'semantic_flags':{'references':reference,'negation':negative},'route_authority':raw.get('_route_authority')}


def merge(selection,patch,validate_entities):
    """Merge only requested fields; locked classifications and spans never change."""
    out=deepcopy(selection);base=out['base'];sources=out['field_sources']
    if set(patch)!=set(out['pending']):raise ValueError('Repair fields do not match requested fields')
    for head in HEADS:
        if head not in patch:continue
        value=patch[head]['value'];confidence=patch[head]['confidence']
        locked=out['retained'].get(head,[])
        if head in LISTS:
            value=list(dict.fromkeys([*locked,*value]))
            if head=='topics':
                places={e['text'].casefold() for e in out['locked_entities'] if e['type'] in {'city','country','neighborhood','address','landmark'}}
                value=[v for v in value if v in locked or v.casefold() not in places]
                if any(v not in {'General','Unknown'} for v in value):value=[v for v in value if v not in {'General','Unknown'}]
        base[head]=value
        retained_scores=sources[head].get('value_scores',{})
        base['confidence'][head]=min([confidence,*retained_scores.values()])
        sources[head]={'backend':'hybrid' if locked else 'llm','status':'resolved',
            'confidence':base['confidence'][head],'score_type':'mixed' if locked else 'llm_self_reported',
            'retained_values':locked,'value_scores':retained_scores,'llm_confidence':confidence,
            'reason':out['pending'][head]}
    if 'entities' in patch:
        # The LLM supplies only additions or disputed spans, never the locked set.
        candidates=validate_entities(patch['entities'])
        known={entity_key(e) for e in base['entities']}
        for e in candidates:
            key=entity_key(e)
            if key in known:continue
            # Another type at the exact same source span cannot overwrite a
            # confident original entity through a duplicate addition.
            if any(key[:3]==old[:3] for old in known):continue
            base['entities'].append(e);known.add(key)
            out['entity_sources'].append({**{k:e[k] for k in ('type','source_message','start','end')},
                'backend':'llm','confidence':e['confidence'],'score_type':'llm_self_reported','condition_backend':'llm'})
    if 'entity_conditions' in patch:
        wanted={entity_key(e) for e in out['entity_conditions']};decisions={}
        for e in patch['entity_conditions']:
            key=entity_key(e)
            if key not in wanted or key in decisions:raise ValueError('Invalid entity condition reference')
            decisions[key]=e
        if set(decisions)!=wanted:raise ValueError('Missing entity condition decision')
        for entity,provenance in zip(base['entities'],out['entity_sources']):
            if entity_key(entity) in decisions:
                decision=decisions[entity_key(entity)];entity['condition']=decision['condition']
                provenance.update(condition_backend='llm',condition_confidence=decision['confidence'])
    if out.get('route_authority'):
        from .nlu_policy import apply
        base=apply(base)
    prediction=Prediction.model_validate(base)
    if set(prediction.intents)-set(INTENTS):raise ValueError('Repair supplied an unknown intent')
    if any(not topic.strip() or len(topic)>80 for topic in prediction.topics):raise ValueError('Invalid topic label')
    if prediction.memory_required!=bool(prediction.memory_scopes):raise ValueError('Repair leaves memory fields inconsistent')
    if any(e.condition=='unknown' for e in prediction.entities):raise ValueError('Entity polarity remains uncertain')
    out['base']=prediction.model_dump();out['pending']={}
    return out
