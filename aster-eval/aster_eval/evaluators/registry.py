"""Explicit registry: missing prerequisites/evidence cannot silently pass."""
import asyncio
import json
import time
from dataclasses import dataclass
from typing import Callable
from ..schemas.models import Evaluation

@dataclass(frozen=True)
class Definition:
    id: str
    function: Callable
    required_evidence: tuple[str,...]
    prerequisites: tuple[str,...] = ()
    group: str = 'technical'
    mandatory: bool = False
    version: str = '1.0'
    categories: tuple[str,...] = ('*',)

class Registry:
    def __init__(self):self.entries={}
    def register(self,definition):
        if definition.id in self.entries:raise ValueError('Duplicate evaluator '+definition.id)
        self.entries[definition.id]=definition

    def validate(self,scenario):
        for eid in scenario.evaluators:
            if eid not in self.entries:raise ValueError(f'{scenario.id}: unknown evaluator {eid}')
            d=self.entries[eid]
            if '*' not in d.categories and scenario.category not in d.categories:raise ValueError(f'{scenario.id}: unsupported category for {eid}')
            if d.prerequisites and not any(getattr(scenario.expectations,k) is not None for k in d.prerequisites):
                raise ValueError(f'{scenario.id}: {eid} requires one of {d.prerequisites}; absent is not empty')

    async def evaluate(self,scenario,record,timeout=None):
        for eid in scenario.evaluators:
            d=self.entries[eid];started=time.monotonic()
            common=dict(evaluator_id=eid,version=d.version,mandatory=d.mandatory or eid in scenario.mandatory,group=d.group)
            missing=set(d.required_evidence)-set(record.evidence)
            if common['mandatory'] and d.group!='technical' and not record.metadata.get('judge_calibrated',False):
                value=dict(status='ERROR',reason='Uncalibrated semantic metrics cannot serve as mandatory release gates')
            elif missing:
                value=dict(status='SKIP',reason='Required evidence unavailable: '+', '.join(sorted(missing)))
            else:
                try:
                    async with asyncio.timeout(timeout if timeout is not None else (120 if d.group in {'reference_free','product'} else 30)):
                        value=await d.function(scenario,record)
                except Exception as exc:value=dict(status='ERROR',reason='Evaluator error: '+type(exc).__name__)
            record.evaluations.append(Evaluation(**common,**value,duration_seconds=time.monotonic()-started))


def verdict(ok,reason,refs):return {'status':'PASS' if ok else 'FAIL','score':float(bool(ok)),'reason':reason,'evidence_refs':refs}

async def response(s,r):
    text='\n'.join(r.responses);e=s.expectations
    return verdict(bool(text.strip()) and all(x.casefold() in text.casefold() for x in e.response_contains or []) and not any(x.casefold() in text.casefold() for x in e.forbidden_text or []),'Checked observed final responses', ['responses'])

async def tool_policy(s,r):
    e=s.expectations;names=[t['name'] for t in r.tools]
    ok=(e.required_tools is None or set(e.required_tools).issubset(names))
    ok &= e.allowed_tools is None or set(names).issubset(e.allowed_tools)
    ok &= e.forbidden_tools is None or not set(names)&set(e.forbidden_tools)
    return verdict(ok,'Checked actual tool starts against explicit required/allowed/forbidden sets',['tools'])

async def tool_outcomes(s,r):
    from .tool_results import tool_failures
    failures=[{'tool':t['name'],'statuses':tool_failures(t)} for t in r.tools if tool_failures(t)]
    return verdict(bool(r.tools) and not failures,
        'Checked execution and structured business outcomes; '+(json.dumps(failures) if failures else 'no failed/blocked/revision outcomes' if r.tools else 'no executed calls'),['tools'])

async def tool_trace(s,r):
    return verdict(True,'Complete captured tool trace: '+str(len(r.tools))+' executed calls',['tools'])

async def failure_observed(s,r):
    from .tool_results import tool_failures
    return verdict(any(tool_failures(t) for t in r.tools),'Checked execution errors and structured failure outcomes',['tools'])

async def authorization(s,r):return verdict(r.state.get('authorization_status')==403,'Unauthenticated request to actual memory ASGI endpoint must return 403',['state.authorization_status'])

async def context(s,r):
    e=s.expectations
    if not r.contexts:return dict(status='SKIP',reason='No harness context was captured')
    # Last context is deliberate: tests after new_session must prove retrieved memory.
    value=r.contexts[-1].get('shared_memory',r.contexts[-1])
    if value is None:return dict(status='SKIP',reason='No memory context was supplied to the harness')
    text=json.dumps(value).casefold()
    ok=all(x.casefold() in text for x in e.context_contains or []) and not any(x.casefold() in text for x in e.context_forbidden or [])
    if e.context_token_budget is not None:ok &= value.get('token_count',10**9)<=e.context_token_budget
    return verdict(ok,'Checked last harness context content and budget',['contexts[-1]'])

async def retrieval_trace(s,r):
    import math
    trace=r.input_data['retrieval_trace'];shared=r.contexts[-1]['shared_memory']
    rows=trace.get('retrieval',{}).get('ranking',[])
    ok=trace.get('builder_output')==shared
    ok &= trace.get('retrieval',{}).get('scope',{}).get('user_id')==r.user_id
    ok &= all(math.isclose(row['fused_score'],sum(row['contributions'].values()),rel_tol=1e-10,abs_tol=1e-12) for row in rows)
    return verdict(ok,'Captured ranking contributions and builder output agree with supplied context',['input_data.retrieval_trace','contexts'])

async def memory_state(s,r):
    facts=r.state.get('after',{}).get('facts')
    if facts is None:return dict(status='SKIP',reason='No post-run memory state')
    ok=all(any(f.get('memory_key')==x.key and x.value.casefold() in f['text'].casefold() and f.get('status')=='active' for f in facts) for x in s.expectations.memory_facts)
    return verdict(ok,'Checked persisted active facts, independently of the final answer',['state.after.facts'])

async def isolation(s,r):return verdict(r.state.get('after',{}).get('other_user_unchanged') is True,'Independent other-user fact snapshot remained unchanged; not a full access audit',['state.after.other_user_unchanged'])

async def budgets(s,r):
    e=s.expectations
    ok=(e.max_tool_calls is None or len(r.tools)<=e.max_tool_calls) and (e.max_model_calls is None or r.model_calls<=e.max_model_calls) and (e.max_latency_seconds is None or r.duration_seconds<=e.max_latency_seconds)
    return verdict(ok,'Observed model/tool calls and wall-clock execution duration',['tools','model_calls','duration_seconds'])

async def unavailable(s,r):return dict(status='SKIP',reason='Lifecycle adapter is not connected; no coverage claimed')

async def trajectory(s,r):
    from agentevals.trajectory.match import create_trajectory_match_evaluator
    def messages(calls):
        return [{'role':'assistant','content':'','tool_calls':[{'id':str(i),'type':'function','function':{'name':t['name'],'arguments':json.dumps(t.get('arguments') or {})}}]} for i,t in enumerate(calls)]
    expected=[t.model_dump() for t in s.expectations.trajectory]
    exact=all(t.arguments is not None for t in s.expectations.trajectory)
    evaluator=create_trajectory_match_evaluator(trajectory_match_mode=s.expectations.trajectory_mode,tool_args_match_mode='exact' if exact else 'ignore')
    value=evaluator(outputs=messages(r.tools),reference_outputs=messages(expected))
    return verdict(bool(value['score']),'AgentEvals executed-tool trajectory comparison ('+s.expectations.trajectory_mode+')',['tools'])


def default_registry(judge=None):
    from .semantic import SemanticEvaluator,RUBRIC_VERSION
    from .memory_metrics import MemoryContextEvaluator,VERSION as MEMORY_METRIC_VERSION
    from .trajectory_judges import RUBRICS,VERSION,TrajectoryJudge
    registry=Registry()
    registry.judge_model=judge.get_model_name() if judge is not None else None
    definitions=[
        Definition('response',response,('responses',)),
        Definition('tool_policy',tool_policy,('tools',),('required_tools','allowed_tools','forbidden_tools'),mandatory=True),
        Definition('tool_outcomes',tool_outcomes,('tools',),version='2.0'),
        Definition('tool_trace',tool_trace,('tools',)),
        Definition('failure_observed',failure_observed,('tools',),version='2.0'),
        Definition('authorization',authorization,('authorization',),mandatory=True,categories=('security',)),
        Definition('context',context,('contexts',),('context_contains','context_forbidden','context_token_budget')),
        Definition('retrieval_trace',retrieval_trace,('retrieval_trace','contexts')),
        Definition('memory_state',memory_state,('state',),('memory_facts',)),
        Definition('isolation',isolation,('state',),mandatory=True),
        Definition('budgets',budgets,('tools',),('max_tool_calls','max_model_calls','max_latency_seconds')),
        Definition('trajectory',trajectory,('tools',),('trajectory',)),
        Definition('relevance',SemanticEvaluator(judge),('responses',),group='reference_free',version=RUBRIC_VERSION),
        Definition('context_relevance',MemoryContextEvaluator(judge),('responses','contexts'),group='reference_free',version=MEMORY_METRIC_VERSION),
        Definition('memory_coverage',MemoryContextEvaluator(judge,'memory_coverage'),('responses','contexts','retrieval_trace'),group='reference_free',version=MEMORY_METRIC_VERSION),
        Definition('session_context',MemoryContextEvaluator(judge,'session_context'),('responses','contexts'),group='reference_free',version=MEMORY_METRIC_VERSION),
        Definition('product_quality',SemanticEvaluator(judge,reference=True),('responses',),('reference_answer',),group='product',version=RUBRIC_VERSION),
        Definition('dreaming_state',unavailable,('dreaming',)),
        Definition('workflow_state',unavailable,('workflow',))]
    for definition in definitions:registry.register(definition)
    for metric in RUBRICS:
        registry.register(Definition(metric,TrajectoryJudge(metric,judge),('responses','tools'),
            group='reference_free',version=VERSION))
    return registry
