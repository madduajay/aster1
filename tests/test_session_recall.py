import json
import pytest
from fastapi.testclient import TestClient
from personal_agent.knowledge.session_history import previous_session
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.app import create_app
from personal_agent.knowledge.security import MemorySecurity
from personal_agent import config


def history(db,user,question='what did i do in my last  session ?'):
    previous=db.new_session(user)
    first=db.message(user,previous,'user','my name is tiger')
    db.message(user,previous,'assistant','Your name is tiger.')
    current=db.new_session(user)
    db.message(user,current,'user','This is the current chat, about Paris.')
    request=db.message(user,current,'user',question)
    return previous,current,request,first


@pytest.mark.parametrize('question',['what did i do in my last  session ?','what did I do in my last conversation?','Summarize my previous chat','recap the prior conversation'])
def test_previous_chat_excludes_current_turns(database,users,question):
    uid=users[0]['id'];old,current,request,first=history(database,uid,question)
    result=previous_session(database,uid,current,request)
    assert result['session']['id']==old and result['scope']=='previous_session'
    assert [m['content'] for m in result['messages']]==['my name is tiger','Your name is tiger.']
    assert not result['partial']


@pytest.mark.parametrize('question',['book a hotel from my last session','what is my name?'])
def test_ordinary_requests_do_not_inject_other_chats(database,users,question):
    uid=users[0]['id'];old,current,request,first=history(database,uid,question)
    assert previous_session(database,uid,current,request) is None


def test_no_previous_chat_never_substitutes_current_or_another_user(database,users):
    uid,other=[u['id'] for u in users[:2]]
    foreign=database.new_session(other);database.message(other,foreign,'user','Private other-user information')
    current=database.new_session(uid);request=database.message(uid,current,'user','what happened in my last session?')
    result=previous_session(database,uid,current,request)
    assert result['status']=='unavailable' and result['messages']==[]
    with pytest.raises(LookupError):previous_session(database,other,current,request)


def test_cleared_last_chat_does_not_fall_back_to_older_history(database,users):
    uid=users[0]['id'];older=database.new_session(uid);database.message(uid,older,'user','Older unrelated chat')
    old,current,request,first=history(database,uid)
    database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(first+1,old))
    result=previous_session(database,uid,current,request)
    assert result['status']=='unavailable' and result['messages']==[]


def test_exclusions_global_consent_floor_and_future_messages(database,users):
    uid=users[0]['id'];old,current,request,first=history(database,uid)
    database.execute("INSERT INTO context_exclusions VALUES(?,'Excluded history')",(first+1,))
    result=previous_session(database,uid,current,request)
    assert [m['id'] for m in result['messages']]==[first]
    database.message(uid,old,'user','This happened after the recall request')
    assert [m['id'] for m in previous_session(database,uid,current,request)['messages']]==[first]
    database.execute('UPDATE users SET memory_opt_in_after=? WHERE id=?',(first+1,uid))
    assert previous_session(database,uid,current,request)['status']=='unavailable'


def test_history_is_bounded_and_partial_is_disclosed(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    for i in range(90):database.message(uid,old,'user','User historical message '+str(i))
    current=database.new_session(uid);request=database.message(uid,current,'user','Recap my last chat')
    result=previous_session(database,uid,current,request)
    assert len(result['messages'])==80 and result['partial']


def test_authenticated_service_contract(database,users):
    uid=users[0]['id'];old,current,request,first=history(database,uid)
    kernel=KnowledgeService(database);security=MemorySecurity(config.RUNTIME)
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        url='/v1/session_recall';body={'args':[current,request]}
        assert client.post(url,json=body).status_code==403
        assert client.post(url,headers=security.headers(uid,'travel'),json=body).status_code==403
        assert client.post(url,headers=security.headers(users[1]['id']),json=body).status_code==404
        response=client.post(url,headers=security.headers(uid),json=body)
        assert response.status_code==200 and response.json()['session']['id']==old


@pytest.mark.parametrize('question,offset',[('what did i do in my last session?',1),('last to last session ?',2)])
async def test_service_supplies_previous_chat_to_real_graph_without_action_tools(database,users,tmp_path,question,offset):
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from personal_agent.agent import Engine
    from personal_agent.service import Service
    from personal_agent.memory import Memory
    from conftest import SummaryModel
    from test_agent import ScriptedModel,ScriptedBrowser,wait_service
    uid=users[0]['id'];older=database.new_session(uid)
    database.message(uid,older,'user','Earlier chat topic')
    old=database.new_session(uid)
    database.message(uid,old,'user','my name is tiger')
    database.message(uid,old,'assistant','Your name is tiger.')
    current=database.new_session(uid)
    model=ScriptedModel(responses=[AIMessage(content='In your previous chat, you told me your name is tiger.')])
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'recall-checkpoints.sqlite')) as saver:
        engine=Engine(database,ScriptedBrowser(),saver,'sk-controlled',model=model)
        service=Service(database,engine);service.memory=Memory(database,SummaryModel())
        try:
            run=(await service.submit(uid,current,question))['run_id']
            await wait_service(service,run)
            assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
            payload=next(m.content for m in model.seen[0] if m.type=='human' and 'supplied context' in m.content)
            context=json.loads(payload.split('\n',1)[1])
            assert context['session_recall']['session']['id']==(old if offset==1 else older)
            assert context['session_recall']['offset']==offset
            assert context['session_recall']['messages'][0]['content']==('my name is tiger' if offset==1 else 'Earlier chat topic')
            assert database.one("SELECT id FROM events WHERE run_id=? AND kind='session_recall_skill'",(run,))
            assert not model.offered
            assert database.one("SELECT id FROM events WHERE run_id=? AND kind='session_recalled'",(run,))
            assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_intent'",(run,))
        finally:
            await service.close();await engine.client.close()


async def test_followup_clears_previous_recap_mode(database,users):
    from personal_agent.service import Service
    from types import SimpleNamespace
    from personal_agent.memory_client import MemoryGateway
    uid=users[0]['id'];old,current,request,first=history(database,uid)
    service=Service.__new__(Service);service.db=database;service.memory_gateway=MemoryGateway(database,url='')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('recall-followup',?,?,'running',0)",(uid,current))
    context={'current_user_message':{'id':request,'content':'what did i do in my last session?'}}
    await service.attach_session_recall(uid,current,'recall-followup',context)
    assert context['session_recall']['session']['id']==old
    mid=database.message(uid,current,'user','Find hotels in Paris')
    context['current_user_message']={'id':mid,'content':'Find hotels in Paris'}
    await service.attach_session_recall(uid,current,'recall-followup',context)
    assert 'session_recall' not in context


def test_combined_new_action_is_not_forced_into_read_only_recap(database,users):
    uid=users[0]['id'];old,current,request,first=history(database,uid,'what did I do in my last session, and can you book a hotel?')
    assert previous_session(database,uid,current,request)['read_only'] is False
