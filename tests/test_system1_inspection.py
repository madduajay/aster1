"""Read-only execution projections; runtime never consumes this audit."""
import json
import pytest
from langchain_core.messages import HumanMessage
from personal_agent.harness_turns import record_graph_handoff,record_model_handoff
from personal_agent.system1_inspection import inspect_turn
from test_system1_history import completed_turn
from test_system1_gatekeeper import context_for,new_run
from test_memory_inspector import client_for,unlock
from conftest import authenticate


async def test_checkpoint_audit_is_inspectable_without_memory_refresh(database,users,monkeypatch):
    user=users[0]['id'];sid=database.new_session(user)
    context,run,caller,response=await completed_turn(database,user,sid,monkeypatch)
    mid=context['current_user_message']['id']
    tables=['messages','events','memory_l0','memory_context_cache']
    before={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in tables}
    data=inspect_turn(database,user,sid,mid)
    assert data['record']['response']['message_id']==response
    assert data['main_status']=='middleware_completed_without_model'
    assert len(data['record']['tool_calls'][0]['result']['records'][0]['description'])==45001
    assert 'No separate' in data['stores']['journal']
    assert before=={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in tables}


async def test_visibility_owner_and_source_edits_hide_execution_evidence(database,users,monkeypatch):
    user=users[0]['id'];sid=database.new_session(user)
    context,run,caller,response=await completed_turn(database,user,sid,monkeypatch)
    mid=context['current_user_message']['id']
    with pytest.raises(LookupError):inspect_turn(database,users[1]['id'],sid,mid)
    database.execute('UPDATE messages SET content=? WHERE id=?',('Revised source',mid))
    hidden=inspect_turn(database,user,sid,mid)
    assert hidden['record'] is None and hidden['main_status']=='not_available'
    database.execute("INSERT INTO context_exclusions VALUES(?,'withdrawn')",(mid,))
    with pytest.raises(LookupError):inspect_turn(database,user,sid,mid)


async def test_prompt_endpoint_exposes_execution_without_observer_capture(database,users,credentials,monkeypatch):
    user,other=[u['id'] for u in users[:2]];sid=database.new_session(user)
    context,run,caller,response=await completed_turn(database,user,sid,monkeypatch)
    mid=context['current_user_message']['id'];url=f'/api/memory/inspection/users/{user}/sessions/{sid}/prompts/{mid}'
    with client_for(database) as client:
        assert client.get(url).status_code==401
        authenticate(client,credentials)
        result=client.get(url)
        assert result.status_code==200 and result.headers['cache-control']=='no-store'
        assert result.json()['system1']['record']['response']['message_id']==response
        assert client.get(url.replace(user,other,1)).status_code==403
        unlock(client)
        assert client.get(url).json()['system1']['record']['source_message_id']==mid


def test_no_history_is_fabricated_for_older_prompts(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Older prompt')
    data=inspect_turn(database,user,sid,mid)
    assert data['record'] is None and data['handoffs']==[]


def test_model_audit_ignores_malformed_json(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    context=context_for(database,user,sid,'Explain',topic='General',intent='explain');run=new_run(database,user,sid)
    record_model_handoff(database,user,run,context,[HumanMessage(content='[{"harness_turns":[]}]'),HumanMessage(content='{"harness_turns":"bad"}')])
    assert not database.rows("SELECT id FROM events WHERE kind='system1_model_handoff'")
