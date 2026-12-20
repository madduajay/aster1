"""Independent local HTTPS process owning long-term memory and Temporal dreaming."""
import asyncio
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from .engine import KnowledgeService
from .security import MemorySecurity
from .. import config


class Invocation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    args: list = Field(default_factory=list,max_length=12)
    kwargs: dict = Field(default_factory=dict,max_length=12)
    asynchronous: bool=False



@asynccontextmanager
async def maintain_cache(app,kernel):
    await asyncio.to_thread(kernel.cache.purge)
    async def cleanup():
        while True:
            await asyncio.sleep(30)
            try:await asyncio.to_thread(kernel.cache.purge)
            except Exception:
                import logging
                logging.getLogger(__name__).warning('Context cache cleanup deferred')
    task=asyncio.create_task(cleanup());app.state.context_cache_task=task
    try:yield
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True)


def create_app(engine=None, runtime=None):
    runtime=runtime or config.RUNTIME
    security=MemorySecurity(runtime)
    @asynccontextmanager
    async def lifespan(app):
        if engine is not None:
            app.state.engine=engine
            async with maintain_cache(app,engine):yield
            return
        from ..db import Database
        from .scheduler import LearningScheduler
        from langchain_openai import ChatOpenAI
        from openai import AsyncOpenAI
        key=config.keychain_key()
        model=ChatOpenAI(model=config.MODEL,api_key=key,base_url='https://api.openai.com/v1',max_tokens=4096,max_retries=config.MODEL_MAX_RETRIES,timeout=45,reasoning_effort='low',use_responses_api=True,store=False)
        client=AsyncOpenAI(api_key=key,base_url='https://api.openai.com/v1',max_retries=config.MODEL_MAX_RETRIES,timeout=45)
        selector_model=ChatOpenAI(model=config.MODEL,api_key=key,base_url='https://api.openai.com/v1',max_tokens=1200,max_retries=0,timeout=5,reasoning_effort='low',use_responses_api=True,store=False)
        context_model=ChatOpenAI(model=config.MODEL,api_key=key,base_url='https://api.openai.com/v1',max_tokens=config.MEMORY_CONTEXT_ROUTING_MAX_TOKENS,max_retries=0,timeout=config.MEMORY_CONTEXT_ROUTING_TIMEOUT,reasoning_effort='low',use_responses_api=True,store=False)
        identity_model=ChatOpenAI(model=config.MODEL,api_key=key,base_url='https://api.openai.com/v1',max_tokens=2500,max_retries=0,timeout=8,reasoning_effort='low',use_responses_api=True,store=False)
        kernel=KnowledgeService(Database(),model,client,default_idle_seconds=300,selector_model=selector_model,context_model=context_model,identity_model=identity_model);del key
        app.state.engine=kernel
        dreaming=LearningScheduler(kernel)
        app.state.dreaming=dreaming
        try:
            if config.MEMORY_DREAMING_ENABLED and os.environ.get('ASTER_MEMORY_SCHEDULER','local')=='local':await dreaming.start()
            kernel.writer.dreaming_running=dreaming.running
            async with maintain_cache(app,kernel):yield
        finally:
            await dreaming.close();await client.close()
    app=FastAPI(title='Aster Memory & Knowledge Service',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    @app.get('/health')
    def health():
        result=app.state.engine.call('health')
        result['analysis_modes']=['auto','laya','llm']
        dreaming=getattr(app.state,'dreaming',None)
        if dreaming is not None:
            running=bool(dreaming.running and dreaming.task and not dreaming.task.done())
            external=os.environ.get('ASTER_MEMORY_SCHEDULER','local')=='external'
            result.update(dreaming_running=running,scheduler_mode='external' if external else 'local',ready=running or external or not config.MEMORY_DREAMING_ENABLED)
        return result
    @app.post('/v1/{operation}')
    async def invoke(operation:str,body:Invocation,request:Request,response:Response):
        role=security.role(request.headers)
        if not role:raise HTTPException(403,'Memory service authentication required')
        user=request.headers.get('x-aster-user','')
        # No payload logging and no remotely selected method names outside the allowlist.
        try:
            if body.asynchronous or operation in {'retrieve','resolve_retrieve','resolve_context'}:
                value=await app.state.engine.acall(operation,user,body.args,body.kwargs,role)
                reference=app.state.engine.trace_reference.get() if operation in {'retrieve','resolve_retrieve'} else None
                if reference:
                    if reference.get('id'):response.headers['X-Aster-Memory-Trace']=reference['id']
                    response.headers['X-Aster-Memory-Cache']='hit' if reference['cache_hit'] else 'miss'
                    for key,label in [('cache_key','Key'),('created_at','Created-At'),('expires_at','Expires-At')]:
                        if reference.get(key) is not None:response.headers['X-Aster-Memory-Cache-'+label]=str(reference[key])
                return value
            # SQLite work is short, but must not block asynchronous dreaming/model calls.
            return await asyncio.to_thread(app.state.engine.call,operation,user,body.args,body.kwargs,role)
        except PermissionError:raise HTTPException(403,'Memory operation denied') from None
        except LookupError:raise HTTPException(404,'Owned memory source not found') from None
        except (ValueError,TypeError) as exc:raise HTTPException(409,str(exc)[:300]) from None
    return app


def main():
    import uvicorn
    config.prepare()
    uvicorn.run(create_app(),host='127.0.0.1',port=55474,ssl_certfile=str(config.RUNTIME/'tls/server.pem'),ssl_keyfile=str(config.RUNTIME/'tls/server.key'),access_log=False)


if __name__=='__main__':main()
