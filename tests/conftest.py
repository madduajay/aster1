import json
import secrets
import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from personal_agent import config
from personal_agent.app import create_app
from personal_agent.db import Database


@pytest.fixture
def fake_tensor_runtime(monkeypatch):
    """Schema-adapter unit tests use fake models, not native tensor inference.

    Avoid loading a second macOS OpenMP runtime alongside the FAISS tests.
    Real model inference and all production imports remain unchanged.
    """
    monkeypatch.setitem(sys.modules,'torch',SimpleNamespace(inference_mode=nullcontext))


@pytest.fixture(autouse=True)
def scripted_analysis_dependency(monkeypatch):
    """Injected planner fakes provide a separate structured analysis stream."""
    from test_agent import ScriptedModel
    from personal_agent.service import Service
    service_init=Service.__init__
    def initialize_service(service,db,engine,*args,**kwargs):
        service_init(service,db,engine,*args,**kwargs)
        if isinstance(getattr(engine,'model',None),ScriptedModel):
            # Old research/preview router doubles are not turn classifiers.
            # Keep those separate and give analysis its own explicit stream.
            service.analyzer.llm=engine.model
    monkeypatch.setattr(Service,'__init__',initialize_service)


@pytest.fixture(autouse=True)
def no_external_venue_photo_requests(monkeypatch):
    async def unavailable(*args,**kwargs):raise ConnectionError('Unit tests do not fetch public venue pages')
    monkeypatch.setattr('availability.media.fetch',unavailable)


@pytest.fixture(scope='session')
def seeded_database(tmp_path_factory):
    """Seed real password hashes once; create independent databases per test."""
    root=tmp_path_factory.mktemp('seeded-database')
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config,'RUNTIME',root)
        database=Database(root/'seed.sqlite')
        database.seed()
    return database.rows('SELECT username,password FROM users'),(root/'initial-accounts.txt').read_text()


@pytest.fixture
def database(tmp_path, monkeypatch, seeded_database):
    monkeypatch.setattr(config, 'RUNTIME', tmp_path)
    users,credentials=seeded_database
    database = Database(tmp_path/'app.sqlite')
    # Keep user-scoped caches isolated even when two fixtures use Redis.
    with database.connect() as conn:
        for row in users:
            conn.execute('INSERT INTO users(id,username,password) VALUES(?,?,?)',
                (secrets.token_hex(16),row['username'],row['password']))
    account_file=tmp_path/'initial-accounts.txt'
    account_file.write_text(credentials)
    account_file.chmod(0o600)
    return database


@pytest.fixture
def users(database):
    return database.rows('SELECT * FROM users ORDER BY username')


@pytest.fixture
def credentials(database):
    return dict(line.split() for line in (config.RUNTIME / 'initial-accounts.txt').read_text().splitlines())


class StubBrowsers:
    async def close_user(self, user):
        pass


class StubService:
    def __init__(self, db):
        self.db = db
        self.engine = SimpleNamespace(browsers=StubBrowsers())

    async def new_session(self, user):
        return self.db.new_session(user)

    def active(self, user):
        return None

    async def cancel(self, user, run):
        if not self.db.one('SELECT id FROM runs WHERE id=? AND user_id=?', (run, user)):
            raise LookupError('Run not found')


@pytest.fixture
def client(database):
    with TestClient(create_app(database, StubService(database)), base_url=config.ORIGIN,
                    headers={'origin': config.ORIGIN}) as client:
        yield client


def authenticate(client, credentials, username='user01'):
    response = client.post('/api/login', json={'username': username, 'password': credentials[username]})
    assert response.status_code == 200
    response = client.post('/api/password', json={'current_password': credentials[username],
                                                 'new_password': 'test-password-for-' + username})
    assert response.status_code == 200


class SummaryModel:
    def __init__(self, result=None, fail=False):
        self.result, self.fail, self.inputs = result, fail, []

    def with_structured_output(self, *args, **kwargs):
        return self

    async def ainvoke(self, messages):
        from personal_agent.memory import Digest
        self.inputs.append(json.loads(messages[-1].content))
        if self.fail:
            raise RuntimeError('Controlled failure')
        if self.result:
            return self.result
        return Digest(summary='Remembered session summary: ' + self.inputs[-1]['messages'][-1]['content'][:500])

@pytest.fixture(autouse=True)
def native_catalog_transport_for_unit_tests(monkeypatch):
    """Keep existing provider fakes behind the real framework MCP conversion."""
    import availability.discovery as discovery
    import availability.native_mcp as native
    from langgraph.runtime import get_runtime
    from mcp.types import CallToolResult,TextContent
    original_call=discovery.call_unified;convert=native.convert_mcp_tool_to_langchain_tool
    def adapted(session,tool,**kwargs):
        if discovery.call_unified is original_call:return convert(session,tool,**kwargs)
        class Session:
            async def call_tool(self,name,arguments,**options):
                user=get_runtime().context.user_id
                result=await discovery.call_unified(config.RUNTIME,user,name,arguments)
                return CallToolResult(content=[TextContent(type='text',text=json.dumps(result))],structuredContent=result)
        return convert(Session(),tool,**kwargs)
    monkeypatch.setattr(native,'convert_mcp_tool_to_langchain_tool',adapted)
