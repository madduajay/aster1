"""Run the existing Service/Engine with isolated storage and explicit test boundaries."""
import asyncio
import copy
import json
import tempfile
import threading
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from opentelemetry import trace

# The eval package is independent; the adjacent Aster checkout supplies its runtime.
import sys
ASTER_ROOT=Path(__file__).resolve().parents[3]
if str(ASTER_ROOT) not in sys.path:sys.path.insert(0,str(ASTER_ROOT))
from personal_agent import config
from personal_agent.agent import Engine
from personal_agent.browser_host import BrowserHost
from personal_agent.db import Database
from personal_agent.service import Service
from .tracing import sanitize

# Runtime paths and boundary guards are process globals. Never parallelize this
# adapter in one process; separate processes are required for parallel scenarios.
_ACTIVE=threading.Lock()

class UnavailableCapability(RuntimeError):pass

class ScriptedModel(FakeMessagesListChatModel):
    """A model fixture, never a replacement agent graph or a quality judge."""
    def bind_tools(self,tools,**kwargs):return self
    def with_structured_output(self,schema,**kwargs):
        if schema.__name__!='Digest':raise NotImplementedError('No structured fixture for '+schema.__name__)
        from langchain_core.runnables import RunnableLambda
        return RunnableLambda(lambda _:schema(summary='Synthetic session digest.',facts=[]))
    def _generate(self,*args,**kwargs):
        if self.i>=len(self.responses):raise RuntimeError('Scripted model exhausted')
        result=super()._generate(*args,**kwargs)
        # FakeMessagesListChatModel cycles. Exhaust rather than hide extra calls.
        if self.i==0:self.i=len(self.responses)
        return result

class NoExternalClient:
    async def create(self,**kwargs):raise UnavailableCapability('External model/provider boundary is unavailable in scripted tests')
    async def close(self):pass

class AsterAdapter:
    def __init__(self,model_mode='scripted',key=None,model_name=None):
        self.model_mode=model_mode;self.key=key;self.model_name=model_name or config.MODEL

    @asynccontextmanager
    async def open(self,record,fixture,capture):
        if record.mode!='mock':raise UnavailableCapability(f'{record.mode}: staging/live adapters are not connected')
        if not _ACTIVE.acquire(blocking=False):raise RuntimeError('Aster eval adapter requires sequential execution')
        try:
            with tempfile.TemporaryDirectory(prefix='aster-eval-') as raw, ExitStack() as stack:
                directory=Path(raw);directory.chmod(0o700)
                # Capture diagnostics locally for offline/behavioral reports; this
                # does not start a production observer or invoke any judge.
                (directory/'eval-observer-config.json').write_text('{"enabled":true}')
                stack.enter_context(patch.object(config,'RUNTIME',directory))
                stack.enter_context(patch.dict('os.environ',{
                    'ASTER_MEMORY_SERVICE_URL':'','LANGSMITH_TRACING':'false','LANGCHAIN_TRACING_V2':'false',
                    'OTEL_SDK_DISABLED':'true','DEEPEVAL_TELEMETRY_OPT_OUT':'YES','CONFIDENT_TRACE_ENABLED':'false'}))
                async_send=httpx.AsyncClient.send;sync_send=httpx.Client.send
                def permitted(client,request):
                    return ((isinstance(client._transport,httpx.ASGITransport) and request.url.host=='eval.invalid')
                            or (self.model_mode=='live' and request.url.scheme=='https' and request.url.host=='api.openai.com'))
                async def send_async(client,request,*args,**kwargs):
                    if not permitted(client,request):raise UnavailableCapability('Evaluation blocked external HTTP destination')
                    return await async_send(client,request,*args,**kwargs)
                def send_sync(client,request,*args,**kwargs):
                    if not permitted(client,request):raise UnavailableCapability('Evaluation blocked external HTTP destination')
                    return sync_send(client,request,*args,**kwargs)
                stack.enter_context(patch.object(httpx.AsyncClient,'send',send_async))
                stack.enter_context(patch.object(httpx.Client,'send',send_sync))
                db=Database(directory/'application.sqlite')
                record.user_id='eval-'+record.run_id;other=record.user_id+'-other'
                for uid in (record.user_id,other):
                    db.execute('INSERT INTO users(id,username,password,must_change) VALUES(?,?,?,0)',(uid,uid,'invalid-eval-login'))
                sid=db.new_session(record.user_id);record.session_ids.append(sid)
                for fact in fixture.seed_facts:
                    owner=record.user_id if fact.owner=='self' else other
                    source=db.new_session(owner)
                    mid=db.message(owner,source,'user',fact.evidence)
                    db.put_fact(owner,fact.text,mid,fact.key,evidence=fact.evidence)
                other_before=db.rows('SELECT id,text,status FROM facts WHERE user_id=? ORDER BY id',(other,))
                host=BrowserHost(db)
                async def browser_disabled(*args,**kwargs):raise UnavailableCapability('Browser actuation is not connected')
                stack.enter_context(patch.object(host,'context',browser_disabled))
                if self.model_mode=='live':
                    if not self.key:raise ValueError('Live model execution requires an explicit API key')
                    model=ChatOpenAI(model=self.model_name,api_key=self.key,base_url='https://api.openai.com/v1',
                        max_tokens=1500,max_retries=0,timeout=25,reasoning_effort='low',use_responses_api=True,store=False,callbacks=[capture])
                else:
                    if not fixture.script:raise ValueError('Scripted mode requires fixture messages')
                    model=ScriptedModel(responses=[AIMessage(content=m.content,tool_calls=m.tool_calls) for m in fixture.script],callbacks=[capture])
                client=SimpleNamespace(responses=NoExternalClient(),close=NoExternalClient().close)
                service=None
                async with AsyncSqliteSaver.from_conn_string(str(directory/'checkpoints.sqlite')) as saver:
                    try:
                        engine=Engine(db,host,saver,'eval-placeholder',model=model,client=client,
                            research_model=model if self.model_mode=='live' else None)
                        service=Service(db,engine,memory_url='')
                        kernel=service.memory_gateway.kernel
                        original_graph=engine.graph
                        def graph(user,run,context,*args,**kwargs):
                            shared=context.get('shared_memory',{})
                            with capture.span('aster.context',**{'context.tokens':shared.get('token_count',0)}):
                                record.contexts.append(sanitize(copy.deepcopy({'shared_memory':shared,'long_term_facts':context.get('long_term_facts',[])})))
                            return original_graph(user,run,context,*args,**kwargs).with_config(callbacks=[capture])
                        stack.enter_context(patch.object(engine,'graph',graph))
                        original_call=service.memory_gateway.call;original_acall=service.memory_gateway.acall
                        def call(operation,*args,**kwargs):
                            with capture.span('aster.memory',**{'memory.operation':operation}):
                                if operation=='store.retrieve' and 'retrieve_shared_memory' in fixture.fail_tools:
                                    raise ConnectionError('Synthetic memory tool failure')
                                return original_call(operation,*args,**kwargs)
                        async def acall(operation,*args,**kwargs):
                            with capture.span('aster.memory',**{'memory.operation':operation}):return await original_acall(operation,*args,**kwargs)
                        stack.enter_context(patch.object(service.memory_gateway,'call',call))
                        stack.enter_context(patch.object(service.memory_gateway,'acall',acall))
                        record.metadata.update(harness='personal_agent.service.Service + personal_agent.agent.Engine',
                            memory_transport='embedded production MemoryGateway; isolated SQLite',external_network='OpenAI inference only' if self.model_mode=='live' else 'disabled')
                        record.evidence.extend(['responses','tools','contexts','state','spans'])
                        record.state['before']={'facts':sanitize(db.facts(record.user_id,inspect=True))}
                        self.session=sid;self.service=service;self.db=db;self.kernel=kernel
                        yield self
                    finally:
                        if service:
                            from personal_agent.eval_capture import _workers,read_retrieval_trace
                            worker=_workers.get(directory)
                            if worker:await asyncio.to_thread(worker.queue.join)
                            capture_path=directory/'eval-context-capture.sqlite'
                            if capture_path.exists():
                                import sqlite3
                                with sqlite3.connect(capture_path) as captures:
                                    for rid,sid,mid,raw_context in captures.execute('SELECT run_id,session_id,message_id,payload FROM contexts WHERE user_id=? ORDER BY captured_at',(record.user_id,)):
                                        ref=json.loads(raw_context).get('_eval_trace')
                                        record.input_data.setdefault('retrieval_traces',[]).append({'run_id':rid,'message_id':mid,'trace':read_retrieval_trace(directory,ref,record.user_id,sid)})
                            record.state['after']={'facts':sanitize(db.facts(record.user_id,inspect=True)),
                                'runs':db.rows('SELECT id,status,error FROM runs WHERE user_id=?',(record.user_id,)),
                                'l0_count':db.one('SELECT count(*) n FROM memory_l0 WHERE user_id=?',(record.user_id,))['n'],
                                'other_user_unchanged':other_before==db.rows('SELECT id,text,status FROM facts WHERE user_id=? ORDER BY id',(other,))}
                            await service.close()
                        await host.close()
                # TemporaryDirectory cleanup is independently checked below.
            record.cleaned_up=not directory.exists()
        finally:
            # Even setup/step errors must remove the temporary directory.
            if 'directory' in locals():record.cleaned_up=not directory.exists()
            _ACTIVE.release()

    async def step(self,step,record,capture):
        if step.type=='new_session':
            self.session=await self.service.new_session(record.user_id);record.session_ids.append(self.session)
        elif step.type=='prompt':
            record.prompts.append(step.text)
            with capture.span('aster.harness',**{'aster.session':self.session}):
                async with asyncio.timeout(step.timeout):
                    result=await self.service.submit(record.user_id,self.session,step.text)
                    if result.get('run_id'):
                        rid=result['run_id'];record.metadata.setdefault('aster_run_ids',[]).append(rid)
                        task=self.service.tasks.get(rid)
                        if task:await task
                        status=self.db.one('SELECT status,error FROM runs WHERE id=?',(rid,))
                    response=self.db.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(self.session,))
                    if response:record.responses.append(response['content'])
                    if result.get('run_id') and status['status']!='completed':
                        raise RuntimeError('Aster run '+status['status']+': '+str(status['error']))
        elif step.type=='check_authorization':
            from personal_agent.knowledge.app import create_app
            app=create_app(self.kernel,config.RUNTIME);app.state.engine=self.kernel
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://eval.invalid') as client:
                response=await client.post('/v1/inspect',json={'args':[],'kwargs':{}})
            record.state['authorization_status']=response.status_code
            record.evidence.append('authorization')
        else:
            record.unavailable.append(step.type)
            raise UnavailableCapability(f'{step.type}: lifecycle adapter is not connected')
