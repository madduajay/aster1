"""Real DeepEval API, synthetic judge responses: wiring tests, not judge calibration."""
import pytest
from deepeval.models import DeepEvalBaseLLM
from aster_eval.evaluators.registry import default_registry
from aster_eval.schemas.models import Scenario,RunRecord

class ContractJudge(DeepEvalBaseLLM):
    def __init__(self,score=10):self.value=score;self.calls=[];self.prompts=[];super().__init__()
    def load_model(self):return None
    def get_model_name(self):return 'synthetic-contract-judge-not-calibration'
    def generate(self,prompt,schema=None):
        self.calls.append(schema.__name__)
        self.prompts.append(prompt)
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


async def test_captures_actual_generated_step_and_scoring_prompts_and_schemas():
    s,r=data();judge=ContractJudge()
    await default_registry(judge).evaluate(s,r)
    capture=r.input_data['deepeval_judges']['relevance']
    assert capture['status']=='completed'
    assert [c['stage'] for c in capture['calls']]==['evaluation_steps','scoring']
    assert [''.join(c['prompt_chunks']) for c in capture['calls']]==judge.prompts
    assert capture['calls'][0]['response_schema']['properties']['steps']
    assert capture['calls'][1]['response_schema']['properties']['score']
    assert capture['evaluation_steps']==['Check whether the answer directly addresses the request.']
    assert 'Hello' in judge.prompts[-1]


async def test_full_long_generated_prompt_survives_report_redaction_and_serialization():
    import json
    from aster_eval.adapters.tracing import sanitize
    s,r=data();s.expectations.rubric='Additional rubric '+('R'*3900)
    class LongSteps(ContractJudge):
        def generate(self,prompt,schema=None):
            result=super().generate(prompt,schema)
            if 'steps' in schema.model_fields:result.steps=['S'*5000]
            return result
    r.prompts=['P'*7900];r.responses=['A'*9900];judge=LongSteps()
    await default_registry(judge).evaluate(s,r)
    assert r.evaluations[0].status=='PASS'
    capture=r.input_data['deepeval_judges']['relevance']
    assert len(judge.prompts[-1])>20000
    saved=json.loads(json.dumps(sanitize(r.model_dump())))
    assert saved['input_data']['deepeval_judges']['relevance']==capture
    assert ''.join(capture['calls'][-1]['prompt_chunks'])==judge.prompts[-1]


async def test_specialist_structured_output_uses_its_explicit_intact_bound():
    s,r=data();r.metadata['subagent_call_id']='captured-call'
    r.responses=['A'*12305];judge=ContractJudge()
    await default_registry(judge).evaluate(s,r)
    capture=r.input_data['deepeval_judges']['relevance']
    assert capture['actual_output_limit']==20000
    assert capture['inputs']['actual_output']==r.responses[0]


async def test_specialist_judges_keep_domain_scope_separate_from_legacy_parent_prompt():
    from aster_eval.evaluators.task_input import task_input,specialist_scope
    s,r=data();s.evaluators=['relevance','context_relevance']
    r.metadata.update(subagent_call_id='call-1',agent_role='travel')
    r.prompts=['Find a hotel and dining nearby']
    r.contexts=[{'task_context':{'specialist_assignment':{}},'shared_memory':{'profile':'Prefers quiet hotels.'}}]
    r.evidence.append('contexts');judge=ContractJudge()
    await default_registry(judge).evaluate(s,r)
    assert 'specialist_evaluation_scope' in task_input(r)
    for eid in s.evaluators:
        capture=r.input_data['deepeval_judges'][eid]
        assert 'Do not deduct points for not performing another domain' in capture['criteria']
    r.metadata={}
    assert specialist_scope(r)==''


async def test_prompt_capture_redacts_secrets_without_cutting_at_chunk_boundary():
    from aster_eval.evaluators.deepeval_capture import capturing_judge
    from deepeval.metrics.g_eval.schema import Steps
    judge=ContractJudge();capture={'calls':[]}
    await capturing_judge(judge,capture).a_generate('x'*15990+' password=secret_value_crossing_boundary',schema=Steps)
    captured=''.join(capture['calls'][0]['prompt_chunks'])
    assert captured==judge.prompts[0]
    assert 'secret_value_crossing_boundary' not in captured
    assert '[REDACTED]' in captured


async def test_context_inputs_are_redacted_before_serializing_into_generated_prompts():
    s,r=data();s.evaluators=['context_relevance'];r.evidence.append('contexts')
    r.contexts=[{'shared_memory':{'password':'private-context-secret','notes':[]}}]
    judge=ContractJudge();await default_registry(judge).evaluate(s,r)
    capture=r.input_data['deepeval_judges']['context_relevance']
    assert 'private-context-secret' not in str(capture) and 'private-context-secret' not in str(judge.prompts)


async def test_partial_prompt_capture_survives_provider_failure_and_timeout():
    import asyncio
    class Failing(ContractJudge):
        async def a_generate(self,*a,**kw):raise RuntimeError('private provider payload')
    s,r=data();await default_registry(Failing()).evaluate(s,r)
    capture=r.input_data['deepeval_judges']['relevance']
    assert capture['status']=='error' and capture['calls'][0]['status']=='error'
    assert 'private provider payload' not in str(capture)
    class Slow(ContractJudge):
        async def a_generate(self,*a,**kw):await asyncio.sleep(1)
    s,r=data();await default_registry(Slow()).evaluate(s,r,timeout=.01)
    capture=r.input_data['deepeval_judges']['relevance']
    assert r.evaluations[0].status=='ERROR' and capture['status']=='cancelled'
    assert capture['calls'][0]['status']=='cancelled'


async def test_shared_judge_concurrent_records_keep_generated_prompts_separate():
    import asyncio
    judge=ContractJudge();s,a=data();_,b=data()
    a.prompts=['ALPHA_UNIQUE_REQUEST'];b.prompts=['BETA_UNIQUE_REQUEST']
    registry=default_registry(judge)
    await asyncio.gather(registry.evaluate(s,a),registry.evaluate(s,b))
    first=a.input_data['deepeval_judges']['relevance']['calls']
    second=b.input_data['deepeval_judges']['relevance']['calls']
    assert len(first)==len(second)==2
    assert 'ALPHA_UNIQUE_REQUEST' in ''.join(first[-1]['prompt_chunks'])
    assert 'BETA_UNIQUE_REQUEST' not in ''.join(first[-1]['prompt_chunks'])
    assert 'BETA_UNIQUE_REQUEST' in ''.join(second[-1]['prompt_chunks'])
