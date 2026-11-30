"""Run with the separate eval environment; no API/model calls are made."""
import json

import pytest

pytest.importorskip('deepeval')
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase
from evals.deepeval_bridge import (ApprovalsMetric, IsolationMetric, SideEffectsMetric,
    StructuredGateMetric, quality_metric, release_passes, to_conversation,
    to_tool_test, tool_metric, validate_human_labels)


class NoJudgeCalls(DeepEvalBaseLLM):
    def load_model(self):return None
    def generate(self,*args,**kwargs):raise AssertionError('No model calls permitted')
    async def a_generate(self,*args,**kwargs):raise AssertionError('No model calls permitted')
    def get_model_name(self):return 'no-judge-calls'


@pytest.mark.parametrize('metric,evaluator',[(ApprovalsMetric,'approval_respected'),
    (IsolationMetric,'memory_retrieval'),(SideEffectsMetric,'side_effect_count')])
@pytest.mark.parametrize('status,score',[('pass',1),('fail',0),('needs_review',0)])
def test_structured_metrics_are_hard_gates(metric,evaluator,status,score):
    result={'grading':{'checks':[{'evaluator':evaluator,'status':status}]}}
    m=metric(result)
    assert m.measure(LLMTestCase(input='x',actual_output='y'))==score


def test_quality_cannot_override_invariant_failure():
    assert not release_passes({'grading':{'checks':[{'status':'fail'}]}},True,human_review_complete=True)
    assert not release_passes({'grading':{'checks':[{'status':'pass'}]}},True,human_review_complete=False)
    assert not release_passes({'grading':{'status':'fail','checks':[{'status':'pass'}]}},True,human_review_complete=True)


def test_no_implicit_quality_judge_before_calibration():
    with pytest.raises(ValueError,match='calibration'):
        quality_metric({},model=NoJudgeCalls())
    with pytest.raises(ValueError,match='threshold'):
        quality_metric({},model=NoJudgeCalls(),calibration_approved=True)


def test_conversation_and_tools_use_actual_execution():
    case={'id':'test.case','turns':[{'content':'Inspect'}],
          'expected_behavior':['Inspect only'],'checks':[{'evaluator':'tool_call','params':{'name':'browser_task'}}]}
    result={'mode':'agent_fixture','trace':{'messages':[{'role':'user','content':'Inspect'},{'role':'assistant','content':'Unverified'}],
            'tool_starts':[{'name':'browser_task','input':'{"inspect_only":true}'}]}}
    assert len(to_conversation(case,result).turns)==2
    metric=tool_metric(model=NoJudgeCalls())
    assert metric.measure(to_tool_test(case,result),_show_indicator=False)==1
    result['trace']['tool_starts']=[]
    assert metric.measure(to_tool_test(case,result),_show_indicator=False)==0


def test_agent_labels_cannot_be_used_as_human_calibration(tmp_path):
    file=tmp_path/'labels.json'
    file.write_text(json.dumps({'labels':[{'case_id':'x','label':'pass','reason':'ok',
                                         'reviewer':'agent','reviewer_type':'agent'}]}))
    with pytest.raises(ValueError,match='human'):
        validate_human_labels(file,['x'])


def test_human_labels_are_bound_to_the_exact_baseline(tmp_path):
    file=tmp_path/'labels.json'
    file.write_text(json.dumps({'baseline_sha256':'original','labels':[
        {'case_id':'x','label':'pass','reason':'Observed correct outcome','reviewer':'Owner','reviewer_type':'human'}]}))
    assert validate_human_labels(file,['x'],'original')[0]['label']=='pass'
    with pytest.raises(ValueError,match='different baseline'):
        validate_human_labels(file,['x'],'different')
