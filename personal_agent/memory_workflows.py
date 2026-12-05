"""Deterministic dreaming orchestration; model and SQLite work are Activities."""
import asyncio
from datetime import timedelta
from temporalio import workflow
from temporalio.common import RetryPolicy


@workflow.defn
class MemoryDream:
    @workflow.run
    async def run(self,request:dict)->dict:
        return await workflow.execute_activity('memory_dream',request,
            start_to_close_timeout=timedelta(minutes=6),schedule_to_close_timeout=timedelta(minutes=20),
            retry_policy=RetryPolicy(maximum_attempts=3,initial_interval=timedelta(seconds=10)))


@workflow.defn
class MemorySweep:
    @workflow.run
    async def run(self)->list:
        jobs=await workflow.execute_activity('memory_due',start_to_close_timeout=timedelta(seconds=30),
            retry_policy=RetryPolicy(maximum_attempts=3))
        results=[]
        # Bound background model concurrency and SQLite writers.
        for offset in range(0,len(jobs),2):
            results.extend(await asyncio.gather(*(workflow.execute_child_workflow(MemoryDream.run,job,
                id='aster-dream-'+job['job_id']) for job in jobs[offset:offset+2]),return_exceptions=True))
        return [r if isinstance(r,dict) else {'status':'failed'} for r in results]
