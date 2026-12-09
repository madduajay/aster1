import asyncio
import json
import sqlite3
from pathlib import Path
import pytest
from personal_agent import config
from personal_agent.db import Database
from aster_eval.observe import Observer
from aster_eval.evaluators.registry import Definition


def source(tmp_path,monkeypatch):
    monkeypatch.setattr(config,'RUNTIME',tmp_path)
    db=Database(tmp_path/'application.sqlite')
    db.execute("INSERT INTO users(id,username,password,must_change) VALUES('u','test','unused',0)")
    return db,db.new_session('u')


async def test_observes_new_completed_exchanges_once_without_rerunning(tmp_path,monkeypatch):
    db,sid=source(tmp_path,monkeypatch)
    old=db.message('u',sid,'user','Old prompt');db.message('u',sid,'assistant','Old answer')
    observer=Observer(tmp_path)
    mid=db.message('u',sid,'user','New prompt');db.message('u',sid,'assistant','New answer')
    before=db.rows('SELECT * FROM messages')
    await observer.tick();await observer.tick()
    reports=list((tmp_path/'eval-observations').glob('*/report.json'));assert len(reports)==1
    record=json.loads(reports[0].read_text())['runs'][0]
    assert record['prompts']==['New prompt'] and record['responses']==['New answer']
    assert record['metadata']['origin']=='production_observation'
    assert next(e for e in record['evaluations'] if e['evaluator_id']=='context')['status']=='SKIP'
    assert next(e for e in record['evaluations'] if e['evaluator_id']=='relevance')['status']=='SKIP'
    from aster_eval.evaluators.trajectory_judges import RUBRICS
    assert set(RUBRICS).issubset({e['evaluator_id'] for e in record['evaluations']})
    assert db.rows('SELECT * FROM messages')==before


async def test_slow_judge_does_not_lock_or_delay_main_database(tmp_path,monkeypatch):
    db,sid=source(tmp_path,monkeypatch);observer=Observer(tmp_path)
    entered=asyncio.Event();release=asyncio.Event()
    async def slow(s,r):entered.set();await release.wait();return {'status':'PASS','reason':'Controlled test judge'}
    observer.registry.entries['relevance']=Definition('relevance',slow,('responses',),group='reference_free')
    db.message('u',sid,'user','First');db.message('u',sid,'assistant','Response already delivered')
    task=asyncio.create_task(observer.tick());await asyncio.wait_for(entered.wait(),2)
    # Aster's source remains writable while the independent judge is suspended.
    db.message('u',sid,'user','Second prompt');db.message('u',sid,'assistant','Second response')
    assert not task.done()
    release.set();await task
    await observer.tick()
    assert len(list((tmp_path/'eval-observations').glob('*/report.json')))==2


async def test_actual_context_and_tools_are_read_from_capture(tmp_path,monkeypatch):
    from personal_agent.eval_capture import capture_context,capture_event,_workers
    db,sid=source(tmp_path,monkeypatch);observer=Observer(tmp_path)
    (tmp_path/'eval-observer-config.json').write_text('{"enabled":true}')
    mid=db.message('u',sid,'user','My name?')
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('r','u',?,'completed',1)",(sid,))
    db.event('r','request_message',{'message_id':mid});db.event('r','answer','Avery')
    capture_context('u',sid,'r',mid,{'profile':'','notes':[],'graph':[],'token_count':50})
    capture_event('u','r','trace_begin',{})
    capture_event('u','r','tool_start',{'name':'current_time','arguments':{},'call_id':'one'})
    capture_event('u','r','tool_end',{'call_id':'one','result':'time','status':'completed'})
    capture_event('u','r','trace_end',{'status':'completed'})
    _workers[tmp_path].queue.join();await observer.tick()
    record=json.loads(next((tmp_path/'eval-observations').glob('*/report.json')).read_text())['runs'][0]
    assert record['contexts'][0]['shared_memory']['token_count']==50
    assert record['tools'][0]['name']=='current_time' and record['tools'][0]['status']=='completed'
    assert record['metadata']['tool_trace_complete'] is True
    assert next(e for e in record['evaluations'] if e['evaluator_id']=='context')['status']=='PASS'


async def test_dream_job_reports_real_persisted_outcomes_without_running_dreaming(tmp_path,monkeypatch):
    import time
    from personal_agent.eval_capture import dream_snapshot,_workers
    db,sid=source(tmp_path,monkeypatch);observer=Observer(tmp_path)
    (tmp_path/'eval-observer-config.json').write_text('{"enabled":true}')
    job='synthetic-dream-record'
    db.execute("INSERT INTO memory_dream_runs VALUES(?,?,'D1','completed',0,0,0,?,?,NULL,1)",(job,'u',time.time(),time.time()))
    dream_snapshot(db,'u','D1',job,'before');dream_snapshot(db,'u','D1',job,'after')
    _workers[tmp_path].queue.join();await observer.tick();await observer.tick()
    reports=list((tmp_path/'eval-observations').glob('dream-*/report.json'));assert len(reports)==1
    record=json.loads(reports[0].read_text())['runs'][0]
    assert record['metadata']['dream_stage']=='D1'
    assert len(record['state']['snapshots'])==2
    assert record['evaluations'][0]['status']=='PASS'
    assert record['state']['proposals']==[]
