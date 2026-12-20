import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from langchain_core.messages import AIMessage,HumanMessage,ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from personal_agent.recovery import RecoveryLedger
from personal_agent.agent import Engine,ResearchDecision
from test_agent import ScriptedModel

@pytest.fixture
def scope(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('recovery',?,?,'running',0)",(uid,sid))
    return uid,sid,'recovery'


def test_identical_failed_call_is_not_executed_again(database,scope):
    ledger=RecoveryLedger(database,scope[2]);args={'queries':[{'domain':'flights','criteria':{'cabin':'business'}}]}
    assert ledger.before('delegate_travel',args) is None
    ledger.record('delegate_travel',args,ToolMessage(content=json.dumps({'results':[{'status':'error'}]}),tool_call_id='a'))
    assert ledger.before('delegate_travel',args)['status']=='recovery_stopped'
    assert 'delegate_travel' in ledger.state()
    assert ledger.before('delegate_dining',{}) is None
    assert RecoveryLedger(database,scope[2]).before('delegate_travel',args)['status']=='recovery_stopped'


def test_changed_guesses_do_not_reset_failure_budget(database,scope):
    ledger=RecoveryLedger(database,scope[2])
    ledger.record('delegate_travel',{'date':'one'},{'results':[{'status':'error'}]})
    ledger.record('delegate_dining',{}, {'status':'completed','venues':['A']})
    assert ledger.before('delegate_travel',{'date':'two'}) is None
    ledger.record('delegate_travel',{'date':'two'},{'results':[{'status':'error'}]})
    assert 'delegate_travel' in ledger.state()
    assert ledger.before('delegate_travel',{'date':'three'})['status']=='recovery_stopped'


def test_missing_input_and_uncertain_mutation_stop_without_retry(database,scope):
    ledger=RecoveryLedger(database,scope[2])
    ledger.record('delegate_travel',{}, {'results':[{'status':'needs_input','missing_fields':['return_date']}]})
    assert 'delegate_travel' not in ledger.state()
    ledger.record('delegate_travel',{'corrected':True},{'status':'needs_input','missing_fields':['return_date']})
    assert 'delegate_travel' in ledger.state()
    ledger.record('browser_task',{'task':'Submit booking'},ToolMessage(content='Timeout',status='error',tool_call_id='a'))
    assert 'browser_task' in ledger.state()


def test_new_evidence_allows_soft_gap_repair(database,scope):
    ledger=RecoveryLedger(database,scope[2]);gap={'status':'needs_research'}
    ledger.record('compose_trip',{'days':[]},gap)
    ledger.record('web_search',{}, {'sources':['https://example.com/attraction']})
    ledger.record('compose_trip',{'days':['day1']},gap)
    assert not ledger.state()
    ledger.record('compose_trip',{'days':['day2']},gap)
    assert 'compose_trip' in ledger.state()


async def test_real_harness_stops_failure_loop_and_keeps_other_tool_result(database,scope,monkeypatch):
    uid,sid,rid=scope;mid=database.message(uid,sid,'user','Check business flights to Dubai and dining')
    def call(cid,date):return AIMessage(content='',tool_calls=[{'name':'delegate_travel','id':cid,'type':'tool_call','args':{'queries':[{'domain':'flights','criteria':{'destination':'Dubai','departure_date':date,'cabin':'business'}}]}}])
    first=call('first','2026-12-10')
    first.tool_calls.append({'name':'delegate_dining','id':'dining','type':'tool_call','args':{'queries':[{'domain':'dining','criteria':{'location':'Dubai','date':'2026-12-10','party_size':2}}]}})
    model=ScriptedModel(responses=[first,call('repair','2026-12-11'),AIMessage(content='The travel service could not validate the check. No flight availability is confirmed.')])
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=ResearchDecision(requires_research=False,travel_availability=True,dining_availability=True))))
    engine=Engine(database,SimpleNamespace(),InMemorySaver(),'sk-test',model=model,research_model=router)
    async def delegated(user,run,queries,role,*args,**kwargs):
        if role=='travel':raise ValueError('Use the departure and return dates resolved from the user messages.')
        return {'results':[{'domain':'dining','criteria':queries[0]['criteria'],'status':'completed','available':True,'options':[{'name':'Checked venue'}]}]}
    engine.availability=SimpleNamespace(delegate=AsyncMock(side_effect=delegated))
    try:
        context={'session_id':sid,'current_user_message':{'id':mid,'content':'Check business flights to Dubai and dining'}}
        graph=engine.graph(uid,rid,context)
        result=await graph.ainvoke({'messages':[HumanMessage(content='Check flights')]},{'configurable':{'thread_id':rid},'recursion_limit':24},context=engine.invocation(uid,rid,context))
        assert engine.availability.delegate.await_count==3
        assert 'Checked venue' in '\n'.join(str(m.content) for messages in model.seen for m in messages)
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='bounded_recovery_stopped'",(rid,))
        assert any('Recovery stopped' in str(m.content) for m in model.seen[-1])
        assert 'No flight availability' in result['messages'][-1].content
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='bounded_recovery_skill'",(rid,)) # no eager skill injection
        first=next(m for m in model.seen[1] if getattr(m,'tool_call_id','')=='first')
        data=json.loads(first.content)
        assert data['results'][0]['domain']=='flights'
        assert 'resolved from the user' in data['results'][0]['message']
        assert 'bounded-recovery' in '\n'.join(str(m.content) for m in model.seen[-1])
    finally:await engine.client.close()


def test_new_user_information_resets_budget_but_restart_does_not(database,scope):
    first=RecoveryLedger(database,scope[2],message_id=1)
    first.record('delegate_travel',{'date':'one'},{'status':'error'})
    first.record('delegate_travel',{'date':'two'},{'status':'error'})
    assert 'delegate_travel' in RecoveryLedger(database,scope[2],message_id=1).state()
    assert not RecoveryLedger(database,scope[2],message_id=2).state()


def test_transient_read_failure_allows_only_one_identical_retry(database,scope):
    ledger=RecoveryLedger(database,scope[2]);args={'queries':['same known criteria']}
    timeout={'results':[{'status':'error','error':'TimeoutError'}]}
    ledger.record('delegate_travel',args,timeout)
    assert ledger.before('delegate_travel',args) is None
    ledger.record('delegate_travel',args,timeout)
    assert ledger.before('delegate_travel',args)['status']=='recovery_stopped'
