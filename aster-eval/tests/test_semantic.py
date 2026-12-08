"""Real DeepEval API, synthetic judge responses: wiring tests, not judge calibration."""
import pytest
from deepeval.models import DeepEvalBaseLLM
from aster_eval.evaluators.registry import default_registry
from aster_eval.schemas.models import Scenario,RunRecord

class ContractJudge(DeepEvalBaseLLM):
    def __init__(self,score=10):self.value=score;self.calls=[];super().__init__()
    def load_model(self):return None
    def get_model_name(self):return 'synthetic-contract-judge-not-calibration'
    def generate(self,prompt,schema=None):
        self.calls.append(schema.__name__)
        if 'steps' in schema.model_fields:return schema(steps=['Check whether the answer directly addresses the request.'])
        return schema(score=self.value,reason='Synthetic judge response for evaluator wiring only.')
    async def a_generate(self,*args,**kwargs):return self.generate(*args,**kwargs)


def data():
    s=Scenario(schema_version='1.0',id='judge-test',category='harness',fixture='empty',steps=[{'type':'prompt','text':'Hello'}],evaluators=['relevance'])
    r=RunRecord(run_id='judge-run',scenario_id=s.id,repetition=1,mode='mock',model_mode='scripted',prompts=['Hello'],responses=['Hello'],evidence=['responses'])
    return s,r

@pytest.mark.parametrize('score,status',[(10,'PASS'),(0,'FAIL')])
async def test_actual_deepeval_integration_with_explicit_contract_judge(score,status):
    judge=ContractJudge(score);s,r=data()
    await default_registry(judge).evaluate(s,r)
    assert r.evaluations[0].status==status,r.model_dump_json()
    assert r.evaluations[0].group=='reference_free'
    assert 'uncalibrated' in r.evaluations[0].reason and judge.calls


async def test_invalid_judge_result_is_error():
    class Invalid(ContractJudge):
        async def a_generate(self,*a,**kw):raise ValueError('unparseable')
    s,r=data();await default_registry(Invalid()).evaluate(s,r)
    assert r.evaluations[0].status=='ERROR'


async def test_context_relevance_uses_captured_context_with_real_deepeval_api():
    s,r=data();s.evaluators=['context_relevance']
    r.contexts=[{'shared_memory':{'profile':'','notes':[{'text':'Prefers quiet hotels.'}],'graph':[],'token_count':60}}]
    r.evidence.append('contexts')
    judge=ContractJudge()
    await default_registry(judge).evaluate(s,r)
    assert r.evaluations[0].status=='PASS' and judge.calls
