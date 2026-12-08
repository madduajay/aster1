import asyncio
import importlib.metadata
import os
import subprocess
import time
import uuid
from pathlib import Path
from opentelemetry import trace
from ..schemas.models import RunRecord
from ..adapters.aster import AsterAdapter,UnavailableCapability
from ..adapters.tracing import TraceCapture,sanitize
from .loader import fingerprint

ROOT=Path(__file__).resolve().parents[3]


def build_metadata():
    p=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True)
    diff=subprocess.run(['git','diff','--binary','HEAD'],cwd=ROOT,capture_output=True)
    versions={}
    for name in ('aster-eval','deepagents','langchain-core','langchain-openai','pydantic','temporalio','mcp','agentevals','openevals','deepeval','opentelemetry-sdk','pytest'):
        try:versions[name]=importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:versions[name]='unavailable'
    import hashlib
    sources=sorted([*ROOT.glob('personal_agent/**/*.py'),*ROOT.glob('availability/**/*.py'),*ROOT.glob('aster-eval/aster_eval/**/*.py')])
    source_hash=hashlib.sha256()
    for source in sources:
        source_hash.update(str(source.relative_to(ROOT)).encode());source_hash.update(source.read_bytes())
    from personal_agent import config
    runtime_config={name:getattr(config,name) for name in ('MODEL','TIMEZONE','MEMORY_LAYERED_RETRIEVAL','MEMORY_SEMANTIC_RETRIEVAL','MEMORY_EMBEDDING_MODEL','MEMORY_EMBEDDING_DIMENSIONS','MEMORY_EVIDENCE_SELECTION_ENABLED')}
    return {'runtime_config':runtime_config,'source_sha256':source_hash.hexdigest(),'commit':p.stdout.strip(),'tracked_diff_sha256':hashlib.sha256(diff.stdout).hexdigest(),'package_versions':versions}


class Runner:
    def __init__(self,registry,model_mode='scripted',key=None,model_name=None,adapter_factory=None):
        self.registry=registry;self.model_mode=model_mode;self.key=key;self.model_name=model_name
        self.adapter_factory=adapter_factory or (lambda:AsterAdapter(model_mode,key,model_name))

    async def run(self,scenarios,fixtures,repeat=None):
        records=[];build=build_metadata()
        for s in scenarios:
            self.registry.validate(s)
            fixture=fixtures[s.fixture]
            for repetition in range(1,(repeat or s.repetitions)+1):
                record=RunRecord(run_id=uuid.uuid4().hex,scenario_id=s.id,repetition=repetition,mode=s.mode,model_mode=self.model_mode)
                record.metadata.update(build,fixture_id=fixture.id,fixture_version=fixture.version,
                    fixture_sha256=fingerprint(fixture.model_dump()),scenario_sha256=fingerprint(s.model_dump()),
                    evaluator_versions={eid:self.registry.entries[eid].version for eid in s.evaluators},
                    model=self.model_name or ('fixture-script' if self.model_mode=='scripted' else 'aster-default'),
                    rubric_version='relevance-v1',judge_calibrated=False,judge_model=getattr(self.registry,'judge_model',None),product_reference_supplied=s.expectations.reference_answer is not None)
                record.input_data=sanitize({'scenario':s.model_dump(),'fixture':fixture.model_dump(),'provenance':'Captured at execution time','fixture_verified':True})
                record.metadata['created_at']=time.time()
                capture=TraceCapture(record);started=time.monotonic()
                try:
                    with capture.span('aster.eval.scenario',**{'eval.run_id':record.run_id,'eval.scenario_id':s.id,'eval.mode':s.mode}) as span:
                        record.trace_id=format(span.get_span_context().trace_id,'032x')
                        capture.root_context=trace.set_span_in_context(span)
                        async with asyncio.timeout(s.timeout):
                            async with self.adapter_factory().open(record,fixture,capture) as adapter:
                                for index,step in enumerate(s.steps):
                                    with capture.span('aster.eval.step',**{'eval.step':index,'eval.step_type':step.type}):
                                        await adapter.step(step,record,capture)
                except UnavailableCapability as exc:
                    record.execution_error='UnavailableCapability'
                    record.unavailable.append(str(exc))
                except Exception as exc:record.execution_error=type(exc).__name__
                finally:
                    record.duration_seconds=time.monotonic()-started
                    capture.close()
                await self.registry.evaluate(s,record)
                # Redact again at the serialization boundary, including errors/results.
                records.append(RunRecord.model_validate(sanitize(record.model_dump())))
        return records
