"""Read-only decoder for pre-native Redis checkpoints. Never used for new writes."""
import asyncio
import base64
import json
from contextlib import asynccontextmanager
from urllib.parse import quote

from langgraph.checkpoint.base import BaseCheckpointSaver,CheckpointTuple,WRITES_IDX_MAP,get_checkpoint_id,get_checkpoint_metadata


class LegacyRedisCheckpointReader(BaseCheckpointSaver):
    def __init__(self,client):super().__init__();self.client=client

    def key(self,thread,namespace=''):
        return 'aster:checkpoints:'+quote(thread,safe='')+':'+quote(namespace,safe='')

    def load(self,value):
        kind,body=json.loads(value);return self.serde.loads_typed((kind,base64.b64decode(body)))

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

    async def aget_tuple(self,config):return await asyncio.to_thread(self.get_tuple,config)
    async def alist(self,config,**kwargs):
        for item in await asyncio.to_thread(lambda:list(self.list(config,**kwargs))):yield item
