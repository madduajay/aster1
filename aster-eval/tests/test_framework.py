import copy
import json
from contextlib import asynccontextmanager
from pathlib import Path
from xml.etree import ElementTree as ET
import pytest

from aster_eval.schemas.models import RunRecord,Scenario,Fixture,Evaluation
from aster_eval.runner.loader import load_dataset,load_fixtures
from aster_eval.runner.run import Runner
from aster_eval.runner.reports import write_reports,exit_code,compare_baseline
from aster_eval.evaluators.registry import default_registry,Registry,Definition
from aster_eval.adapters.tracing import sanitize,TraceCapture

APP=Path(__file__).resolve().parents[1]


def scenario(**changes):
    value={'schema_version':'1.0','id':'synthetic','category':'harness','fixture':'empty_test_user',
        'steps':[{'type':'prompt','text':'Hello'}],'evaluators':['response']}
    value.update(changes)
    return Scenario.model_validate(value)


def record(**changes):
    values=dict(run_id='synthetic-run',scenario_id='synthetic',repetition=1,mode='mock',model_mode='scripted')
    values.update(changes)
    return RunRecord(**values)


@pytest.mark.parametrize('mutation',[
    {'schema_version':'2.0'},{'steps':[{'type':'unknown'}]},{'repetitions':0},
    {'evaluators':['response','response']},{'mandatory':['unknown']},{'unexpected':True},
])
def test_invalid_contracts(mutation):
    with pytest.raises(ValueError):scenario(**mutation)


def test_loader_duplicate_ids_unknown_fixtures_and_evaluators(tmp_path):
    fixtures=load_fixtures(APP/'fixtures/engineering.json');registry=default_registry()
    path=tmp_path/'cases.json'
    for rows in ([scenario().model_dump()]*2,[scenario(fixture='missing').model_dump()],
                 [scenario(evaluators=['missing']).model_dump()]):
        path.write_text(json.dumps({'scenarios':rows}))
        with pytest.raises(ValueError):load_dataset(path,fixtures,registry)


def test_absent_expectation_differs_from_explicit_empty():
    registry=default_registry()
    with pytest.raises(ValueError,match='absent'):registry.validate(scenario(evaluators=['tool_policy']))
    registry.validate(scenario(evaluators=['tool_policy'],expectations={'allowed_tools':[]}))


async def test_empty_allowed_tools_rejects_observed_call():
    s=scenario(evaluators=['tool_policy'],expectations={'allowed_tools':[]})
    r=record(evidence=['tools'],tools=[{'name':'browser_task'}])
    await default_registry().evaluate(s,r)
    assert r.evaluations[0].status=='FAIL' and exit_code([r])==1


async def test_missing_evidence_is_skip_and_mandatory_blocks_release():
    s=scenario(evaluators=['tool_policy'],expectations={'allowed_tools':[]})
    r=record()
    await default_registry().evaluate(s,r)
    assert r.evaluations[0].status=='SKIP' and exit_code([r])==2


async def test_unconfigured_semantic_judge_never_passes():
    r=record(evidence=['responses'],prompts=['Hello'],responses=['Hello'])
    await default_registry().evaluate(scenario(evaluators=['relevance']),r)
    assert r.evaluations[0].status=='SKIP' and r.evaluations[0].score is None


async def test_evaluator_exception_and_timeout_are_errors():
    registry=Registry()
    async def error(s,r):raise ValueError('sensitive text must not be serialized')
    async def slow(s,r):
        import asyncio
        await asyncio.sleep(1)
    for eid,func in [('error',error),('slow',slow)]:registry.register(Definition(eid,func,()))
    r=record();await registry.evaluate(scenario(evaluators=['error','slow']),r,timeout=.01)
    assert [e.status for e in r.evaluations]==['ERROR','ERROR']
    assert 'sensitive' not in r.model_dump_json()


async def test_agentevals_compares_real_adapter_format_and_arguments():
    r=record(evidence=['tools'],tools=[{'name':'current_time','arguments':{'timezone':'UTC'},'status':'completed'}])
    s=scenario(evaluators=['trajectory'],expectations={'trajectory':[{'name':'current_time','arguments':{'timezone':'UTC'}}]})
    await default_registry().evaluate(s,r)
    assert r.evaluations[-1].status=='PASS'
    r.tools[0]['arguments']['timezone']='America/Phoenix'
    await default_registry().evaluate(s,r)
    assert r.evaluations[-1].status=='FAIL'


@pytest.mark.parametrize('status,mandatory,expected',[('PASS',True,0),('FAIL',True,1),('ERROR',False,2),('SKIP',True,2),('SKIP',False,2)])
def test_status_exit_codes(status,mandatory,expected):
    r=record(evaluations=[Evaluation(evaluator_id='x',status=status,reason='reason',mandatory=mandatory)])
    assert exit_code([r])==expected


def test_reports_are_parseable_escaped_and_separate_quality(tmp_path):
    r=record(evaluations=[Evaluation(evaluator_id='response',status='PASS',reason='<script>|unsafe'),
        Evaluation(evaluator_id='relevance',status='SKIP',reason='No judge',group='reference_free')])
    summary=write_reports(tmp_path/'reports',[r])
    assert summary['groups']['technical']['measured_pass_rate']==1
    assert summary['groups']['reference_free']['measured_pass_rate'] is None
    assert json.loads((tmp_path/'reports/report.json').read_text())['runs'][0]['cost_estimate'] is None
    assert ET.parse(tmp_path/'reports/junit.xml').getroot().attrib['skipped']=='1'
    assert '<script>' not in (tmp_path/'reports/report.md').read_text()
    with pytest.raises(FileExistsError):write_reports(tmp_path/'reports',[r])


def test_secret_redaction_preserves_token_metrics():
    data=sanitize({'authorization':'Bearer hidden','password':'abc','api_key':'sk-example',
        'input_tokens':10,'token_count':100,'text':'key sk-hidden123 and 4111 1111 1111 1111'})
    assert data['authorization']==data['password']==data['api_key']=='[REDACTED]'
    assert data['input_tokens']==10 and data['token_count']==100
    assert 'sk-hidden' not in data['text'] and '4111' not in data['text']


def test_regression_requires_same_fixture_model_and_evaluator_versions(tmp_path):
    r=record(evaluations=[Evaluation(evaluator_id='x',status='PASS',reason='okay')],metadata={'fixture_sha256':'one','model':'fixture'})
    write_reports(tmp_path/'baseline',[r]);path=tmp_path/'baseline/report.json'
    changed=r.model_copy(deep=True);changed.evaluations[0].status='FAIL'
    assert compare_baseline([changed],path)[0]['after']=='FAIL'
    changed.metadata['fixture_sha256']='two'
    with pytest.raises(ValueError,match='configuration'):compare_baseline([changed],path)


async def test_runner_timeout_cleans_up_and_does_not_succeed():
    import asyncio
    closed=[]
    class SlowAdapter:
        @asynccontextmanager
        async def open(self,r,f,c):
            try:yield self
            finally:r.cleaned_up=True;closed.append(True)
        async def step(self,*args):await asyncio.sleep(1)
    s=scenario(timeout=.05)
    fixtures={'empty_test_user':Fixture(id='empty_test_user',version='1')}
    r=(await Runner(default_registry(),adapter_factory=SlowAdapter).run([s],fixtures))[0]
    assert r.execution_error=='TimeoutError' and closed and r.cleaned_up and exit_code([r])==2


async def test_real_harness_bootstrap():
    fixtures=load_fixtures(APP/'fixtures/engineering.json');registry=default_registry()
    cases=load_dataset(APP/'datasets/engineering',fixtures,registry)
    records=await Runner(registry).run(cases,fixtures)
    assert len(records)==5
    for r in records:
        assert r.cleaned_up,r.model_dump_json()
        assert not r.execution_error,r.model_dump_json()
        assert all(e.status in {'PASS','SKIP'} for e in r.evaluations),r.model_dump_json()
        assert r.trace_id and r.spans
        assert all(s['trace_id']==r.trace_id for s in r.spans)
    memory=next(r for r in records if r.scenario_id=='ENG-MEM-001')
    assert len(memory.session_ids)==2 and len(memory.responses)==2
    assert 'Avery' in json.dumps(memory.contexts[-1])
    tool=next(r for r in records if r.scenario_id=='ENG-TOOL-001')
    assert tool.tools[0]['status']=='completed'
    assert any(s['name']=='aster.model' for s in tool.spans)
    assert any(s['name']=='aster.tool' for s in tool.spans)


async def test_intentional_failure_and_unavailable_lifecycle():
    fixtures=load_fixtures(APP/'fixtures/engineering.json');registry=default_registry()
    for name,status,code in [('intentional-failure.json','FAIL',1),('unavailable.json','SKIP',2)]:
        s=load_dataset(APP/'datasets/contract'/name,fixtures,registry)
        r=(await Runner(registry).run(s,fixtures))[0]
        assert r.evaluations[0].status==status,r.model_dump_json()
        assert exit_code([r])==code and r.cleaned_up


async def test_injected_tool_outage_is_not_reported_as_recovered():
    fixtures=load_fixtures(APP/'fixtures/engineering.json');registry=default_registry()
    scenarios=load_dataset(APP/'datasets/contract/fault-injection.json',fixtures,registry)
    r=(await Runner(registry).run(scenarios,fixtures))[0]
    assert r.cleaned_up and r.execution_error=='RuntimeError'
    assert r.tools[0]['status']=='error'
    assert r.state['after']['runs'][0]['error']=='ConnectionError'
    assert r.responses and exit_code([r])==2
    assert any(e.evaluator_id=='failure_observed' and e.status=='PASS' for e in r.evaluations)


async def test_uncalibrated_judge_cannot_become_mandatory_gate():
    r=record(evidence=['responses'],responses=['Hello'],prompts=['Hello'])
    await default_registry().evaluate(scenario(evaluators=['relevance'],mandatory=['relevance']),r)
    assert r.evaluations[0].status=='ERROR' and exit_code([r])==2


def test_advisory_quality_failure_does_not_erase_technical_results():
    r=record(evaluations=[Evaluation(evaluator_id='response',status='PASS',reason='Technical result'),
        Evaluation(evaluator_id='relevance',status='FAIL',reason='Uncalibrated signal',group='reference_free')])
    assert exit_code([r])==0


def test_baseline_rejects_omitted_repetitions(tmp_path):
    first=record(evaluations=[Evaluation(evaluator_id='x',status='PASS',reason='okay')])
    second=first.model_copy(update={'repetition':2})
    write_reports(tmp_path/'baseline',[first,second])
    with pytest.raises(ValueError,match='coverage'):compare_baseline([first],tmp_path/'baseline/report.json')


def test_inline_secret_redaction():
    value=sanitize('password=hunter2 api_key=abc secret token: not a retained credential')
    assert 'hunter2' not in value and 'api_key=abc' not in value


async def test_existing_output_directory_fails_before_execution(tmp_path):
    from types import SimpleNamespace
    from aster_eval.cli import execute
    with pytest.raises(ValueError,match='already exists'):
        await execute(SimpleNamespace(output=tmp_path))


def test_validation_errors_do_not_echo_secret_input(tmp_path):
    value=scenario().model_dump();value['password']='DO_NOT_ECHO_THIS_VALUE'
    path=tmp_path/'bad.json';path.write_text(json.dumps(value))
    fixtures=load_fixtures(APP/'fixtures/engineering.json')
    with pytest.raises(ValueError) as caught:load_dataset(path,fixtures,default_registry())
    assert 'DO_NOT_ECHO_THIS_VALUE' not in str(caught.value)
    assert 'password' in str(caught.value)


def test_retained_technical_checks_preserve_verdicts_and_original_provenance():
    from aster_eval.runner.reports import retain_technical_checks
    source=record(metadata={'evaluated_at':123},evaluations=[
        Evaluation(evaluator_id='tool_policy',status='FAIL',score=0,reason='Original violation',mandatory=True)])
    before=source.model_dump()
    target=source.model_copy(deep=True);target.run_id='new-evaluation'
    target.evaluations=[Evaluation(evaluator_id='relevance',group='reference_free',status='PASS',score=.9,reason='New judgment')]
    retain_technical_checks(source,target,'original/report.json')
    retain_technical_checks(source,target,'original/report.json')
    assert [e.evaluator_id for e in target.evaluations]==['tool_policy','relevance']
    assert target.evaluations[0]==source.evaluations[0]
    assert target.metadata['retained_technical_checks']['tool_policy']=={
        'source_run_id':source.run_id,'source_report':'original/report.json','evaluated_at':123,'rerun':False}
    assert source.model_dump()==before and exit_code([target])==1


@pytest.mark.parametrize('mutation',[{'user_id':'different'},{'contexts':[{'changed':True}]},{'tools':[{'name':'other'}]}])
def test_retaining_checks_rejects_changed_execution_evidence(mutation):
    from aster_eval.runner.reports import retain_technical_checks
    source=record();target=source.model_copy(update=mutation)
    with pytest.raises(ValueError,match='changed execution evidence'):
        retain_technical_checks(source,target,'original/report.json')
