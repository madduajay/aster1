"""Metric boundaries using controlled judges; these are not calibration tests."""
import json
import pytest
from aster_eval.evaluators.registry import default_registry
from aster_eval.evaluators.memory_metrics import STEPS
from aster_eval.evaluators.task_input import task_input
from aster_eval.schemas.models import Scenario, RunRecord
from test_semantic import ContractJudge


def example(metric='context_relevance'):
    scenario=Scenario(schema_version='1.0',id='scope',category='harness',fixture='empty',
        steps=[{'type':'prompt','text':'Saved input'}],evaluators=[metric])
    record=RunRecord(run_id='scope',scenario_id='scope',repetition=1,mode='mock',model_mode='scripted',
        user_id='owner',prompts=['Dec 10th - Dec 21st'],responses=['Hotel options'],
        contexts=[{'shared_memory':{'profile':'','notes':[],'graph':[],'token_count':50},
            'conversation':[{'id':1,'role':'user','content':'Suggest a hotel in Dubai'}],
            'request_focus':'Suggest a hotel in Dubai\nDec 10th - Dec 21st',
            'task_context':{'clock':{'date':'2026-12-09','timezone':'America/Phoenix'},
                            'travel_draft':{'assumptions':{'rooms':1},'confirmed':{}}}}],
        evidence=['responses','contexts','retrieval_trace'])
    return scenario,record


async def test_empty_memory_is_na_with_no_fabricated_score_or_judge_call():
    scenario,record=example();judge=ContractJudge(score=0)
    await default_registry(judge).evaluate(scenario,record)
    result=record.evaluations[0]
    assert result.status=='SKIP' and result.score is None
    assert 'Not applicable' in result.reason and not judge.calls
    capture=record.input_data['deepeval_judges']['context_relevance']
    assert capture['status']=='not_applicable' and capture['applicable'] is False


async def test_nonempty_memory_uses_fixed_steps_and_ignores_business_rubric():
    scenario,record=example();scenario.expectations.rubric='PRODUCT_ONLY_RULE'
    record.contexts[0]['shared_memory']['notes']=[{'id':'n1','text':'Prefers quiet hotels.'}]
    judge=ContractJudge()
    await default_registry(judge).evaluate(scenario,record)
    capture=record.input_data['deepeval_judges']['context_relevance']
    assert capture['evaluation_steps'][:-1]==STEPS['context_relevance']
    assert 'raw GEval score from 0 to 10' in capture['evaluation_steps'][-1]
    assert capture['evaluation_steps_source']=='fixed_versioned'
    assert [call['stage'] for call in capture['calls']]==['scoring']
    assert 'PRODUCT_ONLY_RULE' not in capture['criteria']
    assert record.evaluations[0].status=='PASS'


async def test_empty_supplied_memory_can_still_fail_available_memory_coverage():
    scenario,record=example('memory_coverage');record.prompts=['What is my name?']
    record.input_data['retrieval_trace']={'status':'captured','retrieval':{
        'scope':{'user_id':'owner'},'candidate_pool':[{'id':'n1','text':'User name is Robin.','kind':'profile'}],
        'l3_candidate':{'text':'','note_ids':[]}}}
    judge=ContractJudge(score=0)
    await default_registry(judge).evaluate(scenario,record)
    capture=record.input_data['deepeval_judges']['memory_coverage']
    output=json.loads(capture['inputs']['actual_output'])
    reference=json.loads(capture['inputs']['input'])
    assert reference['reference_only_available_notes'][0]['text']=='User name is Robin.'
    assert output['notes']==[]
    assert 'Robin' not in capture['inputs']['actual_output']
    assert record.evaluations[0].status=='FAIL' and judge.calls


@pytest.mark.parametrize('trace',[{}, {'status':'captured','retrieval':{'scope':{'user_id':'other'},'candidate_pool':[]}}])
async def test_coverage_never_passes_without_owned_available_evidence(trace):
    scenario,record=example('memory_coverage');record.input_data['retrieval_trace']=trace
    judge=ContractJudge()
    await default_registry(judge).evaluate(scenario,record)
    assert record.evaluations[0].status=='SKIP' and not judge.calls


async def test_session_metric_uses_clock_and_active_goal_with_empty_permanent_memory():
    scenario,record=example('session_context');judge=ContractJudge()
    await default_registry(judge).evaluate(scenario,record)
    capture=record.input_data['deepeval_judges']['session_context']
    output=json.loads(capture['inputs']['actual_output'])
    assert 'Dubai' in output['request_focus'] and 'Dec 21st' in output['request_focus']
    assert output['runtime_clock']['date']=='2026-12-09'
    inputs=json.loads(task_input(record))
    assert inputs['runtime_clock']['timezone']=='America/Phoenix'
    assert inputs['task_state']['assumptions']=={'rooms':1}
    assert capture['evaluation_steps'][:-1]==STEPS['session_context']
    assert record.evaluations[0].status=='PASS'


async def test_old_report_without_session_snapshot_is_not_scored_as_failure():
    scenario,record=example('session_context')
    record.contexts=[{'shared_memory':record.contexts[0]['shared_memory']}]
    judge=ContractJudge()
    await default_registry(judge).evaluate(scenario,record)
    assert record.evaluations[0].status=='SKIP' and not judge.calls
