import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from pydantic import ValidationError
from personal_agent.knowledge.session_history import previous_session,SessionRecall,SessionReference
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.skill_runtime import load_skill


def sessions(db,user,question):
    previous=[]
    for name in ['oldest','middle','recent']:
        sid=db.new_session(user);db.message(user,sid,'user','Discuss '+name+' topic')
        previous.append(sid)
    current=db.new_session(user);db.message(user,current,'user','Current chat topic')
    mid=db.message(user,current,'user',question)
    return current,mid,previous


@pytest.mark.parametrize('question,offset',[
    ('last to last session ?',2),('last-to-last chat?',2),('second-last conversation?',2),
    ('the session before last?',2),('penultimate chat?',2),('two sessions ago?',2),
    ('What did I ask three chats ago?',3),('summarize the third-last conversation',3),
    ('What about previous session',1),('Can you recap my last chat?',1),
    ('what did I ask in the current session?',0),('what did I ask in this chat?',0),
])
def test_reference_family_selects_the_correct_chat(database,users,question,offset):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,question)
    result=previous_session(database,uid,current,mid)
    assert result['status']=='found' and result['offset']==offset
    assert result['session']['id']==(current if offset==0 else prior[-offset])
    assert all(m['id']<mid for m in result['messages'])


def test_missing_second_previous_does_not_substitute_the_immediate_previous(database,users):
    uid=users[0]['id'];old=database.new_session(uid);database.message(uid,old,'user','Only prior chat')
    current=database.new_session(uid);mid=database.message(uid,current,'user','last to last session ?')
    result=previous_session(database,uid,current,mid)
    assert result['status']=='unavailable' and result['offset']==2 and result['messages']==[]


def test_followup_before_that_uses_last_resolved_target(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'what about previous session')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('resolved-recall',?,?,'completed',0)",(uid,current))
    database.event('resolved-recall','session_recalled',{'status':'found','session_id':prior[-1],'request_message_id':mid,'offset':1})
    followup=database.message(uid,current,'user','and before that?')
    result=previous_session(database,uid,current,followup)
    assert result['offset']==2 and result['session']['id']==prior[-2]
    database.execute("INSERT INTO context_exclusions VALUES(?,'Withdrawn request')",(mid,))
    assert previous_session(database,uid,current,followup)['status']=='needs_clarification'


async def test_semantic_paraphrase_uses_skill_and_only_bounded_reference_output(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'Could you remind me about the conversation that came before the one we just reviewed?')
    classifier=AsyncMock(return_value=SessionReference(mode='relative',offset=2))
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classifier))
    kernel=KnowledgeService(database,selector_model=model)
    result=await kernel.acall('session_recall',uid,(current,mid))
    assert result['session']['id']==prior[-2]
    messages=classifier.call_args.args[0]
    assert 'Session recall' in messages[0].content
    assert 'current_request' in json.loads(messages[1].content)
    assert 'chat, session and conversation' in load_skill('session-recall')


async def test_semantic_topic_lookup_uses_only_owned_visible_history(database,users):
    uid,other=[u['id'] for u in users[:2]]
    current,mid,prior=sessions(database,uid,'Can you recap the conversation where we discussed middle topic?')
    foreign=database.new_session(other);database.message(other,foreign,'user','middle topic private foreign')
    classifier=AsyncMock(return_value=SessionReference(mode='topic',topic='middle topic'))
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classifier))
    result=await SessionRecall(database,model).resolve(uid,current,mid)
    assert result['session']['id']==prior[1]
    database.execute('UPDATE sessions SET context_floor=999999 WHERE id=?',(prior[1],))
    assert (await SessionRecall(database,model).resolve(uid,current,mid))['status']=='unavailable'


async def test_classifier_failure_or_ambiguous_reference_never_guesses_current_chat(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'What happened in the conversation from that time?')
    classifier=AsyncMock(side_effect=TimeoutError())
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classifier))
    result=await SessionRecall(database,model).resolve(uid,current,mid)
    assert result['status']=='needs_clarification' and result['messages']==[]
    with pytest.raises(ValidationError):SessionReference(mode='relative',offset=2,user_id='foreign')
    with pytest.raises(ValidationError):SessionReference(mode='relative',offset=50)


async def test_generic_software_session_question_can_be_classified_as_unrelated(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'What does an HTTP session mean?')
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=AsyncMock(return_value=SessionReference(mode='none'))))
    assert await SessionRecall(database,model).resolve(uid,current,mid) is None


async def test_clear_during_classifier_await_rejects_stale_request(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'What happened in the conversation from that time?')
    async def classify(*args,**kw):
        database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(mid,current))
        return SessionReference(mode='relative',offset=1)
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classify))
    with pytest.raises(LookupError):await SessionRecall(database,model).resolve(uid,current,mid)


async def test_relative_fast_path_needs_no_model_call(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'last to last session ?')
    classify=AsyncMock(side_effect=AssertionError('Fast ordinal lookup does not need an LLM'))
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classify))
    assert (await SessionRecall(database,model).resolve(uid,current,mid))['session']['id']==prior[-2]
    classify.assert_not_awaited()


async def test_new_followup_wording_can_use_semantic_resolution_in_active_recall(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'what about previous session')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('active-recall',?,?,'completed',0)",(uid,current))
    database.event('active-recall','session_recalled',{'status':'found','session_id':prior[-1],'request_message_id':mid})
    followup=database.message(uid,current,'user','And the one preceding it?')
    classify=AsyncMock(return_value=SessionReference(mode='relative',offset=2))
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classify))
    result=await SessionRecall(database,model).resolve(uid,current,followup)
    assert result['session']['id']==prior[-2]
    classify.assert_awaited_once()


def test_unrelated_intervening_task_expires_relative_recall_focus(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'what about previous session')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('old-recall',?,?,'completed',0)",(uid,current))
    database.event('old-recall','session_recalled',{'status':'found','session_id':prior[-1],'request_message_id':mid})
    database.message(uid,current,'user','Plan a trip to Aruba')
    followup=database.message(uid,current,'user','and before that?')
    assert previous_session(database,uid,current,followup)['status']=='needs_clarification'


async def test_unrelated_short_followup_without_active_recall_does_not_call_classifier(database,users):
    uid=users[0]['id'];current,mid,prior=sessions(database,uid,'What about Aruba?')
    classify=AsyncMock(side_effect=AssertionError('No active history focus'))
    model=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=classify))
    assert await SessionRecall(database,model).resolve(uid,current,mid) is None
    classify.assert_not_awaited()
