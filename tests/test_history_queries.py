from datetime import datetime,date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo
import pytest
from personal_agent import config
from personal_agent.knowledge.session_history import SessionRecall,SessionReference,previous_session
from personal_agent.knowledge.history_queries import date_filters,render_history_table,history_candidate

NOW=datetime(2026,12,7,12,tzinfo=ZoneInfo('America/Phoenix'))


def put(db,user,session,text,when):
    mid=db.message(user,session,'user',text)
    db.execute('UPDATE messages SET created=? WHERE id=?',(datetime.fromisoformat(when).timestamp(),mid))
    return mid


def request(db,user,text):
    sid=db.new_session(user);mid=put(db,user,sid,text,NOW.isoformat())
    return sid,mid


@pytest.mark.parametrize('question,start,end',[
 ('what did I ask last week?','2026-11-30','2026-12-06'),
 ('what did I ask a month back?','2026-11-01','2026-11-30'),
 ('what did I ask 2 months back?','2026-10-01','2026-10-31'),
 ('show my questions a year back','2025-01-01','2025-12-31'),
 ('what did I ask three years ago?','2023-01-01','2023-12-31'),
 ('what did I ask two weeks ago?','2026-11-23','2026-11-29'),
 ('what did I ask yesterday?','2026-12-06','2026-12-06'),
 ('what did I ask today?','2026-12-07','2026-12-07'),
 ('what did I ask the past 2 months?','2026-10-07','2026-12-07'),
 ('what did I ask on 2026-11-03?','2026-11-03','2026-11-03'),
])
def test_calendar_and_rolling_ranges_are_computed_from_the_request_clock(database,users,question,start,end):
    uid=users[0]['id'];sid,mid=request(database,uid,question)
    result=previous_session(database,uid,sid,mid)
    assert result['resolution_mode']=='history'
    assert result['filters']['start_date']==start and result['filters']['end_date']==end
    assert result['filters']['timezone']=='America/Phoenix'


def test_search_uses_all_owned_history_and_combines_topic_with_date_before_limiting(database,users):
    uid,other=[u['id'] for u in users[:2]]
    old=database.new_session(uid)
    wanted=put(database,uid,old,'Find flights from LA to Paris','2026-10-10T10:00:00-07:00')
    put(database,uid,old,'Find an Italian restaurant','2026-10-12T10:00:00-07:00')
    put(database,uid,old,'Find hotels in Dubai','2026-11-12T10:00:00-07:00')
    for _ in range(15):
        newer=database.new_session(uid);put(database,uid,newer,'What is my name?','2026-11-20T10:00:00-07:00')
    foreign=database.new_session(other);put(database,other,foreign,'Find private flights','2026-10-11T10:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask about travel 2 months back?')
    result=previous_session(database,uid,sid,mid)
    assert [m['id'] for m in result['messages']]==[wanted]
    table=render_history_table(result)
    assert '| Date | Topic |' in table and '2026-10-10 | Travel | Find flights from LA to Paris' in table
    assert 'Dubai' not in table and 'restaurant' not in table and 'private flights' not in table


def test_week_boundary_is_exclusive_and_local_to_user_timezone(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    included=put(database,uid,old,'Find a hotel in Paris','2026-12-06T23:59:59-07:00')
    put(database,uid,old,'Find a hotel in Dubai','2026-12-07T00:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask last week?')
    result=previous_session(database,uid,sid,mid)
    assert [m['id'] for m in result['messages']]==[included]


def test_cleared_excluded_and_preconsent_sources_are_not_retrieved(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    first=put(database,uid,old,'Find Paris flights','2026-10-10T10:00:00-07:00')
    second=put(database,uid,old,'Find Dubai flights','2026-10-11T10:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask about travel 2 months back?')
    database.execute("INSERT INTO context_exclusions VALUES(?,'Withdrawn')",(second,))
    assert [m['id'] for m in previous_session(database,uid,sid,mid)['messages']]==[first]
    database.execute('UPDATE users SET memory_opt_in_after=? WHERE id=?',(first,uid))
    assert previous_session(database,uid,sid,mid)['status']=='unavailable'
    database.execute('UPDATE users SET memory_opt_in_after=0 WHERE id=?',(uid,))
    database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(second,old))
    assert previous_session(database,uid,sid,mid)['messages']==[]


async def test_old_single_chat_topic_lookup_also_searches_beyond_ten_chats(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    put(database,uid,old,'Discuss Paris hotels','2025-10-10T10:00:00-07:00')
    for i in range(15):
        sid=database.new_session(uid);put(database,uid,sid,'Discuss unrelated topic','2026-11-20T10:00:00-07:00')
    sid,mid=request(database,uid,'Could you recap the conversation about Paris hotels?')
    classifier=AsyncMock(return_value=SessionReference(mode='topic',topic='Paris hotels'))
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=classifier))
    result=await SessionRecall(database,model).resolve(uid,sid,mid)
    assert result['session']['id']==old


async def test_semantic_topic_and_date_reference_uses_groups_and_real_clock(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    wanted=put(database,uid,old,'Find a hotel in Paris','2025-11-04T10:00:00-07:00')
    put(database,uid,old,'Find a hotel in Dubai','2025-11-05T10:00:00-07:00')
    sid,mid=request(database,uid,'Which Paris accommodation questions did I ask in November 2025?')
    reference=SessionReference(mode='history',date_mode='explicit',start_date=date(2025,11,1),end_date=date(2025,11,30),topic='Paris hotels',query_groups=[['paris'],['hotel','accommodation']])
    classify=AsyncMock(return_value=reference)
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=classify))
    result=await SessionRecall(database,model).resolve(uid,sid,mid)
    assert [r['id'] for r in result['messages']]==[wanted]
    assert '2026-12-07' in classify.call_args.args[0][1].content


async def test_topic_followup_inherits_the_resolved_date_range(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    wanted=put(database,uid,old,'Find Italian restaurants','2026-10-11T10:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask about travel 2 months back?')
    original=previous_session(database,uid,sid,mid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('history-query',?,?,'completed',?)",(uid,sid,NOW.timestamp()))
    database.event('history-query','session_recalled',{'request_message_id':mid,'status':original['status'],'filters':original['filters'],'resolution_mode':'history'})
    followup=put(database,uid,sid,'And only dining?',NOW.isoformat())
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=SessionReference(mode='history',date_mode='explicit',start_date=date(2026,10,1),end_date=date(2026,10,31),topic='dining'))))
    result=await SessionRecall(database,model).resolve(uid,sid,followup)
    assert [r['id'] for r in result['messages']]==[wanted]
    assert result['filters']['start_date']=='2026-10-01'


def test_no_matches_and_partial_results_are_honest(database,users):
    uid=users[0]['id'];sid,mid=request(database,uid,'What did I ask a year back?')
    result=previous_session(database,uid,sid,mid)
    assert 'No matching messages' in render_history_table(result)
    old=database.new_session(uid)
    for _ in range(60):put(database,uid,old,'Find hotels','2026-10-10T10:00:00-07:00')
    mid=put(database,uid,sid,'What did I ask 2 months back?',NOW.isoformat())
    result=previous_session(database,uid,sid,mid)
    assert len(result['messages'])==50 and result['partial']
    assert 'bounded set' in render_history_table(result)


def test_table_escapes_user_markdown_without_changing_dates(database,users):
    uid=users[0]['id'];old=database.new_session(uid)
    put(database,uid,old,'Find hotels | <script>alert(1)</script> [link](https://example.test)','2026-10-10T10:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask about travel 2 months back?')
    table=render_history_table(previous_session(database,uid,sid,mid))
    assert '<script>' not in table and '\\|' in table and '\\[link\\]' in table


async def test_service_renders_original_question_table_without_answer_model(database,users):
    from langchain_core.messages import AIMessage
    from test_availability import service_for
    from test_agent import wait_service
    uid=users[0]['id'];old=database.new_session(uid)
    put(database,uid,old,'Find flights to Paris','2026-10-10T10:00:00-07:00')
    current=database.new_session(uid);service=service_for(database,[])
    try:
        run=(await service.submit(uid,current,'What did I ask about travel from 2026-10-01 to 2026-10-31?'))['run_id']
        await wait_service(service,run)
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        answer=database.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(current,))['content']
        assert '| Date | Topic |' in answer and '2026-10-10 | Travel | Find flights to Paris' in answer
        assert service.engine.model.seen==[]
    finally:await service.close();await service.engine.client.close()


def test_calendar_month_leap_year_and_user_timezone_dst_boundaries(database,users):
    uid=users[0]['id'];database.execute("INSERT INTO memory_user_settings VALUES(?,1,'America/Los_Angeles',900,2)",(uid,))
    sid,mid=request(database,uid,'What did I ask last week?')
    database.execute('UPDATE messages SET created=? WHERE id=?',(datetime.fromisoformat('2026-03-09T12:00:00-07:00').timestamp(),mid))
    week=date_filters(database,uid,mid,SessionReference(mode='history',date_mode='calendar',date_unit='week'))
    assert week['start_date']=='2026-03-02' and week['end_date']=='2026-03-08'
    assert week['end_at']-week['start_at']==7*86400-3600
    database.execute('UPDATE messages SET created=? WHERE id=?',(datetime.fromisoformat('2024-03-31T12:00:00-07:00').timestamp(),mid))
    month=date_filters(database,uid,mid,SessionReference(mode='history',date_mode='calendar',date_unit='month'))
    assert month['start_date']=='2024-02-01' and month['end_date']=='2024-02-29'


def test_invalid_or_future_date_windows_require_clarification(database,users):
    from personal_agent.knowledge.history_queries import search_history
    uid=users[0]['id'];sid,mid=request(database,uid,'What did I ask then?')
    for start,end in [(date(2027,1,1),date(2027,1,31)),(date(2026,11,30),date(2026,11,1))]:
        result=search_history(database,uid,sid,mid,SessionReference(mode='history',date_mode='explicit',start_date=start,end_date=end))
        assert result['status']=='needs_clarification' and result['messages']==[]


def test_topic_terms_are_sql_parameters_and_user_text_is_not_executed(database,users):
    from personal_agent.knowledge.history_queries import search_history
    uid=users[0]['id'];sid,mid=request(database,uid,'What did I ask about a topic?')
    before=database.one('SELECT COUNT(*) n FROM users')['n']
    result=search_history(database,uid,sid,mid,SessionReference(mode='history',topic="x') OR 1=1 --",query_groups=[["x') OR 1=1 --"]]))
    assert result['messages']==[] and database.one('SELECT COUNT(*) n FROM users')['n']==before


@pytest.mark.parametrize('text',['What were we talking about 2 months back?','What was I looking for last year?','Remind me what we discussed a month back'])
def test_paraphrases_are_routed_to_the_history_intent_resolver(text):
    from personal_agent.knowledge.session_history import candidate
    assert history_candidate(text) and candidate(text)


@pytest.mark.parametrize('followup,start,end',[('a year back?','2025-01-01','2025-12-31'),('2 months back?','2026-10-01','2026-10-31')])
def test_bare_date_followup_changes_window_and_preserves_topic(database,users,followup,start,end):
    uid=users[0]['id'];old=database.new_session(uid)
    put(database,uid,old,'Find flights','2026-12-01T10:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask about travel last week?')
    original=previous_session(database,uid,sid,mid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('bare-date',?,?,'completed',?)",(uid,sid,NOW.timestamp()))
    database.event('bare-date','session_recalled',{'request_message_id':mid,'status':original['status'],'filters':original['filters'],'resolution_mode':'history'})
    next_mid=put(database,uid,sid,followup,NOW.isoformat())
    result=previous_session(database,uid,sid,next_mid)
    assert result['filters']['start_date']==start and result['filters']['end_date']==end
    assert result['filters']['topic']=='travel'


def test_dated_history_http_contract_is_authenticated_and_user_scoped(database,users):
    from fastapi.testclient import TestClient
    from personal_agent.knowledge.app import create_app
    from personal_agent.knowledge.engine import KnowledgeService
    from personal_agent.knowledge.security import MemorySecurity
    uid=users[0]['id'];old=database.new_session(uid)
    wanted=put(database,uid,old,'Find flights to Paris','2026-10-10T10:00:00-07:00')
    sid,mid=request(database,uid,'What did I ask about travel 2 months back?')
    security=MemorySecurity(config.RUNTIME)
    with TestClient(create_app(KnowledgeService(database)),base_url='https://memory.test') as client:
        body={'args':[sid,mid],'asynchronous':True};url='/v1/session_recall'
        assert client.post(url,json=body).status_code==403
        assert client.post(url,headers=security.headers(uid,'dining'),json=body).status_code==403
        assert client.post(url,headers=security.headers(users[1]['id']),json=body).status_code==404
        result=client.post(url,headers=security.headers(uid),json=body)
        assert result.status_code==200
        assert result.json()['filters']['start_date']=='2026-10-01'
        assert [r['id'] for r in result.json()['messages']]==[wanted]
