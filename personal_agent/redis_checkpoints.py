"""LangGraph checkpoints on ordinary Redis, with no TTL or unsafe pruning.

Immutable checkpoints retain the complete parent chain for interrupt/resume
and DeltaChannel reconstruction. Redis must use persistence and noeviction.
"""
import asyncio
import base64
import json
from contextlib import asynccontextmanager
from urllib.parse import quote

from langgraph.checkpoint.base import BaseCheckpointSaver,CheckpointTuple,WRITES_IDX_MAP,get_checkpoint_id,get_checkpoint_metadata


class RedisCheckpointSaver(BaseCheckpointSaver):
    def __init__(self,client):super().__init__();self.client=client

    def key(self,thread,namespace=''):
        return 'aster:checkpoints:'+quote(thread,safe='')+':'+quote(namespace,safe='')

    def dump(self,value):
        kind,body=self.serde.dumps_typed(value)
        return json.dumps([kind,base64.b64encode(body).decode()])

    def load(self,value):
        kind,body=json.loads(value);return self.serde.loads_typed((kind,base64.b64decode(body)))

    def get_next_version(self,current,channel):
        # Accept previously persisted SQLite channel-version strings as well.
        import random
        value=0 if current is None else current if isinstance(current,int) else int(current.split('.')[0])
        return f'{value+1:032}.{random.random():016}'

    def get_tuple(self,config):
        options=config['configurable'];thread=options['thread_id'];ns=options.get('checkpoint_ns','');key=self.key(thread,ns)
        cid=get_checkpoint_id(config)
        if not cid:
            candidates=self.client.zrevrange(key+':ids',0,0)
            if not candidates:return None
            cid=candidates[0].decode() if isinstance(candidates[0],bytes) else candidates[0]
        raw=self.client.hget(key+':data',cid)
        if raw is None:return None
        row=json.loads(raw);checkpoint=self.load(row['checkpoint'])
        writes=[json.loads(v) for v in self.client.hvals(key+':writes:'+cid)]
        writes.sort(key=lambda r:(r['path'],r['task'],r['index']))
        cfg={'configurable':{'thread_id':thread,'checkpoint_ns':ns,'checkpoint_id':cid}}
        parent={'configurable':{**cfg['configurable'],'checkpoint_id':row['parent']}} if row['parent'] else None
        return CheckpointTuple(cfg,checkpoint,self.load(row['metadata']),parent,
            [(w['task'],w['channel'],self.load(w['value'])) for w in writes])

    def put(self,config,checkpoint,metadata,new_versions):
        options=config['configurable'];thread=options['thread_id'];ns=options.get('checkpoint_ns','');key=self.key(thread,ns)
        cid=checkpoint['id'];values=dict(checkpoint.get('channel_values',{}))
        blobs={}
        for channel,version in checkpoint.get('channel_versions',{}).items():
            field=json.dumps([channel,version])
            if channel in new_versions:
                blobs[field]=self.dump((channel in values,values.get(channel)))
            elif channel not in values:
                raw=self.client.hget(key+':blobs',field)
                if raw:
                    present,value=self.load(raw)
                    if present:values[channel]=value
        row={'checkpoint':self.dump({**checkpoint,'channel_values':values}),
            'metadata':self.dump(get_checkpoint_metadata(config,metadata)),'parent':get_checkpoint_id(config)}
        with self.client.pipeline(transaction=True) as pipe:
            if blobs:pipe.hset(key+':blobs',mapping=blobs)
            pipe.hset(key+':data',cid,json.dumps(row))
            # UUID checkpoint IDs are time-ordered; equal scores use lexical order.
            pipe.zadd(key+':ids',{cid:0});pipe.sadd('aster:checkpoint_namespaces',json.dumps([thread,ns]));pipe.execute()
        return {'configurable':{'thread_id':thread,'checkpoint_ns':ns,'checkpoint_id':cid}}

    def put_writes(self,config,writes,task_id,task_path=''):
        options=config['configurable'];key=self.key(options['thread_id'],options.get('checkpoint_ns',''))+':writes:'+options['checkpoint_id']
        with self.client.pipeline(transaction=True) as pipe:
            for index,(channel,value) in enumerate(writes):
                index=WRITES_IDX_MAP.get(channel,index);field=json.dumps([task_id,index])
                row=json.dumps({'task':task_id,'path':task_path,'index':index,'channel':channel,'value':self.dump(value)})
                (pipe.hset if index<0 else pipe.hsetnx)(key,field,row)
            pipe.execute()

    def list(self,config,*,filter=None,before=None,limit=None):
        found=[]
        for encoded in self.client.smembers('aster:checkpoint_namespaces'):
            thread,ns=json.loads(encoded)
            if config and (thread!=config['configurable']['thread_id'] or
                'checkpoint_ns' in config['configurable'] and ns!=config['configurable']['checkpoint_ns']):continue
            for raw in self.client.zrevrange(self.key(thread,ns)+':ids',0,-1):
                cid=raw.decode() if isinstance(raw,bytes) else raw
                if before and cid>=get_checkpoint_id(before):continue
                item=self.get_tuple({'configurable':{'thread_id':thread,'checkpoint_ns':ns,'checkpoint_id':cid}})
                if item and all(item.metadata.get(k)==v for k,v in (filter or {}).items()):found.append(item)
        found.sort(key=lambda r:r.checkpoint['id'],reverse=True)
        yield from found if limit is None else found[:limit]

    def delete_thread(self,thread_id):
        for encoded in self.client.smembers('aster:checkpoint_namespaces'):
            thread,ns=json.loads(encoded)
            if thread!=thread_id:continue
            key=self.key(thread,ns)
            ids=self.client.zrange(key+':ids',0,-1)
            keys=[key+':data',key+':ids',key+':blobs']+[key+':writes:'+(i.decode() if isinstance(i,bytes) else i) for i in ids]
            with self.client.pipeline(transaction=True) as pipe:
                pipe.delete(*keys);pipe.srem('aster:checkpoint_namespaces',encoded);pipe.execute()

    async def aget_tuple(self,config):return await asyncio.to_thread(self.get_tuple,config)
    async def aput(self,config,checkpoint,metadata,new_versions):return await asyncio.to_thread(self.put,config,checkpoint,metadata,new_versions)
    async def aput_writes(self,config,writes,task_id,task_path=''):return await asyncio.to_thread(self.put_writes,config,writes,task_id,task_path)
    async def adelete_thread(self,thread_id):return await asyncio.to_thread(self.delete_thread,thread_id)
    async def alist(self,config,*,filter=None,before=None,limit=None):
        for item in await asyncio.to_thread(lambda:list(self.list(config,filter=filter,before=before,limit=limit))):yield item


@asynccontextmanager
async def harness_checkpointer(path):
    from .harness_memory import storage_urls
    urls=storage_urls();url=urls['checkpoints']
    if not url:
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
        async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:yield saver
        return
    from redis import Redis
    client=Redis.from_url(url,socket_connect_timeout=2,socket_timeout=2)
    await asyncio.to_thread(client.ping)
    try:
        if path.exists():
            from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
            async with AsyncSqliteSaver.from_conn_string(str(path)) as legacy:
                yield MigratingRedisCheckpointSaver(client,legacy)
        else:yield RedisCheckpointSaver(client)
    finally:await asyncio.to_thread(client.close)


class MigratingRedisCheckpointSaver(RedisCheckpointSaver):
    """Import an existing SQLite thread on first use, keeping its parent chain."""
    def __init__(self,client,legacy):super().__init__(client);self.legacy=legacy;self._imports={}

    async def aget_tuple(self,config):
        existing=await super().aget_tuple(config)
        if existing:return existing
        thread=config['configurable']['thread_id']
        async with self._imports.setdefault(thread,asyncio.Lock()):
            rows=[r async for r in self.legacy.alist({'configurable':{'thread_id':thread}})]
            for row in reversed(rows):
                await self.aput(row.parent_config or {'configurable':{k:v for k,v in row.config['configurable'].items() if k!='checkpoint_id'}},
                    row.checkpoint,row.metadata,row.checkpoint.get('channel_versions',{}))
                grouped={}
                for task,channel,value in row.pending_writes or []:grouped.setdefault(task,[]).append((channel,value))
                for task,writes in grouped.items():await self.aput_writes(row.config,writes,task)
            return await super().aget_tuple(config)
