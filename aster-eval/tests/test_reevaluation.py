"""Mandatory saved-evidence reevaluation policy; no real users or provider calls."""
import json
from types import SimpleNamespace

import pytest
from aster_eval.schemas.models import RunRecord,Evaluation
from aster_eval.evaluators.registry import Registry,Definition
from aster_eval.runner.reports import REEVALUATION_JUDGES,write_reports,exit_code
from aster_eval.runner.reevaluation import load_source,reevaluate_saved


def original():
    return RunRecord(run_id='original',scenario_id='saved-exchange',repetition=1,mode='mock',model_mode='scripted',
        user_id='synthetic',session_ids=['synthetic-session'],prompts=['Synthetic prompt'],responses=['Synthetic response'],
        evidence=['responses','tools'],metadata={'evaluated_at':123},evaluations=[
            Evaluation(evaluator_id=eid,status='FAIL' if eid=='tool_policy' else 'PASS',
                score=0 if eid=='tool_policy' else 1,reason='Original measured check',mandatory=True)
            for eid in ('response','tool_policy','tool_trace','tool_outcomes','context','retrieval_trace')])


def registry(calls):
    r=Registry();r.judge_model='controlled-test-judge'
    for eid in REEVALUATION_JUDGES:
        async def evaluate(s,record,metric=eid):
            calls.append(metric)
            return {'status':'PASS','score':.9,'reason':'Synthetic judge result'}
        r.register(Definition(eid,evaluate,(),group='reference_free'))
    return r


async def fresh():
    source=original();calls=[]
    result=await reevaluate_saved(source,'original/report.json','source-sha',registry(calls))
    return source,result,calls


async def test_all_checks_mandatory_and_technical_failures_cannot_be_overridden(tmp_path):
    source,result,calls=await fresh()
    assert len(result.evaluations)==6+len(REEVALUATION_JUDGES) and calls==list(REEVALUATION_JUDGES)
    assert result.evaluations[:6]==source.evaluations
    assert result.metadata['harness_replayed'] is False
    assert exit_code([result])==1 # passing LLM judges cannot hide a technical failure
    write_reports(tmp_path/'complete',[result])


@pytest.mark.parametrize('mutation',['remove_technical','change_technical','remove_deepeval','remove_agentevals','change_evidence','change_usage','change_ranking','remove_manifest'])
async def test_publication_rejects_incomplete_or_altered_reevaluations(tmp_path,mutation):
    _,r,_=await fresh()
    if mutation=='remove_technical':r.evaluations=r.evaluations[1:]
    elif mutation=='change_technical':r.evaluations[0].score=.5
    elif mutation=='remove_deepeval':r.evaluations=[e for e in r.evaluations if e.evaluator_id!='relevance']
    elif mutation=='remove_agentevals':r.evaluations=[e for e in r.evaluations if e.evaluator_id!='trajectory_recovery']
    elif mutation=='change_evidence':r.responses=['Different response']
    elif mutation=='change_usage':r.model_calls+=1
    elif mutation=='change_ranking':r.input_data['retrieval_trace']={'changed':True}
    else:r.metadata.pop('reevaluation')
    with pytest.raises(ValueError):write_reports(tmp_path/'invalid',[r])
    assert not (tmp_path/'invalid').exists()


async def test_chained_reevaluation_retains_original_measurement_provenance():
    source,first,_=await fresh()
    second=await reevaluate_saved(first,'first/report.json','first-sha',registry([]))
    assert len(second.evaluations)==6+len(REEVALUATION_JUDGES)
    assert second.metadata['retained_technical_checks']==first.metadata['retained_technical_checks']
    assert second.metadata['reeval_source_run_id']==first.run_id
    assert all(v['source_run_id']==source.run_id and v['evaluated_at']==123 for v in second.metadata['retained_technical_checks'].values())


async def test_legacy_six_judge_manifest_remains_valid_without_rewriting_history():
    from aster_eval.runner.reports import LEGACY_REEVALUATION_JUDGES,validate_reevaluation
    _,saved,_=await fresh()
    saved.evaluations=[e for e in saved.evaluations if e.group=='technical' or e.evaluator_id in LEGACY_REEVALUATION_JUDGES]
    saved.metadata['reevaluation'].pop('policy_version')
    saved.metadata['reevaluation']['required_judges']=list(LEGACY_REEVALUATION_JUDGES)
    validate_reevaluation(saved)


def test_source_selection_and_missing_technical_checks_fail_before_judging(tmp_path):
    s=original();path=tmp_path/'source.json'
    path.write_text(json.dumps({'schema_version':'1.0','runs':[s.model_dump(),s.model_copy(update={'run_id':'second'}).model_dump()]}))
    with pytest.raises(ValueError):load_source(path)
    selected,digest=load_source(path,'second')
    assert selected.run_id=='second' and len(digest)==64
    s.evaluations=[]
    path.write_text(json.dumps({'schema_version':'1.0','runs':[s.model_dump()]}))
    with pytest.raises(ValueError,match='no technical checks'):load_source(path)


async def test_cli_reevaluation_never_invokes_harness_and_preserves_source(tmp_path,monkeypatch):
    from aster_eval import cli
    from aster_eval.evaluators import semantic
    source=original();source_path=tmp_path/'source.json'
    source_path.write_text(json.dumps({'schema_version':'1.0','runs':[source.model_dump()]}))
    before=source_path.read_bytes();calls=[]
    monkeypatch.setenv('ASTER_EVAL_OPENAI_API_KEY','controlled-test-only')
    monkeypatch.setattr(semantic,'openai_judge',lambda *a:object())
    monkeypatch.setattr(cli,'default_registry',lambda judge:registry(calls))
    def forbidden(*a,**kw):raise AssertionError('Harness runner must never run during reevaluation')
    monkeypatch.setattr(cli,'Runner',forbidden)
    args=SimpleNamespace(command='reevaluate',report=source_path,run_id=None,judge='controlled',keychain=False,output=tmp_path/'new')
    assert await cli.execute(args)==1
    assert source_path.read_bytes()==before and calls==list(REEVALUATION_JUDGES)
    result=json.loads((args.output/'report.json').read_text())['runs'][0]
    assert len(result['evaluations'])==6+len(REEVALUATION_JUDGES)
    assert result['metadata']['harness_replayed'] is False


@pytest.mark.parametrize('invalid',['missing_technical','missing_judge'])
async def test_invalid_direct_reevaluation_fails_before_any_judge_call(invalid):
    s=original();calls=[];r=registry(calls)
    if invalid=='missing_technical':s.evaluations=[]
    else:r.judge_model=None
    with pytest.raises(ValueError):await reevaluate_saved(s,'original/report.json','sha',r)
    assert not calls


async def test_refreshing_deepeval_prompt_capture_preserves_execution_fingerprint():
    calls=[];r=registry(calls)
    async def captured(s,record):
        record.input_data['deepeval_judges']={'relevance':{'calls':[{'prompt_chunks':['New generated prompt']}]}}
        return {'status':'PASS','score':.9,'reason':'New judgment'}
    r.entries['relevance']=Definition('relevance',captured,(),group='reference_free')
    result=await reevaluate_saved(original(),'original/report.json','sha',r)
    assert len(result.evaluations)==6+len(REEVALUATION_JUDGES) and result.input_data['deepeval_judges']['relevance']['calls']
