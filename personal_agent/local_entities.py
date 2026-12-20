"""Bounded span-only inference on the already loaded GLiNER worker."""
import asyncio
import math

from . import config
from .nlu_schema import COMMON_ENTITIES,DOMAIN_ENTITIES,MODEL_ID


def labels(domain,stage):
    if domain not in {'dining','hotels','flights'}:raise ValueError('Unknown extraction domain')
    if stage=='candidates':
        key={'dining':'restaurant','hotels':'hotel','flights':'airline'}[domain]
        from .gliner_schema import ENTITY_HINTS
        return {key:ENTITY_HINTS.get(key,DOMAIN_ENTITIES['Dining' if domain=='dining' else 'Travel'][key])}
    if stage!='task':raise ValueError('Unknown extraction stage')
    from .gliner_schema import entity_labels
    return entity_labels(['Dining' if domain=='dining' else 'Travel'])


def infer(model,text,entity_labels):
    import torch
    from .gliner_schema import canonical_entity_type
    found=[]
    # Bound encoder input without silently ignoring the tail of a research answer.
    for offset in range(0,len(text),2000):
        start=max(0,offset-200);part=text[start:offset+2200]
        with torch.inference_mode():
            raw=model.extract(part,model.create_schema().entities(entity_labels),
                include_confidence=True,include_spans=True)
        for kind,values in raw.get('entities',{}).items():
            if kind not in entity_labels:continue
            for value in values:
                begin,end=value.get('start'),value.get('end');score=value.get('confidence')
                if (type(begin) is not int or type(end) is not int or not 0<=begin<end<=len(part)
                    or part[begin:end]!=value.get('text') or not isinstance(score,(float,int))
                    or not math.isfinite(score) or not 0<=score<=1):continue
                found.append({'type':canonical_entity_type(kind),'text':value['text'],'start':start+begin,'end':start+end,'confidence':score})
    return list({(e['type'],e['start'],e['end']):e for e in sorted(found,key=lambda e:e['confidence'])}.values())


async def extract(analyzer,text,domain,stage):
    entity_labels=labels(domain,stage)
    reason=('gliner_disabled' if not config.NLU_ENABLED else 'input_exceeds_local_budget' if len(text)>16000 else
        'model_unavailable' if analyzer.model is None else
        'local_model_busy' if analyzer.inflight is not None and not analyzer.inflight.done() else None)
    base={'model':MODEL_ID,'revision':analyzer.revision,'used':False,'entities':[],
        'score_type':'model_score_uncalibrated','threshold':config.NLU_CONFIDENCE}
    if reason:return {**base,'reason':reason}
    analyzer.inflight=asyncio.get_running_loop().run_in_executor(analyzer.executor,infer,analyzer.model,text,entity_labels)
    analyzer.inflight.add_done_callback(lambda future:future.exception() if not future.cancelled() else None)
    try:
        entities=await asyncio.wait_for(asyncio.shield(analyzer.inflight),config.NLU_TIMEOUT)
        return {**base,'used':True,'entities':entities}
    except TimeoutError:return {**base,'used':True,'reason':'local_model_timeout'}
    except Exception:return {**base,'used':True,'reason':'local_prediction_invalid'}
