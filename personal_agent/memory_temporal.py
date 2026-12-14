"""Temporal worker and minute tick for idle D1 and timezone-aware daily D2."""
import asyncio
from datetime import timedelta

from temporalio import activity
from temporalio.client import Schedule,ScheduleActionStartWorkflow,ScheduleSpec,ScheduleIntervalSpec,SchedulePolicy,ScheduleOverlapPolicy,ScheduleAlreadyRunningError
from temporalio.worker import Worker

from . import config
from .memory_workflows import MemoryDream,MemorySweep


class MemoryTemporal:
    def __init__(self,service):
        self.service=service;self.worker=None;self.task=None;self.running=False

    @activity.defn(name='memory_due')
    async def due(self)->list:
        return self.service.layered_memory.due()

    @activity.defn(name='memory_dream')
    async def dream(self,request:dict)->dict:
        if request['stage']=='D2_TRANSACTIONS':
            from .knowledge.transactions import Transactions
            ledger=Transactions(self.service.layered_memory.db)
            if request not in ledger.due():return {'status':'deferred'}
            return await asyncio.to_thread(ledger.run_daily,request['user_id'],request['day'])
        prior=self.service.layered_memory.db.one("SELECT id FROM memory_dream_runs WHERE id=? AND user_id=? AND state='completed'",(request['job_id'],request['user_id']))
        if prior:return {'status':'already_completed'}
        # Keep the scheduled watermark stable even if new chat turns arrive.
        from .knowledge.cadence import pending_through
        db=self.service.layered_memory.db
        settings=db.one('SELECT enabled FROM memory_user_settings WHERE user_id=?',(request['user_id'],))
        manual=db.one("SELECT id FROM background_jobs WHERE user_id=? AND kind='memory_manual_d2' AND state='queued'",(request['user_id'],))
        if settings and not settings['enabled'] and not manual:return {'status':'deferred'}
        target=request.get('through_sequence')
        if request['stage']=='D2' and target is not None and pending_through(db,request['user_id'],target):
            return {'status':'deferred','reason':'D1 catch-up pending'}
        # Foreground digests already retain pending data; learning snapshots do
        # not run another foreground writer while the user is chatting.
        from .layered_memory import MemoryStore
        store=MemoryStore(self.service.layered_memory.db)
        episode_ids=None;note_ids=None
        if request.get('through_sequence') is not None and request['stage']=='D1':
            episode_ids=[e['id'] for e in store.episodes(request['user_id'],limit=1000) if self.service.layered_memory.db.one('SELECT ingest_sequence FROM memory_l0_records WHERE episode_id=?',(e['id'],))['ingest_sequence']<=request['through_sequence']][:12]
        if target is not None and request['stage']=='D2':
            from types import SimpleNamespace
            from .knowledge.cadence import graph_pending
            note_ids=[n['id'] for n in graph_pending(SimpleNamespace(db=db,store=store),request['user_id'],target)]
        result=await self.service.layered_memory.agents.run(request['user_id'],request['stage'],request['job_id'],episode_ids=episode_ids,note_ids=note_ids,through_sequence=target)
        if result['status'] in {'completed','already_completed'}:
            self.service.layered_memory.db.execute("UPDATE background_jobs SET state='completed' WHERE id=? AND kind='memory_manual_d2'",(request['job_id'],))
        return result

    async def start(self,client):
        if not config.MEMORY_DREAMING_ENABLED:return
        self.worker=Worker(client,task_queue='aster-memory-v1',workflows=[MemoryDream,MemorySweep],activities=[self.due,self.dream],graceful_shutdown_timeout=timedelta(seconds=2))
        self.task=asyncio.create_task(self.worker.run())
        try:
            await client.create_schedule('aster-memory-dreaming-v1',Schedule(
                action=ScheduleActionStartWorkflow(MemorySweep.run,id='aster-memory-sweep',task_queue='aster-memory-v1'),
                spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(minutes=1))]),
                policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP)))
        except ScheduleAlreadyRunningError:pass
        except BaseException:
            await self.close();raise
        self.running=True

    async def close(self):
        self.running=False
        if self.worker:
            await self.worker.shutdown()
            await self.task
        self.worker=None;self.task=None
