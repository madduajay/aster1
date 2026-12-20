"""Maintained LangGraph Redis saver with a bounded legacy import boundary.

The native saver owns checkpoint encoding, versions, pending writes, namespaces
and deletion. Legacy stores are read-only and retained for rollback. Imports
copy the full parent chain and pending writes before publishing a completion
marker; a process crash retries an idempotent import, never a partial head.
"""
import asyncio
import hashlib
from contextlib import AsyncExitStack,asynccontextmanager

from langgraph.checkpoint.redis.aio import AsyncRedisSaver


class NativeRedisCheckpointSaver(AsyncRedisSaver):
    def __init__(self,*args,legacy=(),**kwargs):
        super().__init__(*args,**kwargs);self.legacy=tuple(legacy)

    def migration_key(self,thread):
        return 'aster:native-checkpoint-import:'+hashlib.sha256(thread.encode()).hexdigest()

    async def import_thread(self,thread):
        if not self.legacy:return
        key=self.migration_key(thread)
        if await self._redis.exists(key):return
        async with self._redis.lock(key+':lock',timeout=300,blocking_timeout=300):
            if await self._redis.exists(key):return
            rows={}
            for source in self.legacy:
                async for row in source.alist({'configurable':{'thread_id':thread}}):
                    rows[(row.config['configurable'].get('checkpoint_ns',''),row.checkpoint['id'])]=row
            for row in sorted(rows.values(),key=lambda r:r.checkpoint['id']):
                cfg={'configurable':{'thread_id':thread,'checkpoint_ns':row.config['configurable'].get('checkpoint_ns','')}}
                if row.parent_config:cfg['configurable']['checkpoint_id']=row.parent_config['configurable']['checkpoint_id']
                saved=await super().aput(cfg,row.checkpoint,row.metadata,row.checkpoint.get('channel_versions',{}))
                grouped={}
                for task,channel,value in row.pending_writes or []:grouped.setdefault(task,[]).append((channel,value))
                for task,writes in grouped.items():await super().aput_writes(saved,writes,task)
            # No TTL: deletion must not cause old checkpoints to reappear.
            await self._redis.set(key,str(len(rows)))

    async def aget_tuple(self,config):
        await self.import_thread(config['configurable']['thread_id'])
        return await super().aget_tuple(config)

    async def alist(self,config,**kwargs):
        if config:await self.import_thread(config['configurable']['thread_id'])
        async for row in super().alist(config,**kwargs):yield row

    async def adelete_thread(self,thread_id):
        # Preserve a tombstone before deletion to prevent legacy resurrection.
        await self._redis.set(self.migration_key(thread_id),'deleted')
        await super().adelete_thread(thread_id)


@asynccontextmanager
async def harness_checkpointer(path):
    from .harness_memory import storage_urls
    urls=storage_urls();url=urls['checkpoints']
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    if not url:
        async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:yield saver
        return
    async with AsyncExitStack() as stack:
        legacy=[]
        if path.exists():legacy.append(await stack.enter_async_context(AsyncSqliteSaver.from_conn_string(str(path))))
        # Legacy hashes can coexist on the same server, or be read from the
        # retained original instance during a Redis JSON/Search migration.
        from redis import Redis
        from .legacy_checkpoints import LegacyRedisCheckpointReader
        client=Redis.from_url(urls.get('legacy_checkpoints') or url,socket_connect_timeout=2,socket_timeout=2)
        stack.callback(client.close)
        await asyncio.to_thread(client.ping)
        legacy.append(LegacyRedisCheckpointReader(client))
        saver=NativeRedisCheckpointSaver(url,legacy=legacy)
        await stack.enter_async_context(saver)
        yield saver
