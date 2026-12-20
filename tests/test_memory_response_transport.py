"""Complete replies must cross the JSON memory boundary, including empty sets."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from personal_agent import config
from personal_agent.agent import Engine
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.memory_client import MemoryGateway
from personal_agent.service import Service
from conftest import SummaryModel
from test_agent import ScriptedBrowser,ScriptedModel,wait_service


def wire_transport(server,requests):
    def dispatch(request):
        requests.append((request.url.path,json.loads(request.content)))
        response=server.request(request.method,str(request.url),headers=dict(request.headers),content=request.content)
        return httpx.Response(response.status_code,headers=dict(response.headers),content=response.content)
    return httpx.MockTransport(dispatch)


@pytest.mark.parametrize('with_memory',[False,True])
async def test_full_answer_finishes_through_remote_memory_json_api(database,users,tmp_path,with_memory):
    uid=users[0]['id'];sid=database.new_session(uid);fid=None
    if with_memory:
        text='I prefer white clothing.'
        source=database.message(uid,sid,'user',text)
        fid,_=database.put_fact(uid,text,source,'preference.color',evidence=text)
    backend=KnowledgeService(database,model=SummaryModel())
    if with_memory:
        from test_active_context import Router
        backend.active_context.model=Router(lambda r:{'context_ref':None,'topic':'Preferences','scope':'topic','scope_kind':'topic',
            'label':'Preferences','intent':'Recall saved preferences','attributes':[],
            'memory_needs':['clothing color preferences'],'source_message_ids':[r['current_message']['id']],
            'standalone':True,'confidence':1.0,'reason':'Recall the saved preferences.'})
    requests=[]
    with TestClient(create_app(backend),base_url='https://memory.test') as server:
        async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'reply.sqlite')) as saver:
            engine=Engine(database,ScriptedBrowser(),saver,'sk-test',model=ScriptedModel(responses=[AIMessage(content='Your saved preference is available.' if with_memory else 'Hello there.')]))
            service=Service(database,engine,memory_url='https://memory.test')
            service.memory_gateway.transport=wire_transport(server,requests)
            run=(await service.submit(uid,sid,'What is my saved preference?' if with_memory else 'Hello there'))['run_id']
            await wait_service(service,run)
            row=database.one('SELECT status,error FROM runs WHERE id=?',(run,))
            assert row=={'status':'completed','error':None}
            answers=database.rows("SELECT id,content FROM messages WHERE session_id=? AND role='assistant'",(sid,))
            assert len(answers)==1 and 'couldn’t complete' not in answers[0]['content']
            payload=next(body for path,body in requests if path=='/v1/store.record_response')
            assert isinstance(payload['args'][1],list)
            assert payload['args'][1]==(['fact:'+str(fid)] if with_memory else [])
            if with_memory:
                assert database.one('SELECT message_id FROM memory_response_notes WHERE message_id=? AND note_id=?',(answers[0]['id'],'fact:'+str(fid)))
                assert database.one('SELECT message_id FROM message_facts WHERE message_id=? AND fact_id=?',(answers[0]['id'],fid))
            assert database.one("SELECT id FROM events WHERE run_id=? AND kind='answer'",(run,))
            # A real harness run records its original handoff even with judging
            # disabled, including provenance crossing the remote JSON boundary.
            from personal_agent.eval_capture import _workers
            from personal_agent.knowledge.session_inspection import prompt_memory
            _workers[config.RUNTIME].queue.join()
            mid=database.one("SELECT json_extract(payload,'$.message_id') mid FROM events WHERE run_id=? AND kind='request_message'",(run,))['mid']
            snapshots=prompt_memory(database,uid,sid,mid)['snapshots']
            evidence=next(s for s in snapshots if s['delivery']=='system1_middleware')
            assert evidence['complete'] and evidence['supplied_to_harness']
            if with_memory:assert evidence['resolved_context']['durable_context_id']
            else:
                assert evidence['resolved_context']['context_label']=='SF'+str(mid)
                assert evidence['resolved_context']['failure']=='model_unavailable'
            assert evidence['cache']['cache_hit'] is False and evidence['cache']['cache_key']
            assert evidence['cache']['expires_at']-evidence['cache']['created_at']==360
            assert bool(evidence['shared_memory']['notes'])==with_memory
            await engine.client.close()


@pytest.mark.parametrize('asynchronous',[False,True])
async def test_iterable_response_references_round_trip_over_wire(database,users,asynchronous):
    uid=users[0]['id'];sid=database.new_session(uid)
    mid=database.message(uid,sid,'assistant','A retained answer.')
    backend=KnowledgeService(database);requests=[]
    with TestClient(create_app(backend),base_url='https://memory.test') as server:
        gateway=MemoryGateway(url='https://memory.test',transport=wire_transport(server,requests))
        if asynchronous:await gateway.acall('store.record_response',uid,mid,set())
        else:gateway.store.record_response(uid,mid,set())
        assert requests[0][1]['args']==[mid,[]]
