"""Typed memory facades; configured remote failures never fall back to local storage."""
import os
from contextvars import ContextVar
import ssl
from pathlib import Path
import httpx
from fastapi.encoders import jsonable_encoder
from . import config
from .knowledge.security import MemorySecurity

MEMORY_ORIGIN='https://aster.localhost:55474'


class MemoryUnavailable(ConnectionError):
    pass


class MethodProxy:
    def __init__(self,gateway,prefix,allowed,asynchronous=()):
        self.gateway,self.prefix,self.allowed,self.asynchronous=gateway,prefix,set(allowed),set(asynchronous)
    def __getattr__(self,name):
        if name not in self.allowed:raise AttributeError(name)
        operation=self.prefix+name
        if name in self.asynchronous:
            async def method(*args,**kwargs):return await self.gateway.acall(operation,*args,**kwargs)
        else:
            def method(*args,**kwargs):return self.gateway.call(operation,*args,**kwargs)
        return method


class MemoryGateway:
    def __init__(self,db=None,model=None,client=None,url=None,runtime=None,role='harness',transport=None):
        self.url=os.environ.get('ASTER_MEMORY_SERVICE_URL','') if url is None else url
        self.runtime=Path(runtime or config.RUNTIME);self.role=role;self.transport=transport
        self.security=MemorySecurity(self.runtime)
        self.kernel=None
        self.trace_reference=ContextVar('aster_client_memory_trace',default=None)
        if not self.url:
            if db is None:raise ValueError('Embedded memory transport requires a database')
            from .knowledge.engine import KnowledgeService
            self.kernel=KnowledgeService(db,model,client)
        from .knowledge.engine import KnowledgeService
        self.legacy=MethodProxy(self,'legacy.',KnowledgeService.legacy_operations,{'retry_pending','summarize'})
        self.store=MethodProxy(self,'store.',KnowledgeService.store_operations|{'retrieve','ontology'})
        self.consolidator=MethodProxy(self,'',{'consolidate'},{'consolidate'})
        if self.kernel:
            from types import SimpleNamespace
            from .memory_temporal import MemoryTemporal
            self.dreaming=MemoryTemporal(SimpleNamespace(layered_memory=self.kernel.layered,memory=self.kernel.writer.legacy))
        else:self.dreaming=RemoteDreaming(self)

    @staticmethod
    def normalize(operation,args):
        if operation=='store.retrieve':operation='retrieve'
        if operation=='store.ontology':operation='ontology'
        global_ops={'ontology','ontology_inspect','seed_users','health','drain','running_dreams','agent_memory','learning_due'}
        if operation in global_ops:return operation,'',args
        if not args:raise ValueError('Memory owner required')
        return operation,args[0],args[1:]

    def options(self,user):
        cert=Path(os.environ.get('ASTER_MEMORY_CA_FILE',str(self.runtime/'tls/server.pem')))
        verify=ssl.create_default_context(cafile=str(cert) if cert.exists() else None) if self.transport is None else True
        return {'verify':verify,'trust_env':False,'timeout':httpx.Timeout(300,connect=3),'transport':self.transport,'headers':self.security.headers(user,self.role)}

    @staticmethod
    def result(response):
        if response.status_code==404:raise LookupError('Owned memory source not found')
        if response.status_code==403:raise PermissionError('Memory operation denied')
        if response.status_code in {409,422}:raise ValueError(response.json().get('detail','Invalid memory request'))
        if response.status_code>=500:raise MemoryUnavailable('Memory & Knowledge Service is unavailable')
        response.raise_for_status();return response.json()

    @staticmethod
    def memory_reference(response):
        result={'id':response.headers.get('X-Aster-Memory-Trace'),'cache_hit':response.headers.get('X-Aster-Memory-Cache')=='hit',
            'cache_key':response.headers.get('X-Aster-Memory-Cache-Key')}
        for key,label in [('created_at','Created-At'),('expires_at','Expires-At')]:
            try:result[key]=float(response.headers['X-Aster-Memory-Cache-'+label])
            except (KeyError,ValueError):result[key]=None
        return result

    def call(self,operation,*args,**kwargs):
        operation,user,args=self.normalize(operation,args)
        if self.kernel:
            value=self.kernel.call(operation,user,args,kwargs,self.role)
            if operation=='retrieve':self.trace_reference.set(self.kernel.trace_reference.get())
            return value
        try:
            with httpx.Client(**self.options(user)) as client:
                response=client.post(self.url+'/v1/'+operation,json=jsonable_encoder({'args':args,'kwargs':kwargs}))
        except (httpx.TransportError,OSError) as exc:raise MemoryUnavailable('Memory & Knowledge Service is unavailable') from exc
        value=self.result(response)
        if operation=='retrieve':self.trace_reference.set(self.memory_reference(response))
        return value

    async def acall(self,operation,*args,**kwargs):
        operation,user,args=self.normalize(operation,args)
        if self.kernel:
            value=await self.kernel.acall(operation,user,args,kwargs,self.role)
            if operation=='retrieve':self.trace_reference.set(self.kernel.trace_reference.get())
            if operation in {'resolve_retrieve','resolve_context'}:self.trace_reference.set(value['cache'])
            return value
        try:
            options=self.options(user)
            if operation=='learning_execute' and self.role=='scheduler':options['timeout']=httpx.Timeout(None,connect=3)
            async with httpx.AsyncClient(**options) as client:
                response=await client.post(self.url+'/v1/'+operation,json=jsonable_encoder({'args':args,'kwargs':kwargs,'asynchronous':True}))
        except (httpx.TransportError,OSError) as exc:raise MemoryUnavailable('Memory & Knowledge Service is unavailable') from exc
        value=self.result(response)
        if operation=='retrieve':self.trace_reference.set(self.memory_reference(response))
        if operation in {'resolve_retrieve','resolve_context'}:self.trace_reference.set(value['cache'])
        return value

    async def retrieve(self,user,query='',session=None,current_request=None):
        kwargs={'current_request':current_request} if current_request is not None else {}
        return await self.acall('retrieve',user,query,session,**kwargs)


class RemoteDreaming:
    def __init__(self,gateway):self.gateway=gateway;self.running=False
    async def start(self,client):
        health=await self.gateway.acall('health')
        self.running=bool(health['ready'] and config.MEMORY_DREAMING_ENABLED)
    async def close(self):self.running=False


def gateway_for(service):
    gateway=getattr(service,'memory_gateway',None)
    if gateway is None:
        engine=getattr(service,'engine',None)
        gateway=MemoryGateway(service.db,getattr(engine,'model',None),getattr(engine,'client',None))
        service.memory_gateway=gateway
    return gateway


class SharedMemoryClient:
    def __init__(self,runtime,role):
        self.runtime=Path(runtime)
        self.gateway=MemoryGateway(url=os.environ.get('ASTER_MEMORY_SERVICE_URL',MEMORY_ORIGIN),runtime=runtime,role=role)
    async def call(self,operation,user,body):
        if operation=='retrieve':return await self.gateway.retrieve(user,body.get('query',''),body.get('session_id'))
        if operation=='cached_contexts':return await self.gateway.acall('cached_contexts',user,body['context_ids'])
        if operation=='propose':return await self.gateway.acall('propose',user,body['session_id'],body['note'])
        raise ValueError('Unknown shared memory operation')
