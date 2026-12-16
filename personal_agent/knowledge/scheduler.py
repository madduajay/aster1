"""Local dreaming driver; the same job entrypoint is used by GKE DAG tasks.

Temporal remains available for main-agent/subagent work, not learning cadence.
"""
import asyncio
import logging


async def execute(kernel,request):
    from ..memory_temporal import MemoryTemporal
    from types import SimpleNamespace
    # Reuse the existing bounded, idempotent activity implementation without
    # connecting to Temporal or creating workflows/schedules.
    return await MemoryTemporal(SimpleNamespace(layered_memory=kernel)).dream(request)


class LearningScheduler:
    def __init__(self,kernel):
        self.kernel=kernel;self.task=None;self.running=False;self.work={};self.slots=asyncio.Semaphore(4)
        self.kernel.learning_scheduler=self

    async def run_job(self,job):
        async with self.slots:return await execute(self.kernel,job)

    def submit(self,job):
        user=job['user_id']
        if user in self.work:return {'status':'already_scheduled','job_id':job['job_id']}
        task=asyncio.create_task(self.run_job(job),name='learn-'+user)
        self.work[user]=task
        def done(completed):
            self.work.pop(user,None)
            if not completed.cancelled() and completed.exception():
                state=self.kernel.db.one('SELECT error FROM memory_dream_runs WHERE id=?',(job['job_id'],))
                logging.getLogger(__name__).warning('Learning job deferred stage=%s job=%s code=%s',
                    job['stage'],job['job_id'],state['error'] if state and state['error'] else type(completed.exception()).__name__)
        task.add_done_callback(done)
        return {'status':'accepted','job_id':job['job_id']}

    async def start(self):
        self.running=True;self.task=asyncio.create_task(self.loop(),name='memory-learning-scheduler')

    async def loop(self):
        while True:
            try:
                jobs=await asyncio.to_thread(self.kernel.due)
                for job in jobs:self.submit(job)
            except Exception as exc:
                logging.getLogger(__name__).warning('Learning tick deferred (%s)',type(exc).__name__)
            await asyncio.sleep(15)

    async def close(self):
        self.running=False
        for task in [self.task,*self.work.values()]:
            if task:task.cancel()
        await asyncio.gather(*[t for t in [self.task,*self.work.values()] if t],return_exceptions=True)
