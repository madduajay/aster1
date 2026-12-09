"""Saved-evidence judging only: no adapter, harness, tools or dreaming execution."""
import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4

from ..schemas.models import RunRecord,Scenario
from ..adapters.tracing import sanitize
from .reports import REEVALUATION_JUDGES,retain_technical_checks,validate_reevaluation


def load_source(path,run_id=None):
    path=Path(path)
    if path.stat().st_size>20_000_000:raise ValueError('Source report exceeds 20 MB')
    raw=path.read_bytes()
    try:
        doc=json.loads(raw)
        if doc.get('schema_version')!='1.0':raise ValueError()
        rows=doc['runs']
        if run_id:rows=[r for r in rows if r.get('run_id')==run_id]
        if len(rows)!=1:raise ValueError('Select exactly one source run using --run-id')
        source=RunRecord.model_validate(rows[0])
    except (KeyError,TypeError,ValueError):
        raise ValueError('Invalid/ambiguous source report; specify --run-id for multi-run reports') from None
    ids=[e.evaluator_id for e in source.evaluations]
    if len(ids)!=len(set(ids)):raise ValueError('Source contains duplicate evaluator IDs')
    if not any(e.group=='technical' for e in source.evaluations):
        raise ValueError('Source has no technical checks; select the original complete report')
    # Never change evidence through redaction while retaining measured verdicts.
    if sanitize(source.model_dump())!=source.model_dump():
        raise ValueError('Source is not fully redacted/bounded; use a safely captured report')
    return source,hashlib.sha256(raw).hexdigest()


async def reevaluate_saved(source,source_report,source_sha256,registry):
    if not any(e.group=='technical' for e in source.evaluations):
        raise ValueError('Source has no technical checks; select the original complete report')
    if len({e.evaluator_id for e in source.evaluations})!=len(source.evaluations):
        raise ValueError('Source contains duplicate evaluator IDs')
    if sanitize(source.model_dump())!=source.model_dump():
        raise ValueError('Source is not fully redacted/bounded; use a safely captured report')
    if not getattr(registry,'judge_model',None):raise ValueError('Reevaluation requires an explicitly configured LLM judge')
    record=source.model_copy(deep=True)
    record.run_id='reeval-'+uuid4().hex
    record.evaluations=[]
    for key in ('retained_technical_checks','reevaluation'):record.metadata.pop(key,None)
    record.input_data.pop('trajectory_judges',None)
    record.input_data.pop('deepeval_judges',None)
    record.input_data['provenance']='Saved-execution reevaluation: original technical checks retained; LLM judges refreshed. Harness and tools not replayed.'
    record.metadata.update(created_at=time.time(),evaluated_at=time.time(),
        reeval_source_run_id=source.run_id,reeval_source_report=str(source_report),reeval_source_sha256=source_sha256,
        judge_model=registry.judge_model,judge_calibrated=False,harness_replayed=False)
    record.metadata['evaluator_versions']={eid:registry.entries[eid].version for eid in REEVALUATION_JUDGES}
    scenario=Scenario(schema_version='1.0',id=record.scenario_id,category='harness',fixture='saved-execution',
        mode=record.mode,steps=[{'type':'prompt','text':'Saved evidence only; never executed'}],evaluators=list(REEVALUATION_JUDGES))
    registry.validate(scenario)
    await registry.evaluate(scenario,record)
    retain_technical_checks(source,record,source_report)
    validate_reevaluation(record)
    # Validate the actual serialized output too; no redaction can alter retained checks.
    final=RunRecord.model_validate(sanitize(record.model_dump()))
    validate_reevaluation(final)
    return final
