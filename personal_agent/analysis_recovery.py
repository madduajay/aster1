"""Failed interpretation repaired by DeepAgent's native model node.

No task is executed here. ProviderStrategy supplies the schema, middleware
validates ownership/spans, and the existing native graph resumes planning.
"""
from langchain_core.messages import SystemMessage

from .nlu_schema import Entity,Prediction,stored,save


class AnalysisRecoveryError(ValueError):
    """Interpretation could not be recovered; do not synthesize an answer."""


def required(context):
    analysis=context.get('turn_analysis') or {}
    return not analysis.get('accepted') and analysis.get('status') in {'partial','unavailable'}


def begin(analyzer,user,session,message):
    from .nlu_schema import fingerprint
    analysis=stored(analyzer.db,user,session,message)
    if not analysis or not required({'turn_analysis':analysis}):
        raise AnalysisRecoveryError('Analysis source is no longer recoverable')
    sources=analyzer.sources(user,session,message)
    analysis['source_hashes']={**analysis.get('source_hashes',{}),
        **{str(m['id']):fingerprint(m['content']) for m in sources}}
    analysis['recovery']={'status':'started','mechanism':'native_provider_strategy','new_l0_writes':0}
    save(analyzer.db,user,session,message,analysis)


def specification(analyzer,user,session,message):
    analysis=stored(analyzer.db,user,session,message)
    if not analysis or not required({'turn_analysis':analysis}):
        raise AnalysisRecoveryError('Analysis source is no longer recoverable')
    selection=analysis.get('recovery_selection')
    # Never replace retained local fields with an unconstrained full repair.
    if analysis.get('status')=='partial' and not selection:
        raise AnalysisRecoveryError('Partial analysis lacks its retained selection')
    sources=analyzer.sources(user,session,message)
    schema,messages=analyzer.repair_spec(selection,sources[-1],sources,
        analysis.get('checkpoint_entities',[]),mode=analysis['requested_mode'])
    messages.append(SystemMessage(content='Recover the failed turn interpretation only. Do not answer the user, '
        'perform actions or claim a lookup completed. The native agent will plan and execute after source validation.'))
    return schema,messages


def complete(analyzer,user,session,message,patch,duration_ms):
    """Use the same merge policy and stricter source validation on recovery."""
    analysis=stored(analyzer.db,user,session,message)
    if not analysis or analysis.get('recovery',{}).get('status')!='started' or not analysis.get('source_hashes'):
        raise AnalysisRecoveryError('Recovery sources changed or recovery was not started')
    schema,_=specification(analyzer,user,session,message)
    response=schema.model_validate(patch).model_dump()
    if isinstance(response.get('entities'),dict):
        groups=response['entities']
        if any(e['type']!=kind for kind,rows in groups.items() for e in rows):
            raise AnalysisRecoveryError('Invalid entity group')
        response['entities']=[e for rows in groups.values() for e in rows]
    current=analyzer.sources(user,session,message)[-1]
    def entities(values):
        return [e.model_dump() for e in analyzer._validate_entities(
            [Entity.model_validate(e) for e in values],[current],strict=True)]
    selection=analysis.get('recovery_selection')
    if selection:
        from .nlu_merge import merge
        merged=merge(selection,response,entities)
        analysis.update(prediction=merged['base'],field_sources=merged['field_sources'],entity_sources=merged['entity_sources'])
    else:
        from .nlu_policy import CORE_HEADS,DERIVED_HEADS,apply
        data={k:response[k]['value'] for k in CORE_HEADS}
        data.update(entities=entities(response['entities']),confidence={k:response[k]['confidence'] for k in CORE_HEADS})
        p=analyzer._validate(Prediction.model_validate(apply(data)),[current],strict=True)
        analysis.update(prediction=p.model_dump(),field_sources={k:{'backend':'llm','status':'resolved',
            'confidence':p.confidence[k],'score_type':'llm_self_reported'} for k in p.confidence},
            entity_sources=[{**e.model_dump(),'backend':'llm','condition_backend':'llm','score_type':'llm_self_reported'} for e in p.entities])
        for head in DERIVED_HEADS:
            analysis['field_sources'][head].update(backend='capability_policy',score_type='derived_policy')
    # Includes prompt/source hash validation before publication.
    fresh=stored(analyzer.db,user,session,message)
    if not fresh or fresh.get('source_hashes')!=analysis.get('source_hashes') or not required({'turn_analysis':fresh}):
        raise AnalysisRecoveryError('Analysis sources changed during recovery')
    provider='laya' if analysis['requested_mode']=='laya' else 'gliner'
    retained=any(v.get('backend') in {provider,'hybrid'} for v in analysis.get('field_sources',{}).values()) or any(
        e.get('backend')==provider for e in analysis.get('entity_sources',[]))
    analysis.update(status='completed',accepted=True,backend='hybrid' if retained else 'llm',
        unresolved_fields=[],recovery={'status':'recovered','mechanism':'native_provider_strategy',
            'fields':list(schema.model_fields),'duration_ms':duration_ms,'new_l0_writes':0})
    analysis.pop('error',None);analysis.pop('recovery_selection',None)
    from .model_tasks import contract
    analysis['tool_task']=contract(analysis,message)
    save(analyzer.db,user,session,message,analysis)
    return stored(analyzer.db,user,session,message)


def failed(analyzer,user,session,message,exc):
    analysis=stored(analyzer.db,user,session,message)
    if analysis:
        analysis['recovery']={'status':'failed','error_type':type(exc).__name__,
            'mechanism':'native_provider_strategy','new_l0_writes':0}
        save(analyzer.db,user,session,message,analysis)
