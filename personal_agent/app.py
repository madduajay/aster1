import asyncio
import hashlib
import json
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from typing import Literal

from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from .redis_checkpoints import harness_checkpointer
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config
from .agent import Engine
from .browser_host import BrowserHost
from .browser_intent import browser_preview_run
from .db import Database, PASSWORDS
from .service import Service
from .approvals import approval_text, display_message
from .browser_recovery import input_text
from .browser_diagnostics import load_diagnostics
from .attachments import image_media, attachment_view, IMAGE_MEDIA
from .layered_memory import NoteProposal
from .memory_client import gateway_for, MEMORY_ORIGIN, MemoryUnavailable


class MemoryRead(BaseModel):
    query:str=Field(default='',max_length=2000)
    session_id:str|None=None


class SpecialistEntities(BaseModel):
    request_id:str=Field(min_length=1,max_length=200)
    role:Literal['dining','travel']
    domain:Literal['dining','hotels','flights']
    stage:Literal['task','candidates']
    text:str=Field(min_length=1,max_length=16000)


class MemoryCandidate(BaseModel):
    session_id:str
    note:NoteProposal


class MemorySettings(BaseModel):
    enabled:bool=True
    timezone:str=Field(default=config.TIMEZONE,max_length=100)
    d1_idle_seconds:int=Field(default=300,ge=60,le=86400)
    d2_hour:int=Field(default=2,ge=0,le=23)


class InspectorUnlock(BaseModel):
    token:str=Field(min_length=1,max_length=128)


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class Turn(BaseModel):
    pending_input_id: str | None = Field(default=None, max_length=64)
    session_id: str
    text: str = Field(min_length=1, max_length=16000)
    attachment_ids: list[str] = Field(default_factory=list, max_length=10)
    analysis_mode: Literal['auto','laya','llm'] = config.NLU_DEFAULT_MODE


class Rerun(BaseModel):
    analysis_mode: Literal['auto','laya','llm'] = 'llm'


class DiningDetails(BaseModel):
    location: str = Field(min_length=2,max_length=80)
    date: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    party_size: int = Field(ge=1,le=20)


class Approval(BaseModel):
    approval_id: str
    decision: str = Field(pattern='^(approve|reject)$')


class InputReply(BaseModel):
    input_id: str
    text: str = Field(min_length=1,max_length=2000)
    completed_in_browser: bool = False


class ManualAction(BaseModel):
    input_id: str
    operation: str = Field(pattern='^(open|click|type|key|scroll)$')
    x: float | None = None
    y: float | None = None
    text: str | None = Field(default=None,max_length=2000)
    key: str | None = Field(default=None,max_length=32)


class BrowserModeSelection(BaseModel):
    mode: str = Field(pattern='^(headless|visible)$')


class MemoryCorrection(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    session_id: str


def browser_panel_closed(database,run_id):
    event=database.one("SELECT e.payload,r.status,r.approval_id FROM events e JOIN runs r ON r.id=e.run_id WHERE e.run_id=? AND e.kind='browser_panel' ORDER BY e.id DESC LIMIT 1",(run_id,))
    if not event or event['status'] not in {'input','completed'}:return False
    state=json.loads(event['payload'])
    return state.get('visible') is False and (event['status']=='completed' or state.get('input_id')==event['approval_id'])


def create_app(database=None, service=None):
    @asynccontextmanager
    async def lifespan(app):
        if service is not None:
            app.state.db, app.state.service = database, service
            yield
            return
        db = Database()
        db.seed()
        browsers = BrowserHost(db)
        # Avoid provider keys in the environment, arguments, frontend, or logs.
        key = config.keychain_key()
        async with harness_checkpointer(config.RUNTIME / 'checkpoints.sqlite') as saver:
            engine = Engine(db, browsers, saver, key)
            engine.browser_tasks.recover()
            del key
            app.state.db, app.state.service = db, Service(db, engine, memory_url=MEMORY_ORIGIN)
            app.state.service.recover()
            app.state.service.analyzer.warm()
            await app.state.service.dining.start()
            await app.state.service.availability.start()
            await app.state.service.dreaming.start(app.state.service.availability.client)
            app.state.service.background.start()
            try:
                yield
            finally:
                await app.state.service.close()
                await engine.browser_tasks.close()
                await browsers.close()
                await engine.client.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    origins = config.allowed_origins()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', *{urlsplit(o).hostname for o in origins}])
    if database is not None:
        app.state.db, app.state.service = database, service

    @app.middleware('http')
    async def security(request, call_next):
        if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
            origin = request.headers.get('origin')
            from availability.security import Security
            internal=request.url.path.startswith(('/api/internal/memory/','/api/internal/nlu/')) and Security(config.RUNTIME).authorize(request.headers)
            if not internal and (origin not in origins or urlsplit(origin).netloc != request.headers.get('host')):
                return Response('Origin rejected', status_code=403)
            length = request.headers.get('content-length', '0')
            maximum = 50_000_000 if request.url.path == '/api/uploads' else 70000
            if not length.isdigit() or int(length) > maximum:
                return Response('Request too large or missing length', status_code=413)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        sockets=' '.join(origin.replace('https://','wss://') for origin in origins)
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self' "+sockets+"; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        return response

    def identity(request: Request):
        raw = request.cookies.get('pa_session', '')
        row = request.app.state.db.one("""SELECT u.*,l.token FROM logins l JOIN users u ON u.id=l.user_id
            WHERE l.token=? AND l.expires>?""", (token_hash(raw), time.time()))
        if not row:
            raise HTTPException(401, 'Please log in')
        return row

    def user(row=Depends(identity)):
        if row['must_change']:
            raise HTTPException(403, 'Change your temporary password first')
        return row['id']

    def db(request):
        return request.app.state.db

    def memory_owner(request:Request):
        from availability.security import Security
        uid=request.headers.get('x-aster-user','')
        if not uid or not Security(config.RUNTIME).authorize(request.headers,uid) or not db(request).one('SELECT id FROM users WHERE id=?',(uid,)):
            raise HTTPException(403,'Internal memory access denied')
        return uid

    @app.post('/api/internal/nlu/entities')
    async def specialist_entities(body:SpecialistEntities,request:Request,uid=Depends(memory_owner)):
        from availability.store import Store
        from availability.contracts import Task,ROLE_DOMAINS
        row=Store(config.RUNTIME/'availability.sqlite').one(
            'SELECT envelope FROM tasks WHERE id=? AND user_id=? AND role=?',(body.request_id,uid,body.role))
        if not row:raise HTTPException(403,'Owned specialist task required')
        task=Task.model_validate_json(row['envelope'])
        if (task.analysis_mode!='auto' or body.domain not in ROLE_DOMAINS[body.role]
            or body.domain not in {q.domain for q in task.queries}):
            raise HTTPException(403,'Local extraction is disabled for this task')
        if body.stage=='task' and body.text!=task.prompt:raise HTTPException(403,'Task text mismatch')
        from .local_entities import extract
        return await extract(request.app.state.service.analyzer,body.text,body.domain,body.stage)

    @app.post('/api/internal/memory/retrieve')
    async def retrieve_shared_memory(body:MemoryRead,request:Request,uid=Depends(memory_owner)):
        memory=gateway_for(request.app.state.service)
        result=await memory.retrieve(uid,body.query,body.session_id)
        if body.session_id:memory.store.track_retrieval(uid,body.session_id,result)
        return result

    @app.post('/api/internal/memory/propose')
    async def propose_shared_memory(body:MemoryCandidate,request:Request,uid=Depends(memory_owner)):
        agent=request.headers.get('x-aster-agent','unknown')
        if agent not in {'aster','travel','dining'}:raise HTTPException(403,'Unknown memory client')
        return gateway_for(request.app.state.service).store.enqueue(uid,body.session_id,agent,body.note)

    @app.get('/api/memory/layers')
    async def memory_layers(request:Request,uid=Depends(user)):
        return gateway_for(request.app.state.service).store.inspect(uid)

    def inspector_scope(request:Request):
        from .memory_inspector import InspectorAuth
        if InspectorAuth(config.RUNTIME).valid(request.cookies.get(InspectorAuth.cookie,'')):return None
        return user(identity(request))

    @app.post('/api/memory/inspection/owner-session')
    async def unlock_inspector(body:InspectorUnlock,request:Request,response:Response):
        from .memory_inspector import InspectorAuth
        now=time.time();bucket='memory-inspector-owner'
        with db(request).connect() as c:
            if c.execute('SELECT COUNT(*) FROM attempts WHERE bucket=? AND at>?',(bucket,now-300)).fetchone()[0]>=8:
                raise HTTPException(429,'Too many attempts. Try again later.')
            c.execute('INSERT INTO attempts VALUES(?,?)',(bucket,now))
        auth=InspectorAuth(config.RUNTIME);cookie=auth.unlock(body.token)
        if not cookie:raise HTTPException(401,'Owner access key is incorrect')
        response.set_cookie(auth.cookie,cookie,secure=True,httponly=True,samesite='strict',max_age=auth.lifetime,path='/api/memory')
        return {'owner':True}

    @app.delete('/api/memory/inspection/owner-session')
    async def lock_inspector(response:Response):
        from .memory_inspector import InspectorAuth
        response.delete_cookie(InspectorAuth.cookie,path='/api/memory',secure=True,httponly=True,samesite='strict')
        return {'owner':False}

    @app.get('/api/memory/inspection/users')
    async def inspector_users(request:Request,scope=Depends(inspector_scope)):
        users=db(request).rows('SELECT id,username FROM users'+(' WHERE id=?' if scope else '')+' ORDER BY username',(scope,) if scope else ())
        return {'owner':scope is None,'users':users}

    @app.get('/api/memory/inspection/ontology')
    async def inspector_ontology(request:Request,scope=Depends(inspector_scope)):
        if scope is not None:raise HTTPException(403,'Owner access is required')
        return gateway_for(request.app.state.service).call('ontology_inspect')

    @app.get('/api/memory/inspection/agent')
    async def inspector_agent_memory(request:Request,scope=Depends(inspector_scope)):
        if scope is not None:raise HTTPException(403,'Owner access is required')
        return gateway_for(request.app.state.service).call('agent_memory')

    @app.get('/api/memory/inspection/users/{user_id}')
    async def inspector_state(user_id:str,request:Request,scope=Depends(inspector_scope),
                              layer:str=Query('all',pattern='^(all|l0|l1|l2|l3|transactions)$'),limit:int=Query(25,ge=1,le=100),
                              offset:int=Query(0,ge=0,le=1000000),q:str=Query('',max_length=200)):
        if scope is not None and scope!=user_id:raise HTTPException(403,'This memory belongs to another user')
        return gateway_for(request.app.state.service).call('inspect',user_id,layer=layer,limit=limit,offset=offset,query=q.strip())

    @app.get('/api/memory/inspection/users/{user_id}/conversation-activity')
    async def inspector_session_activity(user_id:str,request:Request,response:Response,scope=Depends(inspector_scope),session_id:str|None=None):
        if scope is not None and scope!=user_id:raise HTTPException(403,'This memory belongs to another user')
        response.headers['Cache-Control']='no-store'
        return await gateway_for(request.app.state.service).acall('inspect_session_activity',user_id,session_id)

    @app.get('/api/memory/inspection/users/{user_id}/sessions')
    async def inspector_sessions(user_id:str,request:Request,response:Response,scope=Depends(inspector_scope),
                                 limit:int=Query(25,ge=1,le=100),offset:int=Query(0,ge=0,le=1000000),
                                 q:str=Query('',max_length=200),active_only:bool=True):
        if scope is not None and scope!=user_id:raise HTTPException(403,'This memory belongs to another user')
        response.headers['Cache-Control']='no-store'
        return await gateway_for(request.app.state.service).acall('inspect_sessions',user_id,
            limit=limit,offset=offset,query=q.strip(),active_only=active_only)

    @app.get('/api/memory/inspection/users/{user_id}/sessions/{session_id}')
    async def inspector_session(user_id:str,session_id:str,request:Request,response:Response,scope=Depends(inspector_scope),
                                limit:int=Query(50,ge=1,le=100),before_message:int|None=Query(None,ge=1)):
        if scope is not None and scope!=user_id:raise HTTPException(403,'This memory belongs to another user')
        response.headers['Cache-Control']='no-store'
        result=await gateway_for(request.app.state.service).acall('inspect_session',user_id,session_id,
            limit=limit,before_message=before_message)
        memory=getattr(request.app.state.service,'harness_memory',None)
        if memory:
            from .eval_capture import redact
            result['harness_cache']=redact(await asyncio.to_thread(memory.snapshot,user_id))
        return result

    @app.get('/api/memory/inspection/users/{user_id}/sessions/{session_id}/prompts/{message_id}')
    async def inspector_prompt_memory(user_id:str,session_id:str,message_id:int,request:Request,response:Response,scope=Depends(inspector_scope)):
        if scope is not None and scope!=user_id:raise HTTPException(403,'This memory belongs to another user')
        response.headers['Cache-Control']='no-store'
        result=await gateway_for(request.app.state.service).acall('inspect_prompt_memory',user_id,session_id,message_id)
        from .subagent_inspection import inspect_calls
        result['subagent_calls']=await asyncio.to_thread(inspect_calls,request.app.state.service.db,user_id,session_id,message_id)
        from .system1_inspection import inspect_turn
        result['system1']=await asyncio.to_thread(inspect_turn,request.app.state.service.db,user_id,session_id,message_id)
        return result

    @app.get('/api/memory/inspection/users/{user_id}/sessions/{session_id}/prompts/{message_id}/subagents')
    async def inspector_subagent_calls(user_id:str,session_id:str,message_id:int,request:Request,response:Response,
        limit:int=Query(25,ge=1,le=100),offset:int=Query(0,ge=0,le=1000000),scope=Depends(inspector_scope)):
        if scope is not None and scope!=user_id:raise HTTPException(403,'This memory belongs to another user')
        response.headers['Cache-Control']='no-store'
        from .subagent_inspection import inspect_calls
        try:return await asyncio.to_thread(inspect_calls,request.app.state.service.db,user_id,session_id,message_id,limit=limit,offset=offset)
        except LookupError:raise HTTPException(404,'Prompt not found')

    # Eval reports can contain inputs from many users: owner access only.
    def eval_owner(request:Request):
        from .memory_inspector import InspectorAuth
        from .eval_dashboard import COOKIE
        if not InspectorAuth(config.RUNTIME).valid(request.cookies.get(COOKIE,'')):
            raise HTTPException(401,'Unlock owner access to view evaluations')

    @app.post('/api/evals/owner-session')
    async def unlock_evals(body:InspectorUnlock,request:Request,response:Response):
        from .memory_inspector import InspectorAuth
        from .eval_dashboard import COOKIE
        now=time.time()
        with db(request).connect() as c:
            if c.execute('SELECT count(*) FROM attempts WHERE bucket=? AND at>?',('eval-owner',now-300)).fetchone()[0]>=8:
                raise HTTPException(429,'Too many attempts. Try again later.')
            c.execute('INSERT INTO attempts VALUES(?,?)',('eval-owner',now))
        auth=InspectorAuth(config.RUNTIME);cookie=auth.unlock(body.token)
        if not cookie:raise HTTPException(401,'Owner access key is incorrect')
        response.set_cookie(COOKIE,cookie,secure=True,httponly=True,samesite='strict',max_age=auth.lifetime,path='/api/evals')
        return {'owner':True}

    @app.delete('/api/evals/owner-session')
    async def lock_evals(response:Response):
        from .eval_dashboard import COOKIE
        response.delete_cookie(COOKIE,path='/api/evals',secure=True,httponly=True,samesite='strict')
        return {'owner':False}

    @app.get('/api/evals/runs')
    def eval_runs(request:Request,_=Depends(eval_owner),q:str=Query('',max_length=200),
                  origin:str=Query('all',pattern='^(all|engineering|production_observation|offline_regression)$'),
                  status:str=Query('all',pattern='^(all|PASS|FAIL|ERROR|SKIP)$'),
                  offset:int=Query(0,ge=0,le=1000000),limit:int=Query(50,ge=1,le=100),user_id:str=Query('',max_length=128),
                  agent:str=Query('all',pattern='^(all|main|dining|travel|other)$')):
        from .eval_dashboard import list_runs
        actual={r['id']:r['username'] for r in db(request).rows('SELECT id,username FROM users')}
        return list_runs(q,origin,status,offset,limit,user_id,actual,agent,database=db(request))

    @app.get('/api/evals/users')
    def eval_users(request:Request,_=Depends(eval_owner)):
        from .eval_dashboard import user_options
        return user_options(db(request))

    @app.get('/api/evals/runs/{key}')
    def eval_detail(key:str,request:Request,_=Depends(eval_owner)):
        from .eval_dashboard import detail
        try:return detail(key,db(request))
        except LookupError:raise HTTPException(404,'Evaluation run not found') from None

    @app.get('/api/evals/offline')
    def eval_offline_status(request:Request,_=Depends(eval_owner)):
        from .eval_dashboard import offline_status
        return offline_status()

    @app.post('/api/evals/offline')
    def start_eval_offline(request:Request,_=Depends(eval_owner)):
        from .eval_dashboard import enable_offline
        try:return enable_offline()
        except ValueError as exc:raise HTTPException(409,str(exc)) from None

    @app.get('/api/evals/observer')
    def eval_observer(request:Request,_=Depends(eval_owner)):
        from .eval_dashboard import observer_status
        return observer_status()

    class EvalObserverSettings(BaseModel):
        enabled:bool
        judge:bool=True
        subagent_judge:bool=False

    @app.put('/api/evals/observer')
    def set_eval_observer(body:EvalObserverSettings,request:Request,_=Depends(eval_owner)):
        from .eval_dashboard import configure_observer
        try:return configure_observer(body.enabled,body.judge,body.subagent_judge)
        except ValueError as exc:raise HTTPException(409,str(exc)) from None

    @app.get('/api/memory/settings')
    async def get_memory_settings(request:Request,uid=Depends(user)):
        return gateway_for(request.app.state.service).call('settings',uid)

    @app.put('/api/memory/settings')
    async def set_memory_settings(body:MemorySettings,request:Request,uid=Depends(user)):
        from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
        try:ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError,ValueError):raise ValueError('Choose a valid timezone') from None
        saved=gateway_for(request.app.state.service).call('settings',uid,body.model_dump())
        return {**saved,'enabled':bool(saved['enabled'])}

    @app.get('/api/memory/ontology')
    async def memory_ontology(request:Request,scope=Depends(inspector_scope)):
        if scope is not None:raise HTTPException(403,'Owner access is required')
        return gateway_for(request.app.state.service).store.ontology()

    @app.delete('/api/memory/notes/{note_id}')
    async def forget_memory_note(note_id:str,request:Request,uid=Depends(user)):
        gateway_for(request.app.state.service).store.forget_note(uid,note_id)
        return {'forgotten':True}

    @app.exception_handler(MemoryUnavailable)
    async def memory_unavailable(request,exc):
        return JSONResponse(status_code=503,content={'detail':'Memory & Knowledge Service is temporarily unavailable. Please retry.'})

    @app.exception_handler(RequestValidationError)
    async def bad_request(request,exc):
        # Do not echo submitted passwords or private takeover values in validation errors.
        return Response('Please check the form fields.',status_code=422)

    @app.exception_handler(LookupError)
    async def missing(request, exc):
        return Response('Not found', status_code=404)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        from .public_errors import request_error
        return Response(request_error(exc), status_code=409)

    @app.exception_handler(Exception)
    async def unexpected(request,exc):
        import logging
        from .public_errors import REQUEST_FAILURE
        logging.getLogger(__name__).error('Request failed (%s)',type(exc).__name__)
        return Response(REQUEST_FAILURE,status_code=500)

    @app.get('/api/health')
    def health(request:Request):
        memory=getattr(request.app.state.service,'harness_memory',None)
        analyzer=getattr(request.app.state.service,'analyzer',None)
        return {'ok': True, 'application': 'aster1-personal-agent',
            'local_analysis_ready':bool(analyzer and analyzer.health()['ready']),
            'laya_analysis_ready':bool(analyzer and analyzer.health().get('laya',{}).get('ready')),
            'memory_cache_backend':memory.cache.backend if memory else 'unconfigured'}

    @app.post('/api/login')
    async def login(body: Login, request: Request, response: Response):
        database = db(request)
        username = body.username.strip().lower()
        bucket = token_hash(username)
        now = time.time()
        with database.connect() as conn:
            conn.execute("DELETE FROM attempts WHERE at<?", (now - 900,))
            total = conn.execute("SELECT COUNT(*) FROM attempts WHERE at>?", (now - 60,)).fetchone()[0]
            count = conn.execute("SELECT COUNT(*) FROM attempts WHERE bucket=? AND at>?", (bucket, now - 300)).fetchone()[0]
            if total >= 30 or count >= 8:
                raise HTTPException(429, 'Too many attempts. Try again later.')
            conn.execute("INSERT INTO attempts VALUES(?,?)", (bucket, now))
        row = database.one("SELECT * FROM users WHERE username=?", (username,))
        try:
            encoded = row['password'] if row else PASSWORDS.hash(secrets.token_urlsafe(20))
            valid = await asyncio.to_thread(PASSWORDS.verify, encoded, body.password)
        except VerificationError:
            valid = False
        if not valid or not row:
            raise HTTPException(401, 'Username or password is incorrect')
        raw = secrets.token_urlsafe(32)
        database.execute("INSERT INTO logins VALUES(?,?,?)", (token_hash(raw), row['id'], now + 12 * 3600))
        response.set_cookie('pa_session', raw, secure=True, httponly=True, samesite='strict', max_age=12 * 3600, path='/')
        return {'username': username, 'must_change': bool(row['must_change'])}

    @app.get('/api/me')
    def me(row=Depends(identity)):
        return {'username': row['username'], 'must_change': bool(row['must_change'])}

    @app.get('/api/browser/mode')
    async def browser_mode_selection(request:Request,uid=Depends(user)):
        return request.app.state.service.engine.browsers.mode_info(uid)

    @app.post('/api/browser/mode')
    async def select_browser_mode(body:BrowserModeSelection,request:Request,uid=Depends(user)):
        service=request.app.state.service
        async with service.user_lock(uid):
            return await service.engine.browsers.set_mode(uid,body.mode)

    @app.post('/api/password')
    async def password(body: PasswordChange, request: Request, response: Response, row=Depends(identity)):
        try:
            await asyncio.to_thread(PASSWORDS.verify, row['password'], body.current_password)
        except VerificationError:
            raise HTTPException(401, 'Current password is incorrect') from None
        if body.current_password == body.new_password:
            raise HTTPException(400, 'Choose a different password')
        encoded = await asyncio.to_thread(PASSWORDS.hash, body.new_password)
        raw = secrets.token_urlsafe(32)
        with db(request).connect() as conn:
            conn.execute("UPDATE users SET password=?,must_change=0 WHERE id=?", (encoded, row['id']))
            conn.execute("DELETE FROM logins WHERE user_id=?", (row['id'],))
            conn.execute("INSERT INTO logins VALUES(?,?,?)", (token_hash(raw), row['id'], time.time() + 12 * 3600))
        response.set_cookie('pa_session', raw, secure=True, httponly=True, samesite='strict', max_age=12 * 3600, path='/')
        return {'ok': True}

    @app.post('/api/logout')
    async def logout(request: Request, response: Response, row=Depends(identity)):
        active = request.app.state.service.active(row['id'])
        if active:
            await request.app.state.service.cancel(row['id'], active['id'])
        await request.app.state.service.engine.browsers.close_user(row['id'])
        db(request).execute("DELETE FROM logins WHERE token=?", (row['token'],))
        response.delete_cookie('pa_session', secure=True, httponly=True, samesite='strict', path='/')
        return {'ok': True}

    @app.get('/api/sessions')
    def sessions(request: Request, uid=Depends(user)):
        return db(request).rows("SELECT id,title,created FROM sessions WHERE user_id=? ORDER BY created DESC LIMIT 100", (uid,))

    @app.get('/api/catalog/records/{record_id}')
    def local_catalog_record(record_id:str,request:Request,uid=Depends(user)):
        from availability.local_catalog import LocalCatalog
        catalog=LocalCatalog(config.RUNTIME/'dining-travel-catalog.sqlite')
        row=catalog.get(record_id)
        if not row:raise HTTPException(404,'Local catalog record not found')
        return row

    @app.get('/api/catalog/coverage')
    def local_catalog_coverage(request:Request,uid=Depends(user)):
        from availability.local_catalog import LocalCatalog
        return LocalCatalog(config.RUNTIME/'dining-travel-catalog.sqlite').coverage()

    @app.get('/api/background')
    def background_status(request:Request,uid=Depends(user)):
        manager=getattr(request.app.state.service,'background',None)
        result=manager.snapshot(uid) if manager else {'watches':[],'notifications':[],'profile':None,'memory_job':None,'memory_review':None}
        gateway=getattr(request.app.state.service,'availability',None)
        result['monitors']=gateway.monitors(uid) if gateway else []
        return result

    @app.post('/api/background/monitors/{mid}/cancel')
    async def cancel_monitor(mid:str,request:Request,uid=Depends(user)):
        return await request.app.state.service.availability.cancel(mid,uid)

    @app.post('/api/background/memory')
    def queue_memory_review(request:Request,uid=Depends(user)):
        request.app.state.service.background.queue_memory(uid)
        return {'queued':True}

    @app.post('/api/background/watches/{wid}')
    async def activate_dining(wid:str,body:DiningDetails,request:Request,uid=Depends(user)):
        watch=db(request).one("SELECT session_id,criteria FROM dining_watches WHERE id=? AND user_id=? AND status='needs_details'",(wid,uid))
        if not watch:raise LookupError('Watch not found')
        criteria=json.loads(watch['criteria'])
        text=f"Check dining availability at {criteria['venue']} in {body.location} on {body.date} for {body.party_size}."
        result=await request.app.state.service.submit(uid,watch['session_id'],text)
        return {**result,'session_id':watch['session_id']}

    @app.post('/api/background/watches/{wid}/cancel')
    async def cancel_dining(wid:str,request:Request,uid=Depends(user)):
        if wid.startswith('av-'):return await request.app.state.service.availability.cancel_watch(wid,uid)
        request.app.state.service.background.cancel_watch(uid,wid)
        return {'cancelled':True}

    @app.post('/api/background/notifications/read')
    def read_all_notifications(request:Request,uid=Depends(user)):
        db(request).execute('UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL',(time.time(),uid))
        return {'read':True}

    @app.post('/api/background/notifications/{nid}/read')
    def read_notification(nid:int,request:Request,uid=Depends(user)):
        row=db(request).one('SELECT id FROM notifications WHERE id=? AND user_id=?',(nid,uid))
        if not row:raise HTTPException(404)
        db(request).execute('UPDATE notifications SET read_at=? WHERE id=? AND user_id=?',(time.time(),nid,uid))
        return {'read':True}

    @app.post('/api/sessions')
    async def new_session(request: Request, uid=Depends(user)):
        return {'id': await request.app.state.service.new_session(uid)}

    @app.get('/api/sessions/{sid}')
    def session(sid: str, request: Request, uid=Depends(user)):
        row = db(request).owned_session(uid, sid)
        messages=db(request).rows("SELECT id,role,content FROM messages WHERE session_id=? ORDER BY id", (sid,))
        attachments=db(request).rows('''SELECT a.*,ma.message_id FROM message_attachments ma
            JOIN artifacts a ON a.id=ma.artifact_id JOIN messages m ON m.id=ma.message_id
            WHERE m.session_id=? AND a.user_id=?''',(sid,uid))
        by_message={}
        for attachment in attachments:
            by_message.setdefault(attachment['message_id'],[]).append(attachment_view(attachment))
        from .nlu_schema import stored
        for item in messages:
            item['attachments']=by_message.get(item['id'],[])
            if item['role']=='user':item['analysis']=stored(db(request),uid,sid,item['id'])
        active = db(request).one("SELECT id,status,approval,approval_id FROM runs WHERE user_id=? AND session_id=? AND status IN ('running','resuming','approval','input')", (uid, sid))
        if active:
            active['after'] = db(request).one("SELECT COALESCE(MAX(id),0) AS cursor FROM events WHERE run_id=? AND kind IN ('approval','input')", (active['id'],))['cursor']
            if active['status']=='input' and active['approval']:
                pending=json.loads(active['approval'])
                active['input']=pending['action']
                active['browser_returned']=browser_panel_closed(db(request),active['id'])
                active['input_text']=input_text(pending['action'])
                event=db(request).one("SELECT payload FROM events WHERE run_id=? AND kind='input' ORDER BY id DESC LIMIT 1",(active['id'],))
                active['input_message_id']=json.loads(event['payload']).get('message_id') if event else None
            if active['status']=='approval' and active['approval']:
                active['approval_text']=approval_text(json.loads(active['approval']))
                event=db(request).one("SELECT payload FROM events WHERE run_id=? AND kind IN ('approval','input') ORDER BY id DESC LIMIT 1",(active['id'],))
                active['approval_message_id']=json.loads(event['payload']).get('message_id') if event else None
                if not active['approval_message_id']:
                    previous=next((m for m in reversed(messages) if m['role']=='assistant' and m['content'].startswith(('Approval required:\n','Approval needed\n'))),None)
                    if previous:active['approval_message_id']=previous['id']
        for item in messages:item['content']=display_message(item['role'],item['content'])
        browser_run=browser_preview_run(db(request),uid,sid)
        return {'session': row, 'messages': messages,
                'active_run': active,'browser_run':browser_run,
                'browser_returned':bool(browser_run and browser_panel_closed(db(request),browser_run))}

    @app.post('/api/runs')
    async def run(body: Turn, request: Request, uid=Depends(user)):
        return await request.app.state.service.submit(uid, body.session_id, body.text.strip(), pending_input_id=body.pending_input_id, attachment_ids=body.attachment_ids,analysis_mode=body.analysis_mode)

    @app.post('/api/sessions/{sid}/prompts/{mid}/rerun')
    async def rerun(sid:str,mid:int,body:Rerun,request:Request,uid=Depends(user)):
        return await request.app.state.service.rerun(uid,sid,mid,body.analysis_mode)

    @app.get('/api/nlu/status')
    def nlu_status(request:Request,uid=Depends(user)):
        return request.app.state.service.analyzer.health()

    @app.get('/api/runs/{rid}')
    def run_status(rid: str, request: Request, uid=Depends(user)):
        row = db(request).one("SELECT id,session_id,status,approval,approval_id,error FROM runs WHERE id=? AND user_id=?", (rid, uid))
        if not row:
            raise HTTPException(404)
        if row.get('error'):row['error']='This request could not be completed.'
        return row

    @app.post('/api/runs/{rid}/cancel')
    async def cancel(rid: str, request: Request, uid=Depends(user)):
        try:await request.app.state.service.cancel(uid, rid)
        except LookupError:raise HTTPException(404,'Run not found') from None
        except ValueError as exc:raise HTTPException(409,str(exc)) from None
        return {'ok': True}

    @app.get('/api/runs/{rid}/diagnostics')
    def browser_diagnostics(rid: str,request: Request,uid=Depends(user)):
        if not db(request).one('SELECT id FROM runs WHERE id=? AND user_id=?',(rid,uid)):raise HTTPException(404)
        return {'diagnostics':load_diagnostics(db(request),uid,run=rid,limit=10)}

    @app.get('/api/runs/{rid}/browser')
    def browser_view(rid: str,request: Request,uid=Depends(user)):
        if not db(request).one('SELECT id FROM runs WHERE id=? AND user_id=?',(rid,uid)):raise HTTPException(404)
        if db(request).one("SELECT id FROM events WHERE run_id=? AND kind='browser_context_retired' LIMIT 1",(rid,)):
            return {'available':False,'live':False,'can_take_control':False,'returned':True}
        host=request.app.state.service.engine.browsers
        result=host.view_info(uid,rid) if hasattr(host,'view_info') else {'available':False}
        result['returned']=browser_panel_closed(db(request),rid)
        if db(request).one("SELECT name FROM sqlite_master WHERE type='table' AND name='browser_use_tasks'"):
            task=db(request).one("SELECT t.result FROM browser_use_tasks t JOIN runs r ON r.id=t.run_id WHERE t.run_id=? AND t.user_id=? AND t.status='completed' AND r.status='completed' ORDER BY t.created DESC LIMIT 1",(rid,uid))
            if task:
                saved=json.loads(task['result'] or '{}')
                result['can_take_control']=bool(result.get('url') or saved.get('url'))
                if not result.get('url'):result.update(url=saved.get('url',''),title=saved.get('title',''))
        return result

    @app.post('/api/runs/{rid}/browser/take-control')
    async def take_browser_control(rid:str,request:Request,uid=Depends(user)):
        try:return await request.app.state.service.take_browser_control(uid,rid)
        except LookupError:raise HTTPException(404,'Browser task not found') from None
        except ValueError as exc:raise HTTPException(409,str(exc)) from None

    @app.post('/api/runs/{rid}/browser/return')
    async def return_to_chat(rid:str,body:InputReply,request:Request,uid=Depends(user)):
        try:return await request.app.state.service.return_to_chat(uid,rid,body.input_id)
        except LookupError:raise HTTPException(404,'Pending browser input not found') from None

    @app.get('/api/runs/{rid}/browser/frame')
    async def browser_frame(rid: str,request: Request,uid=Depends(user)):
        if not db(request).one('SELECT id FROM runs WHERE id=? AND user_id=?',(rid,uid)):raise HTTPException(404)
        if db(request).one("SELECT id FROM events WHERE run_id=? AND kind='browser_context_retired' LIMIT 1",(rid,)):return Response(status_code=204)
        host=request.app.state.service.engine.browsers
        frame=await host.preview(uid,rid) if hasattr(host,'preview') else None
        if not frame:return Response(status_code=204)
        return Response(frame,media_type='image/jpeg')

    @app.get('/api/runs/{rid}/browser/diagnostics')
    async def browser_diagnostics(rid:str,request:Request,input_id:str='',uid=Depends(user)):
        run=db(request).one('SELECT status FROM runs WHERE id=? AND user_id=?',(rid,uid))
        if not run:raise HTTPException(404)
        result={'frames':[],'live':False}
        if run['status']=='input':
            try:result=await request.app.state.service.engine.browsers.login_diagnostics(uid,rid,input_id)
            except LookupError:raise HTTPException(404,'Pending browser input not found') from None
            result['live']=True
        rows=db(request).rows("SELECT payload FROM events WHERE run_id=? AND kind='browser_network' ORDER BY id DESC LIMIT 100",(rid,))
        network=[json.loads(row['payload']) for row in reversed(rows)]
        if network:result['network']=network
        else:result.setdefault('network',[])
        failed=sorted({e['host'] for e in result['network'] if e['kind'] in {'failed','blocked'}})
        post_statuses=sorted({(e['host'],e['status']) for e in result['network'] if e['kind']=='response' and e['method']=='POST'})
        return {'network_summary':{'failed_hosts':failed,'post_statuses':[{'host':host,'status':status} for host,status in post_statuses]},**result}

    @app.websocket('/api/runs/{rid}/browser/control')
    async def browser_control(socket: WebSocket,rid: str,input_id: str='',width: int=1280,height: int=850):
        origin=socket.headers.get('origin','')
        if origin not in origins or urlsplit(origin).netloc!=socket.headers.get('host'):
            await socket.close(code=4403);return
        try:
            row=identity(socket)
            if row['must_change']:raise HTTPException(403)
            uid=row['id']
            if not db(socket).one('SELECT id FROM runs WHERE id=? AND user_id=?',(rid,uid)):raise LookupError()
            if not input_id or len(input_id)>128:raise LookupError()
            host=socket.app.state.service.engine.browsers
            host.pending_manual(uid,rid,input_id)
            from .browser_control import ViewportSize
            viewport=ViewportSize(width=width,height=height).model_dump()
        except (HTTPException,LookupError,ValueError):
            await socket.close(code=4403);return
        def authorized():
            try:
                current=identity(socket)
                return current['id']==uid and not current['must_change']
            except HTTPException:return False
        await socket.accept()
        from .browser_control import serve_control
        await serve_control(host,socket,uid,rid,input_id,authorized,viewport)

    @app.post('/api/runs/{rid}/input')
    async def input_reply(rid: str,body: InputReply,request: Request,uid=Depends(user)):
        if not db(request).one('SELECT id FROM runs WHERE id=? AND user_id=?',(rid,uid)):raise HTTPException(404)
        from .browser_dom import InspectionUnavailable
        try:return await request.app.state.service.respond_input(uid,rid,body.input_id,body.text,completed_in_browser=body.completed_in_browser)
        except InspectionUnavailable as exc:raise ValueError(str(exc)) from None

    @app.post('/api/runs/{rid}/takeover')
    async def manual_action(rid: str,body: ManualAction,request: Request,uid=Depends(user)):
        if not db(request).one('SELECT id FROM runs WHERE id=? AND user_id=?',(rid,uid)):raise HTTPException(404)
        host=request.app.state.service.engine.browsers
        if body.operation=='open':
            result=await host.open_takeover(uid,rid,body.input_id)
            db(request).event(rid,'browser_panel',{'input_id':body.input_id,'visible':True})
            return result
        from playwright.async_api import Error as BrowserError
        try:return await host.manual_action(uid,rid,body.input_id,body.operation,body.x,body.y,body.text,body.key)
        except BrowserError:raise ValueError('The website changed or disconnected. Inspect the browser before continuing.') from None

    @app.post('/api/runs/{rid}/approval')
    async def approve(rid: str, body: Approval, request: Request, uid=Depends(user)):
        row = db(request).one("SELECT session_id FROM runs WHERE id=? AND user_id=?", (rid, uid))
        if not row:
            raise HTTPException(404)
        return await request.app.state.service.resume(uid,rid,body.decision,body.approval_id)

    @app.get('/api/runs/{rid}/events')
    async def events(rid: str, request: Request, after: int = 0, uid=Depends(user)):
        row = db(request).one("SELECT * FROM runs WHERE id=? AND user_id=?", (rid, uid))
        if not row:
            raise HTTPException(404)
        cursor = max(after, int(request.headers.get('last-event-id', '0')))

        async def stream():
            nonlocal cursor
            while True:
                if await request.is_disconnected():
                    return
                login = db(request).one("SELECT token FROM logins WHERE token=? AND expires>?",
                                        (token_hash(request.cookies.get('pa_session', '')), time.time()))
                if not login:
                    return
                batch = db(request).rows("SELECT * FROM events WHERE run_id=? AND id>? ORDER BY id LIMIT 100", (rid, cursor))
                for event in batch:
                    cursor = event['id']
                    if event['kind'] not in {'token','progress','diagnostic','answer','artifact','approval','input','done','sources','trip_section','response_reset'}:continue
                    if event['kind']=='diagnostic':event['payload']=json.dumps({'text':'A website step needs attention.'})
                    elif event['kind'] in {'answer','token'}:
                        from .public_errors import customer_text
                        event['payload']=json.dumps(customer_text(json.loads(event['payload'])))
                    elif event['kind']=='trip_section':
                        from .public_errors import customer_text
                        section=json.loads(event['payload']);section['text']=customer_text(section['text'])
                        event['payload']=json.dumps(section)
                    yield f"id: {cursor}\nevent: {event['kind']}\ndata: {event['payload']}\n\n"
                state = db(request).one("SELECT status FROM runs WHERE id=?", (rid,))['status']
                if state not in {'running', 'resuming'} and len(batch) < 100:
                    return
                if not batch:
                    yield ': keepalive\n\n'
                await asyncio.sleep(0.25)
        return StreamingResponse(stream(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})

    @app.get('/api/memory')
    def memory(request: Request, uid=Depends(user)):
        return gateway_for(request.app.state.service).call('facts',uid,inspect=True)

    def memory_unlocked(request, uid):
        if request.app.state.service.active(uid):
            raise HTTPException(409, 'Stop the active run before changing memory')

    @app.delete('/api/memory/{fid}')
    def forget(fid: str, request: Request, uid=Depends(user)):
        memory_unlocked(request, uid)
        gateway_for(request.app.state.service).call('forget',uid,fid)
        return {'ok': True}

    @app.patch('/api/memory/{fid}')
    def correct(fid: str, body: MemoryCorrection, request: Request, uid=Depends(user)):
        memory_unlocked(request, uid)
        database = db(request)
        database.owned_session(uid, body.session_id)
        mid = database.message(uid, body.session_id, 'user', f'/correct {fid} {body.text}')
        return {'reply': request.app.state.service.command(uid, body.session_id, mid, f'/correct {fid} {body.text}')}

    @app.get('/api/artifacts/{aid}')
    def artifact(aid: str, request: Request, uid=Depends(user)):
        row = db(request).one("SELECT * FROM artifacts WHERE id=? AND user_id=?", (aid, uid))
        if not row or not Path(row['path']).is_file():
            raise HTTPException(404)
        return FileResponse(row['path'], media_type=row['media'], filename=row['filename'],
                            content_disposition_type='inline' if row['media'] in IMAGE_MEDIA else 'attachment')

    @app.get('/api/venue-photos/{venue_key}')
    def venue_photo(venue_key:str,request:Request,uid=Depends(user)):
        import re
        if not re.fullmatch(r'[a-f0-9]{64}',venue_key):raise HTTPException(404)
        row=request.app.state.service.availability.store.one('SELECT value FROM venue_metadata WHERE id=?',(venue_key,))
        value=json.loads(row['value']) if row else {};image_id=value.get('image_id','')
        if not isinstance(image_id,str) or not re.fullmatch(r'[a-f0-9]{64}',image_id):raise HTTPException(404)
        path=config.RUNTIME/'venue-photos'/image_id
        if not path.is_file():raise HTTPException(404)
        return FileResponse(path,media_type=value['media'])

    @app.post('/api/uploads')
    async def upload(request: Request, session_id: str, draft: bool = False, uid=Depends(user)):
        database = db(request)
        database.owned_session(uid, session_id)
        active=request.app.state.service.active(uid)
        if active and not (draft and active['session_id']==session_id and active['status'] in {'running','resuming'}):
            raise HTTPException(409, 'Files can join a running task in this chat; finish the current browser pause before uploading')
        raw = request.headers.get('x-filename','Document')
        from urllib.parse import unquote
        filename = Path(unquote(raw)).name.replace('\\','_')[:180]
        filename = ''.join(c for c in filename if c.isprintable()) or 'Document'
        aid, run_id = secrets.token_hex(16), secrets.token_hex(16)
        path = config.RUNTIME / 'artifacts' / uid / aid
        path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        total = 0
        try:
            with path.open('xb') as output:
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > 50_000_000:
                        raise HTTPException(413,'File exceeds the 50 MB limit')
                    output.write(chunk)
            if not total:
                raise HTTPException(400,'File is empty')
            media=image_media(path) or 'application/octet-stream'
            if media in IMAGE_MEDIA and total>20_000_000:
                raise HTTPException(413,'Images must be at most 20 MB for image questions')
            text=f'Uploaded file: {filename} (artifact ID {aid}). This file is available for this user; sharing it with a website requires approval.'
            with database.connect() as conn:
                conn.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'completed',?)",(run_id,uid,session_id,time.time()))
                conn.execute('INSERT INTO artifacts VALUES(?,?,?,?,?,?)',(aid,uid,run_id,str(path),filename,media))
                mid=None
                if not draft:
                    mid=conn.execute("INSERT INTO messages(session_id,role,content,created) VALUES(?,'user',?,?)",(session_id,text,time.time())).lastrowid
                    conn.execute('INSERT INTO message_attachments VALUES(?,?)',(mid,aid))
            return {**attachment_view({'id':aid,'filename':filename,'media':media}),'text':text,'message_id':mid}
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    app.mount('/static', StaticFiles(directory=config.ROOT / 'static'), name='static')

    @app.get('/')
    def index():
        return FileResponse(config.ROOT / 'static/index.html')

    @app.get('/evals')
    def eval_explorer():
        return FileResponse(config.ROOT / 'static/evals.html')

    @app.get('/memory')
    def memory_explorer():
        return FileResponse(config.ROOT / 'static/memory.html')

    return app


app = create_app()
