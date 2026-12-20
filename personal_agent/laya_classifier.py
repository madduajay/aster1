"""Local capability and general classification with grounded-parameter reuse."""
import asyncio,concurrent.futures,json,math
from . import config
from .nlu_schema import INTENTS,DIALOGUE,Prediction

MODEL_ID='convaiinnovations/laya'
REVISION='55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851'
SCORE_TYPE='option_probability_uncalibrated'
QUESTION_SCHEMA_VERSION='aster_laya_v4_capabilities'
TOPIC_DESCRIPTIONS={
    'Dining':'restaurants or dining', 'Travel':'travel, hotels or flights',
    'Spending':'spending totals, budgets or spending breakdowns',
    'Transactions':'individual purchases, payments or transaction records',
    'Accounts':'bank or card accounts', 'Benefits':'card or membership benefits',
    'Offers':'merchant offers or discounts', 'Shopping':'shopping or products',
    'Lifestyle':'personal lifestyle or interests', 'Events':'events or activities',
    'Entertainment':'entertainment', 'General':'general knowledge or conversation',
    'Unknown':'an unclear or unrecognized topic',
}


def questions(topics):
    """Small contrastive choices; list coverage is repaired, never assumed complete."""
    result={};mapping={}
    topic_groups=[['Dining','Travel','Spending','Transactions','Accounts','Benefits'],
        ['Offers','Shopping','Lifestyle','Events','Entertainment'],['General','Unknown']]
    extra=[v for v in dict.fromkeys(topics) if v not in TOPIC_DESCRIPTIONS]
    topic_groups.extend(extra[i:i+6] for i in range(0,len(extra),6))
    intent_groups=[['answer_question','explain','research','recommend','compare','plan'],
        ['check_availability','prepare_booking','request_booking','modify_booking','cancel_booking','check_status'],
        ['account_lookup','transaction_lookup','spending_aggregation','benefit_lookup','offer_lookup'],
        ['recall_history','state_preference','correct_preference','forget_memory','summarize'],
        ['monitor_availability','stop_monitoring','create_content','generate_image','navigate_website','website_interaction']]
    for head,groups,descriptions,instruction in [
            ('topics',topic_groups,{v:TOPIC_DESCRIPTIONS.get(v,v) for v in topics},'Which topic best describes the user request?'),
            ('intents',intent_groups,INTENTS,'Which action is the user requesting?')]:
        for index,labels in enumerate(groups):
            labels=[v for v in labels if v in descriptions]
            if not labels:continue
            key=head+'_'+str(index);mapping[key]=(head,labels)
            result[key]={'type':'choice','instructions':instruction,
                'criteria':{**{v:descriptions[v] for v in labels},'none':'None of these '+('topics' if head=='topics' else 'actions')}}
    mapping['memory_scopes']=('memory_scopes',['user_context','entity_context','history'])
    result['memory_scopes']={'type':'choice','instructions':'Which kind of saved information would help answer this request?',
        'criteria':{'user_context':'Broad user preferences','entity_context':'History of a particular named entity',
            'history':'Previous conversations or events','none':'No saved information would help'}}
    result['subagents']={'type':'choice','instructions':'Which specialist work does the user request?',
        'criteria':{'dining':'Restaurant recommendations, food research or table reservations',
            'travel':'Hotels, flights or travel planning','both':'Both restaurant and travel work',
            'neither':'Neither restaurant nor travel work'}}
    result['complexity']={'type':'choice','instructions':'Classify the work required, not the length or number of filters in the request.',
        'criteria':{'low':'One bounded search or lookup, including dates, location, budget, amenities and guest counts',
            'medium':'Multiple independent tasks or lookups',
            'high':'Planning an itinerary, dependent tasks, open-ended reasoning or unresolved ambiguity'}}
    result['dialogue_act']={'type':'choice','instructions':'What dialogue act does the current user message perform?',
        'criteria':{'standalone_request':'A complete independent request or question',
            'follow_up':'Ask for more detail or a next step about the current subject',
            'clarification_answer':'Supply a detail requested by the assistant',
            'correction':'Correct or replace an earlier detail',
            'acknowledgement':'Only acknowledge or thank, without requesting new work',
            'topic_switch':'Change to an unrelated subject from the preceding conversation',
            'topic_return':'Resume an older subject after discussing another subject'}}
    return result,mapping


def coverage_questions(answers,mapping,threshold):
    """Check completeness separately from label confidence, without lowering either gate."""
    result={}
    for head in ('topics','intents','memory_scopes'):
        labels=[]
        for key,(kind,options) in mapping.items():
            if kind!=head:continue
            p,choice=checked(answers[key],(*options,'none'))
            if choice not in {'none','unknown','Unknown'} and p[choice]>=threshold:labels.append(choice)
        if not labels:continue
        descriptions={**TOPIC_DESCRIPTIONS,**INTENTS,'user_context':'user preferences',
            'entity_context':'history of a specific entity','history':'past conversations'}
        nominated='; '.join(descriptions.get(v,v) for v in labels)
        result[head]={'type':'choice','instructions':'Check whether the nominated '+head.replace('_',' ')+' cover the ENTIRE current request. '+
            'A second task or subject must not be omitted. Nominated: '+nominated,
            'criteria':{'complete':'The nominated labels fully cover the request',
                'additional':'The request includes another '+head.replace('_',' ')+' beyond the nominated labels'}}
    if answers['complexity']['choice']=='low' and answers['complexity']['probabilities']['low']<threshold:
        result['bounded_task']={'type':'choice','instructions':'Can this request be answered with one independent search or lookup, including its explicit filters and dates?',
            'criteria':{'yes':'One independent search or lookup','no':'Multiple tasks, planning or reasoning'}}
    if answers['dialogue_act']['choice']=='standalone_request' and answers['dialogue_act']['probabilities']['standalone_request']<threshold:
        result['standalone_request']={'type':'choice','instructions':'Is this a complete independent request, rather than a correction, an acknowledgement or a reply requiring earlier dialogue?',
            'criteria':{'yes':'Complete independent request','no':'Needs preceding conversation'}}
    return result


def checked(answer,options):
    probabilities=answer.get('probabilities')
    if not isinstance(probabilities,dict) or set(probabilities)!=set(options):raise ValueError('Invalid Laya option probabilities')
    if any(not isinstance(v,(int,float)) or not math.isfinite(v) or not 0<=v<=1 for v in probabilities.values()):raise ValueError('Invalid Laya probability')
    if abs(sum(probabilities.values())-1)>.01:raise ValueError('Laya probability mass does not sum to one')
    choice=answer.get('choice')
    if choice not in probabilities or probabilities[choice]<max(probabilities.values())-1e-5:raise ValueError('Invalid Laya choice')
    confidence=answer.get('confidence')
    if not isinstance(confidence,(int,float)) or not math.isfinite(confidence) or not 0<=confidence<=1:raise ValueError('Missing Laya native confidence')
    # Choice confidence is normalized entropy, not the probability of the
    # selected answer. The SDK's answer_confidence gate uses max(probabilities).
    # Preserve entropy for inspection, but never compare it to a probability gate.
    reported=answer.get('answer_confidence')
    if reported is not None and (not isinstance(reported,(int,float)) or not math.isfinite(reported)
            or not 0<=reported<=1 or abs(reported-probabilities[choice])>.001):
        raise ValueError('Laya answer confidence disagrees with option probability')
    return probabilities,choice


def convert(answers,mapping,topics,threshold,coverage=None,*,derive_policy=False):
    raw={};heads={};review=[]
    for head in (('topics','intents') if derive_policy else ('topics','intents','memory_scopes')):
        entries=[]
        for key,(kind,labels) in mapping.items():
            if kind!=head:continue
            p,choice=checked(answers[key],(*labels,'none'))
            if choice!='none':entries.append({'label':choice,'confidence':p[choice]})
        positive=sorted((r for r in entries if r['confidence']>=.5),key=lambda r:r['confidence'],reverse=True)
        cap={'topics':4,'intents':8,'memory_scopes':3}[head]
        # Only accepted positives can exhaust the output capacity. Numerous
        # uncertain alternatives must not erase an independently confident label.
        if sum(r['confidence']>=threshold for r in positive)>cap:review.append(head)
        values=[r['label'] for r in positive[:cap]]
        if not entries and head=='memory_scopes':
            probabilities,choice=checked(answers['memory_scopes'],('user_context','entity_context','history','none'))
            entries=[{'label':'none','confidence':probabilities['none']}]
        if not entries:
            fallback={'topics':'Unknown','intents':'unknown','memory_scopes':'none'}[head]
            entries=[{'label':fallback,'confidence':0}]
        raw[head]=entries
        heads[head]=values or (['Unknown'] if head=='topics' else ['unknown'] if head=='intents' else [])
    confidence={head:min(v['confidence'] for v in values) for head,values in raw.items()}
    if not derive_policy:
        p,choice=checked(answers['subagents'],('dining','travel','both','neither'))
        heads['subagents']=['dining','travel'] if choice=='both' else [] if choice=='neither' else [choice]
        confidence['subagents']=p[choice]
        raw['subagents']=[{'label':v,'confidence':p[choice]} for v in heads['subagents'] or ['none']]
    for head,options in [('complexity',('low','medium','high')),('dialogue_act',DIALOGUE)]:
        p,choice=checked(answers[head],options);raw[head]={'label':choice,'confidence':p[choice]}
        heads[head]=choice;confidence[head]=raw[head]['confidence']
    # The scope question already asks whether any saved information would help.
    # Asking that same yes/no question again creates contradictory fallback.
    if not derive_policy:
        scope_p,scope=checked(answers['memory_scopes'],('user_context','entity_context','history','none'))
        heads['memory_required']=scope!='none';confidence['memory_required']=scope_p[scope]
        raw['memory_required']={'label':'yes' if heads['memory_required'] else 'no','confidence':scope_p[scope]}
        raw['_derived_fields']={'memory_required':'memory_scopes'}
    raw['_verification_checks']={}
    for key,head,value in [('bounded_task','complexity','low'),('standalone_request','dialogue_act','standalone_request')]:
        answer=(coverage or {}).get(key)
        if not answer:continue
        probabilities,choice=checked(answer,('yes','no'))
        raw['_verification_checks'][head]={'question':key,'choice':choice,'confidence':probabilities[choice]}
        if choice=='yes' and probabilities[choice]>=threshold and heads[head]==value:
            confidence[head]=probabilities[choice];raw[head]={'label':value,'confidence':probabilities[choice]}
    raw['_review_heads']=review;raw['_entity_review_required']=True
    # Pick-one groups nominate a strong label; they cannot establish that a
    # multi-part request has no other labels in that same group.
    raw['_coverage_review_heads']=[];raw['_coverage_checks']={}
    for head in (('topics','intents') if derive_policy else ('topics','intents','memory_scopes')):
        # A confident "none" covers the entire scope choice, so there cannot
        # be an omitted second positive scope. Positive pick-one nominations
        # still need a separate completeness check for multi-label requests.
        if head=='memory_scopes' and scope=='none' and scope_p[scope]>=threshold:continue
        answer=(coverage or {}).get(head)
        if answer:
            probabilities,choice=checked(answer,('complete','additional'))
            raw['_coverage_checks'][head]={'choice':choice,'confidence':probabilities[choice]}
            if choice=='complete' and probabilities[choice]>=threshold:continue
        raw['_coverage_review_heads'].append(head)
    raw['_label_candidates']={head:[v for kind,labels in mapping.values() if kind==head for v in labels]
        for head in raw['_coverage_review_heads']}
    data={**heads,'confidence':confidence,'entities':[]}
    if derive_policy:
        from .nlu_policy import apply
        data=apply(data,raw)
    return Prediction(**data),raw


class LayaClassifier:
    def __init__(self):
        self.model=None;self.error=None;self.loading=None;self.inflight=None
        self.executor=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='aster-laya')

    def warm(self,after=None):
        if config.LAYA_ENABLED and self.loading is None:
            async def load_after():
                if after is not None:await asyncio.shield(after)
                await asyncio.get_running_loop().run_in_executor(self.executor,self._load)
            self.loading=asyncio.create_task(load_after())

    def _load(self):
        try:
            path=config.LAYA_MODEL_PATH;manifest=json.loads((path/'aster_model.json').read_text())
            if manifest['model']!=MODEL_ID or manifest['revision']!=REVISION:raise ValueError('Unexpected Laya checkpoint')
            definition=json.loads((path/'encoder/config.json').read_text())
            if definition.get('model_type')!='modernbert' or definition.get('auto_map'):raise ValueError('Unsupported Laya encoder')
            import torch
            torch.set_num_threads(min(4,torch.get_num_threads()))
            from laya import Agent
            self.model=Agent(str(path),device='cpu',vegaml=False,backend='eager',expected_sha256=manifest['sha256'])
        except Exception as exc:self.error=type(exc).__name__

    def health(self):
        return {'enabled':config.LAYA_ENABLED,'ready':self.model is not None,'model':MODEL_ID,'revision':REVISION,
            'device':'cpu','loading':bool(self.loading and not self.loading.done()),'error':self.error,
            'confidence_threshold':config.LAYA_CONFIDENCE,'entity_backend':'grounded_parameters_then_llm',
            'question_schema_version':QUESTION_SCHEMA_VERSION,'score_type':SCORE_TYPE,
            'gate_metric':'chosen_option_probability'}

    def _infer(self,text,topics):
        from laya.lang import is_english
        if not is_english(text):raise ValueError('Language outside loaded Laya checkpoint; use LLM fallback')
        if len(self.model.tok.encode(text,add_special_tokens=False))>280:raise ValueError('Input exceeds Laya state budget; do not truncate')
        spec,mapping=questions(topics);answers={}
        spec={k:v for k,v in spec.items() if k not in {'memory_scopes','subagents'}}
        mapping={k:v for k,v in mapping.items() if k in spec}
        # Small bounded batches avoid 50+ simultaneous encoder activations.
        items=list(spec.items())
        for start in range(0,len(items),8):
            response=self.model.predict(text,dict(items[start:start+8]))
            usage=response.get('usage',{})
            if usage.get('state_tokens_dropped',0) or usage.get('truncated_questions'):
                raise ValueError('Laya truncated evidence; use LLM fallback')
            answers.update(response['answers'])
        coverage_spec=coverage_questions(answers,mapping,config.LAYA_CONFIDENCE);coverage={}
        if coverage_spec:
            response=self.model.predict(text,coverage_spec)
            usage=response.get('usage',{})
            if usage.get('state_tokens_dropped',0) or usage.get('truncated_questions'):
                raise ValueError('Laya truncated coverage evidence; use LLM fallback')
            coverage=response['answers']
        prediction,raw=convert(answers,mapping,topics,config.LAYA_CONFIDENCE,coverage,derive_policy=True)
        return prediction,raw,{'answers':answers,'coverage_answers':coverage,
            'derived_fields':raw['_derived_fields'],'question_count':len(spec)+len(coverage_spec),'score_type':SCORE_TYPE,
            'question_schema_version':QUESTION_SCHEMA_VERSION,
            'gating':{'metric':'chosen_option_probability','threshold':config.LAYA_CONFIDENCE,
                'entropy_used_for_gating':False,'calibrated_on_aster':False},
            'language':'english','entity_backend':'llm'}

    async def extract(self,text,topics):
        if not config.LAYA_ENABLED:raise RuntimeError('Laya disabled')
        if self.model is None:raise RuntimeError('Laya not ready')
        if self.inflight is not None and not self.inflight.done():raise RuntimeError('Laya worker busy')
        self.inflight=asyncio.get_running_loop().run_in_executor(self.executor,self._infer,text,topics)
        self.inflight.add_done_callback(lambda task:task.exception() if not task.cancelled() else None)
        return await asyncio.wait_for(asyncio.shield(self.inflight),config.LAYA_TIMEOUT)

    def _action(self,text,options):
        from laya.lang import is_english
        if not is_english(text):raise ValueError('Unsupported language')
        if len(self.model.tok.encode(text,add_special_tokens=False))>280:raise ValueError('Action input exceeds state budget')
        result=self.model.predict(text,{'action':{'type':'choice',
            'instructions':'Which action matches the ENTIRE current request? Parameters are supplied separately; do not choose planning just because a search has dates and filters.',
            'criteria':options}})
        usage=result.get('usage',{})
        if usage.get('state_tokens_dropped',0) or usage.get('truncated_questions'):raise ValueError('Truncated action evidence')
        answer=result['answers']['action'];probabilities,choice=checked(answer,options)
        return {'action':choice,'confidence':probabilities[choice],'answers':{'action':answer},
            'model':MODEL_ID,'revision':REVISION,'score_type':SCORE_TYPE,'schema_version':'capability-action-v1'}

    async def classify_action(self,text,options):
        if not config.LAYA_ENABLED or self.model is None:raise RuntimeError('Laya unavailable')
        if self.inflight is not None and not self.inflight.done():raise RuntimeError('Laya worker busy')
        self.inflight=asyncio.get_running_loop().run_in_executor(self.executor,self._action,text,options)
        self.inflight.add_done_callback(lambda task:task.exception() if not task.cancelled() else None)
        return await asyncio.wait_for(asyncio.shield(self.inflight),config.LAYA_TIMEOUT)

    def close(self):
        if self.loading is not None and not self.loading.done():self.loading.cancel()
        self.executor.shutdown(wait=False,cancel_futures=True)
