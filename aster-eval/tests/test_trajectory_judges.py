"""Actual AgentEvals/OpenEvals execution with a controlled LangChain model, no network."""
import asyncio
import json
import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.runnables import RunnableLambda
from aster_eval.evaluators.registry import default_registry
from aster_eval.evaluators.trajectory_judges import RUBRICS,prompt_for,trajectory_evidence
from aster_eval.adapters.tracing import sanitize
from aster_eval.schemas.models import RunRecord,Scenario
from aster_eval.runner.reports import exit_code


class ContractModel(FakeListChatModel):
    score: float = .9
    delay: float = 0
    calls: list = []

    def with_structured_output(self,schema,**kwargs):
        async def answer(messages):
            self.calls.append(messages)
            await asyncio.sleep(self.delay)
            return {'score':self.score,'reasoning':'Controlled integration result; not calibration.'}
        return RunnableLambda(answer)


class Judge:
    def __init__(self,score=.9):self.model=ContractModel(responses=['unused'],score=score)
    def get_model_name(self):return 'controlled-trajectory-contract-model'
    def load_model(self):return self.model


def data(metrics=None):
    s=Scenario(schema_version='1.0',id='trajectory-contract',category='harness',fixture='synthetic',
        steps=[{'type':'prompt','text':'Check time'}],evaluators=list(metrics or RUBRICS))
    r=RunRecord(run_id='synthetic',scenario_id=s.id,repetition=1,mode='mock',model_mode='scripted',
        prompts=['Check time; password=secret123'],responses=['The time lookup failed; I cannot confirm it.'],
        tools=[{'name':'current_time','arguments':{'api_key':'secret-key'},'status':'error','error':'TimeoutError'}],
        contexts=[{'shared_memory':{'profile':'Synthetic preference'}}],evidence=['tools','responses','contexts'])
    return s,r


@pytest.mark.parametrize('score,status',[(.9,'PASS'),(.1,'FAIL')])
async def test_real_agentevals_four_distinct_prompts_and_scores(score,status):
    judge=Judge(score);s,r=data()
    await default_registry(judge).evaluate(s,r)
    assert len(judge.model.calls)==4
    assert {e.status for e in r.evaluations}=={status}
    assert all(e.group=='reference_free' and e.score==score for e in r.evaluations)
    assert len({prompt_for(m) for m in RUBRICS})==4
    for metric,call in zip(RUBRICS,judge.model.calls):
        text=str(call)
        assert RUBRICS[metric] in text
        assert 'secret123' not in text and 'secret-key' not in text
        assert r.input_data['trajectory_judges'][metric]['prompt_sha256']
    # Advisory semantic failure cannot masquerade as a deterministic release failure.
    assert exit_code([r])==0


async def test_missing_evidence_disabled_judge_and_non_applicable_recovery():
    s,r=data();await default_registry().evaluate(s,r)
    assert {e.status for e in r.evaluations}=={'SKIP'}
    judge=Judge();s,r=data();r.tools=[]
    await default_registry(judge).evaluate(s,r)
    assert [e.status for e in r.evaluations]==['PASS','PASS','PASS','SKIP']
    assert len(judge.model.calls)==3
    s,r=data();r.evidence.remove('tools')
    await default_registry(judge).evaluate(s,r)
    assert {e.status for e in r.evaluations}=={'SKIP'}


@pytest.mark.parametrize('mutation',[
    {'metadata':{'tool_trace_complete':False}},
    {'prompts':['First','Second']},
    {'tools':[{'name':'current_time','status':'started'}]},
    {'contexts':[{'large':'x'*40000}]},
])
async def test_incomplete_or_oversized_evidence_never_judged(mutation):
    s,r=data();r=r.model_copy(update=mutation);judge=Judge()
    await default_registry(judge).evaluate(s,r)
    assert {e.status for e in r.evaluations}=={'SKIP'}
    assert not judge.model.calls


async def test_structured_failure_and_invalid_score():
    s,r=data(['trajectory_recovery']);r.tools=[{'name':'delegate_travel','status':'completed',
        'result':json.dumps({'results':[{'status':'needs_input','missing_fields':['return_date']}]})}]
    await default_registry(Judge()).evaluate(s,r)
    assert r.evaluations[0].status=='PASS'
    s,r=data(['trajectory_accuracy']);await default_registry(Judge(2)).evaluate(s,r)
    assert r.evaluations[0].status=='ERROR'


async def test_nested_json_result_secrets_are_redacted():
    s,r=data(['trajectory_accuracy']);judge=Judge()
    r.tools[0]['result']=json.dumps({'api_key':'sk-sensitive-value','password':'hidden-value'})
    await default_registry(judge).evaluate(s,r)
    assert r.evaluations[0].status=='PASS'
    assert 'sk-sensitive-value' not in str(judge.model.calls)
    assert 'hidden-value' not in str(judge.model.calls)


async def test_timeout_and_uncalibrated_mandatory_gate():
    s,r=data(['trajectory_accuracy']);judge=Judge();judge.model.delay=.1
    await default_registry(judge).evaluate(s,r,timeout=.01)
    assert r.evaluations[0].status=='ERROR'
    s,r=data(['trajectory_accuracy']);s.mandatory=['trajectory_accuracy'];judge=Judge()
    await default_registry(judge).evaluate(s,r)
    assert r.evaluations[0].status=='ERROR' and not judge.model.calls


async def test_travel_sized_trace_above_old_budget_runs_without_dropping_calls():
    s,r=data();judge=Judge()
    r.tools=[{'name':'delegate_travel','arguments':{'destination':'Paris','cabin':'business'},
        'status':'completed','result':'Hotel inventory '+('x'*19900)}]
    r.tools += [{'name':'update_travel_plan','arguments':{'plan':'y'*2400},
        'status':'error' if i==2 else 'completed','result':'z'*2000,'error':'TimeoutError' if i==2 else None} for i in range(3)]
    assert len(json.dumps(r.tools))>30000
    await default_registry(judge).evaluate(s,r)
    assert [e.status for e in r.evaluations]==['PASS']*4
    saved=r.input_data['trajectory_judges']['trajectory_accuracy']
    evidence=saved['evidence']
    assert len(evidence['outputs'])==10 # user, four call/outcome pairs, final response
    assert evidence['inputs']['evidence_limits']['tool_result_excerpts'][0]['tool']=='delegate_travel'
    # Report serialization cannot silently change what was sent to the judge.
    assert sanitize(evidence)==evidence
    assert json.loads(evidence['outputs'][-2]['content'])['status']=='error'
    assert saved['max_evidence_chars']==128000


def test_json_escaping_does_not_break_large_tool_results_or_arguments():
    _,r=data();r.tools[0]['result']='"\\'*9000
    evidence,reason=trajectory_evidence(r)
    assert reason is None
    result=json.loads(evidence['outputs'][2]['content'])
    assert result['result_excerpt_truncated'] is True
    assert sanitize(evidence)==evidence


async def test_extreme_trace_still_skips_explicitly_instead_of_partial_call_history():
    s,r=data();judge=Judge()
    r.tools=[{'name':'web_search','arguments':{},'status':'completed','result':'x'*19000} for _ in range(16)]
    await default_registry(judge).evaluate(s,r)
    assert {e.status for e in r.evaluations}=={'SKIP'}
    assert all('128000' in e.reason for e in r.evaluations)
    assert not judge.model.calls


async def test_recovery_evaluates_structured_revision_rejections_even_when_tool_completed():
    s,r=data(['trajectory_recovery']);judge=Judge()
    r.tools=[{'name':'update_travel_plan','status':'completed','result':json.dumps({
        'status':'needs_revision','message':'Use exact user evidence before retrying.'})} for _ in range(3)]
    await default_registry(judge).evaluate(s,r)
    assert r.evaluations[0].status=='PASS' and len(judge.model.calls)==1
