import json
import time
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from availability.gateway import Gateway
from personal_agent.service import Service
from personal_agent.travel_dates import parse_dates,review_request
from test_agent import wait_service

TODAY=date(2026,12,7)
REQUEST='Check business flights from LA to Paris on December 3rd to 21st for 4 people and hotel options.'


def source(db,user,text,session=None):
    session=session or db.new_session(user)
    mid=db.message(user,session,'user',text)
    return session,{'id':mid,'content':text}


def ask(db,user,sid,review):
    run='date-question-'+str(time.time_ns())
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'completed',?)",(run,user,sid,time.time()))
    mid=db.message(user,sid,'assistant',review['question'])
    db.event(run,'travel_date_clarification',{**review,'answer_message':mid})


@pytest.mark.parametrize('text,start,end,explicit',[
    ('December 3rd to 21st','2026-12-03','2026-12-21',False),
    ('December 3–21, 2027','2027-12-03','2027-12-21',True),
    ('Dec 28 to Jan 5','2026-12-28','2027-01-05',False),
    ('Dec 28 to Jan 5, 2027','2026-12-28','2027-01-05',True),
    ('3rd December 2027','2027-12-03','',True),
    ('December 3rd next year','2027-12-03','',True),
    ('2027-12-03 to 2027-12-21','2027-12-03','2027-12-21',True),
])
def test_dates_do_not_silently_roll_to_another_year(text,start,end,explicit):
    result=parse_dates(text,TODAY)
    assert (result['start'],result['end'],result['explicit_year'])==(start,end,explicit)


@pytest.mark.parametrize('text',['Check flights December 3rd to 21st','Find hotels 2026-12-03 to 2026-12-21','Plan a trip January 19 to January 26'])
def test_past_travel_dates_require_clarification(database,users,text):
    uid=users[0]['id'];sid,current=source(database,uid,text)
    review=review_request(database,uid,sid,current,TODAY)
    assert review['status']=='clarify' and 'past' in review['question']
    assert 'December 7, 2026' in review['question']


@pytest.mark.parametrize('text',['Check flights December 10 to 21','Check hotels December 3 to 21, 2027','Plan a trip Dec 28 to Jan 5'])
def test_future_dates_continue_without_unnecessary_questions(database,users,text):
    uid=users[0]['id'];sid,current=source(database,uid,text)
    assert review_request(database,uid,sid,current,TODAY)['status']=='resolved'


def test_date_challenge_explains_previous_unconfirmed_year(database,users):
    uid=users[0]['id'];sid,old=source(database,uid,REQUEST)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('old-search',?,?,'completed',0)",(uid,sid))
    database.event('old-search','trip_context',{'queries':[{'criteria':{'departure_date':'2027-12-03'}}]})
    _,current=source(database,uid,'but dec 3rd is a date in the past ?',sid)
    review=review_request(database,uid,sid,current,TODAY)
    assert review['status']=='clarify' and review['reason']=='challenged'
    assert '2027 without confirming' in review['question'] and 'December 3, 2026 is in the past' in review['question']


@pytest.mark.parametrize('answer',['2027','yes, 2027','next year'])
def test_explicit_year_reply_resolves_original_range(database,users,answer):
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    review=review_request(database,uid,sid,current,TODAY);ask(database,uid,sid,review)
    _,reply=source(database,uid,answer,sid)
    resolved=review_request(database,uid,sid,reply,TODAY)
    assert resolved['status']=='resolved' and resolved['span']['start']=='2027-12-03'
    assert resolved['span']['end']=='2027-12-21' and resolved['source_message']==current['id']


def test_yes_alone_does_not_confirm_an_unknown_year(database,users):
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,current,TODAY))
    _,reply=source(database,uid,'yes',sid)
    assert review_request(database,uid,sid,reply,TODAY)['status']=='clarify'


@pytest.mark.parametrize('mode',['new_chat','context_floor','excluded','new_subject'])
def test_pending_date_question_does_not_leak_or_revive_context(database,users,mode):
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,current,TODAY))
    if mode=='new_chat':sid=database.new_session(uid)
    if mode=='context_floor':database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(current['id'],sid))
    if mode=='excluded':database.execute("INSERT INTO context_exclusions VALUES(?,'test')",(current['id'],))
    if mode=='new_subject':database.message(uid,sid,'user','Explain ontology');database.message(uid,sid,'assistant','It is a schema.')
    _,reply=source(database,uid,'2027',sid)
    assert review_request(database,uid,sid,reply,TODAY) is None


@pytest.mark.parametrize('text',['My birthday is December 3rd.','What was the weather December 3, 2026?','Show a receipt for my last trip December 3, 2026.'])
def test_nontravel_or_historical_dates_are_not_future_travel_requests(database,users,text):
    uid=users[0]['id'];sid,current=source(database,uid,text)
    assert review_request(database,uid,sid,current,TODAY) is None


async def test_main_answers_date_challenge_without_model_or_availability(database,users,monkeypatch):
    import personal_agent.service as module
    monkeypatch.setattr(module,'clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,_=source(database,uid,REQUEST)
    from dining_test_helpers import agent_service
    from langchain_core.messages import AIMessage
    service=agent_service(database,[AIMessage(content='Must not call the model')]);engine=service.engine
    run=(await service.submit(uid,sid,'but dec 3rd is a date in the past ?'))['run_id']
    await wait_service(service,run)
    assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
    reply=database.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(sid,))['content']
    assert 'past' in reply and 'Which year' in reply
    assert not engine.model.seen
    await service.close();await engine.client.close()
    assert not database.one("SELECT id FROM events WHERE run_id=? AND kind IN ('travel_lookup','availability_pending','research_required')",(run,))


def test_gateway_cannot_bypass_year_clarification(database,users,monkeypatch):
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('guard',?,?,'running',?)",(uid,sid,time.time()))
    gateway=Gateway(SimpleNamespace(db=database))
    with pytest.raises(ValueError,match='Which year'):
        gateway.envelope(uid,'guard',[{'domain':'flights','criteria':{'origin':'LAX','destination':'Paris','departure_date':'2027-12-03'}}],'travel')


def test_year_confirmation_preserves_original_party_and_cabin(database,users,monkeypatch):
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,current,TODAY))
    _,reply=source(database,uid,'2027',sid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('confirmed',?,?,'running',?)",(uid,sid,time.time()))
    gateway=Gateway(SimpleNamespace(db=database))
    task=gateway.envelope(uid,'confirmed',[{'domain':'flights','criteria':{'origin':'LAX','destination':'Paris'}},
        {'domain':'hotels','criteria':{'destination':'Paris'}}],'travel')
    flight,hotel=task.queries
    assert flight.criteria['departure_date']=='2027-12-03' and flight.criteria['return_date']=='2027-12-21'
    assert flight.criteria['passengers']==4 and flight.criteria['cabin']=='business'
    assert hotel.criteria['guests']==4


async def test_merged_date_challenge_does_not_repeat_clarification(database,users,monkeypatch):
    import personal_agent.service as module
    monkeypatch.setattr(module,'clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,root=source(database,uid,REQUEST)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('merged-date',?,?,'running',?)",(uid,sid,time.time()))
    database.event('merged-date','request_message',{'message_id':root['id']})
    _,followup=source(database,uid,'But that date is in the past?',sid)
    database.execute('INSERT INTO run_followups(run_id,message_id) VALUES(?,?)',('merged-date',followup['id']))
    from dining_test_helpers import agent_service
    from langchain_core.messages import AIMessage
    service=agent_service(database,[AIMessage(content='Must not call the model')]);engine=service.engine
    await service.execute(uid,sid,'merged-date')
    assert not service.tasks
    assert len(database.rows("SELECT id FROM messages WHERE session_id=? AND role='assistant'",(sid,)))==1
    assert database.one('SELECT applied_at FROM run_followups WHERE run_id=?',('merged-date',))['applied_at']
    assert not engine.model.seen
    await service.close();await engine.client.close()


def test_explicit_future_year_is_not_called_a_past_date(database,users):
    uid=users[0]['id'];sid,old=source(database,uid,'Check flights December 3 to 21, 2027')
    _,current=source(database,uid,'But that date is in the past?',sid)
    result=review_request(database,uid,sid,current,TODAY)
    assert 'December 3, 2027 is not in the past' in result['question']


def test_wrong_year_cannot_pass_after_confirmation(database,users,monkeypatch):
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,current=source(database,uid,'Check flights December 3 to 21, 2027')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('wrong-year',?,?,'running',?)",(uid,sid,time.time()))
    gateway=Gateway(SimpleNamespace(db=database))
    with pytest.raises(ValueError,match='confirmed by the user'):
        gateway.envelope(uid,'wrong-year',[{'domain':'flights','criteria':{'origin':'LAX','destination':'Paris','departure_date':'2028-12-03'}}],'travel')


async def test_year_reply_resumes_original_request_in_agent_context(database,users,monkeypatch,tmp_path):
    from langchain_core.messages import AIMessageChunk
    import personal_agent.service as module
    monkeypatch.setattr(module,'clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,current,TODAY))
    _,amended=source(database,uid,'December 4th',sid)
    ask(database,uid,sid,review_request(database,uid,sid,amended,TODAY))
    seen=[]
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    from personal_agent.agent import Engine
    from test_agent import ScriptedBrowser,ScriptedModel
    from langchain_core.messages import AIMessage
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'date-confirmation.sqlite')) as saver:
        engine=Engine(database,ScriptedBrowser(),saver,'sk-test',model=ScriptedModel(responses=[AIMessage(content='Ready')]))
        original_invocation=engine.invocation
        def invocation(user,run,context,*args):seen.append(context);return original_invocation(user,run,context,*args)
        engine.invocation=invocation
        service=Service(database,engine)
        from personal_agent.memory import Memory
        from conftest import SummaryModel
        service.memory=Memory(database,SummaryModel())
        run=(await service.submit(uid,sid,'2028'))['run_id']
        await wait_service(service,run)
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        assert seen[0]['travel_date_resolution']['span']['start']=='2028-12-04'
        assert '4 people' in seen[0]['combined_user_request'] and '2028' in seen[0]['combined_user_request']
        assert [m['id'] for m in seen[0]['active_request_messages']]==[current['id'],amended['id'],seen[0]['current_user_message']['id']]
        await engine.client.close()


def test_unrelated_date_reply_does_not_reuse_an_old_trip(database,users):
    uid=users[0]['id'];sid,_=source(database,uid,REQUEST)
    source(database,uid,'Ask about my birthday instead',sid)
    database.message(uid,sid,'assistant','What is your birthday?')
    _,current=source(database,uid,'December 3rd',sid)
    assert review_request(database,uid,sid,current,TODAY) is None


@pytest.mark.parametrize('answer',['use 2028','I meant 2028','2028 is fine','December 10 to 21'])
def test_natural_date_corrections_keep_the_original_request(database,users,answer):
    uid=users[0]['id'];sid,current=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,current,TODAY))
    _,reply=source(database,uid,answer,sid)
    result=review_request(database,uid,sid,reply,TODAY)
    assert result['status']=='resolved' and result['source_message']==current['id']
    assert result['span']['start']==('2026-12-10' if answer.startswith('December') else '2028-12-03')


def test_departure_only_correction_keeps_return_day_then_applies_year(database,users):
    uid=users[0]['id'];sid,original=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,original,TODAY))
    _,correction=source(database,uid,'December 4th',sid)
    changed=review_request(database,uid,sid,correction,TODAY)
    assert changed['span']['end']=='2026-12-21'
    ask(database,uid,sid,changed)
    _,year=source(database,uid,'2027',sid)
    result=review_request(database,uid,sid,year,TODAY)
    assert result['span']['start']=='2027-12-04' and result['span']['end']=='2027-12-21'
    assert result['source_message']==original['id']


@pytest.mark.parametrize('domain,criteria',[
    ('flights',{'origin':'LAX','destination':'Paris','departure_date':'2027-11-30','return_date':'2027-12-06'}),
    ('hotels',{'destination':'Paris','check_in':'2027-12-01','check_out':'2027-12-06'}),
])
def test_same_year_proposed_window_cannot_replace_user_range(database,users,monkeypatch,domain,criteria):
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,current=source(database,uid,'Check flights and hotels in Paris December 4 to 21, 2027')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('wrong-days',?,?,'running',?)",(uid,sid,time.time()))
    with pytest.raises(ValueError):Gateway(SimpleNamespace(db=database)).envelope(uid,'wrong-days',[{'domain':domain,'criteria':criteria}],'travel')


def test_arrival_day_hotel_adjustment_still_allowed_with_fixed_return(database,users,monkeypatch):
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,current=source(database,uid,'Check hotels in Paris December 4 to 21, 2027')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('arrival-day',?,?,'running',?)",(uid,sid,time.time()))
    task=Gateway(SimpleNamespace(db=database)).envelope(uid,'arrival-day',[{'domain':'hotels','criteria':{'destination':'Paris','check_in':'2027-12-05','check_out':'2027-12-21'}}],'travel')
    assert task.queries[0].criteria['check_in']=='2027-12-05'


def test_all_date_correction_messages_remain_cited_in_resolution(database,users):
    uid=users[0]['id'];sid,original=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,original,TODAY))
    _,changed=source(database,uid,'December 4th',sid)
    ask(database,uid,sid,review_request(database,uid,sid,changed,TODAY))
    _,year=source(database,uid,'2027',sid)
    result=review_request(database,uid,sid,year,TODAY)
    assert result['source_message_ids']==[original['id'],changed['id'],year['id']]


async def test_router_cannot_replace_dialogue_resolved_range_with_seasonal_window(database,users,monkeypatch):
    from langchain_core.messages import AIMessage,HumanMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from personal_agent.agent import Engine,ResearchDecision
    from test_agent import ScriptedBrowser,ScriptedModel
    monkeypatch.setattr('personal_agent.agent.clock_context',lambda *a,**kw:{'date':'2026-12-07','timezone':'America/Phoenix'})
    monkeypatch.setattr('personal_agent.clock.clock_context',lambda *a,**kw:{'date':'2026-12-07','timezone':'America/Phoenix'})
    uid=users[0]['id'];sid,original=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,original,TODAY))
    _,changed=source(database,uid,'December 4th',sid)
    ask(database,uid,sid,review_request(database,uid,sid,changed,TODAY))
    _,year=source(database,uid,'2027',sid)
    resolved=review_request(database,uid,sid,year,TODAY)
    run='confirmed-window'
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,uid,sid,time.time()))
    database.event(run,'request_message',{'message_id':year['id']})
    queries=[{'domain':'flights','criteria':{'origin':'LAX','destination':'Paris','departure_date':'2027-12-04','return_date':'2027-12-21','cabin':'business'}},
             {'domain':'hotels','criteria':{'destination':'Paris','check_in':'2027-12-04','check_out':'2027-12-21'}}]
    def call(name,args,id):return AIMessage(content='',tool_calls=[{'name':name,'args':args,'id':id,'type':'tool_call'}])
    model=ScriptedModel(responses=[call('delegate_travel',{'queries':queries},'travel'),call('update_travel_plan',{'update':{}},'draft'),AIMessage(content='The confirmed December 4–21, 2027 range is retained.')])
    router=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=AsyncMock(return_value=ResearchDecision(
        requires_research=False,travel_intent='check_availability',travel_availability=True,trip_destination='Paris',trip_start='2027-11-30',trip_end='2027-12-06'))))
    engine=Engine(database,ScriptedBrowser(),InMemorySaver(),'sk-test',model=model,research_model=router)
    service=Service(database,engine);captured=[]
    async def delegate(user,rid,raw,role,*args,**kwargs):
        task=service.availability.envelope(user,rid,raw,role);captured.append(task)
        return {'results':[{'domain':q.domain,'criteria':q.criteria,'status':'completed','available':False,'options':[]} for q in task.queries]}
    service.availability.delegate=delegate
    messages=[dict(m,role='user') for m in [original,changed,year]]
    context={'session_id':sid,'current_user_message':messages[-1],'active_request_messages':messages,
             'combined_user_request':'\n\n'.join(m['content'] for m in messages),'travel_date_resolution':resolved}
    try:
        graph=engine.graph(uid,run,context)
        await graph.ainvoke({'messages':[HumanMessage(content=json.dumps(context))]},{'configurable':{'thread_id':run},'recursion_limit':80},context=engine.invocation(uid, run, context))
        assert captured and captured[0].queries[0].criteria['departure_date']=='2027-12-04'
        assert captured[0].queries[0].criteria['return_date']=='2027-12-21'
        assert captured[0].queries[0].criteria['passengers']==4
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_dates_required'",(run,))
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_assumptions' AND payload LIKE '%2027-11-30%'",(run,))
    finally:await engine.client.close()


def test_dialogue_resolved_dates_are_not_labelled_as_agent_proposals():
    from personal_agent.travel_planning import planning_disclosure
    resolved={'status':'resolved','span':{'start':'2027-12-04','end':'2027-12-21'}}
    output=planning_disclosure(None,{}, {'start':'2027-12-04','end':'2027-12-21'},REQUEST+'\nDecember 4th\n2027',resolved_dates=resolved)
    assert '**Travel dates:** Dec 04, 2027 → Dec 21, 2027.' in output
    assert 'Proposed' not in output
    other=planning_disclosure(None,{}, {'start':'2027-11-30','end':'2027-12-06'},'',resolved_dates=resolved)
    assert '**Proposed travel dates:**' in other


def test_resolved_trip_scope_supersedes_old_assumed_window_without_requesting_itinerary(database,users):
    from availability.trips import active_scope
    uid=users[0]['id'];sid,old=source(database,uid,REQUEST)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('old-window',?,?,'completed',0)",(uid,sid))
    database.event('old-window','trip_requested',{'source_message':old['id'],'criteria':{'start':'2027-11-30','end':'2027-12-06','location':'Paris','party_size':4}})
    _,new=source(database,uid,'Use December 4 to 21, 2027',sid)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('resolved-window',?,?,'completed',1)",(uid,sid))
    database.event('resolved-window','trip_dates_resolved',{'source_message':new['id'],'criteria':{'start':'2027-12-04','end':'2027-12-21','location':'Paris','party_size':4}})
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('later-check',?,?,'running',2)",(uid,sid))
    assert active_scope(database,uid,'later-check')['start']=='2027-12-04'
    assert active_scope(database,uid,'later-check')['end']=='2027-12-21'
    assert not database.one("SELECT id FROM events WHERE run_id='resolved-window' AND kind='trip_requested'")


def test_return_only_correction_keeps_departure(database,users):
    uid=users[0]['id'];sid,original=source(database,uid,REQUEST)
    ask(database,uid,sid,review_request(database,uid,sid,original,TODAY))
    _,correction=source(database,uid,'Return on December 22nd',sid)
    review=review_request(database,uid,sid,correction,TODAY)
    assert review['span']['start']=='2026-12-03' and review['span']['end']=='2026-12-22'
    ask(database,uid,sid,review)
    _,year=source(database,uid,'2027',sid)
    result=review_request(database,uid,sid,year,TODAY)
    assert result['span']['start']=='2027-12-03' and result['span']['end']=='2027-12-22'


def test_departure_moved_to_old_return_asks_only_new_return_and_keeps_source(database,users):
    uid=users[0]['id'];sid,original=source(database,uid,'Plan Dubai from Phoenix Dec 3rd to Dec 10th, business class, 2 travelers and 1 hotel room')
    ask(database,uid,sid,review_request(database,uid,sid,original,TODAY))
    _,reply=source(database,uid,'dec 10th',sid)
    review=review_request(database,uid,sid,reply,TODAY)
    assert review['status']=='clarify' and review['reason']=='missing_return'
    assert review['span']['start']=='2026-12-10' and review['span']['end']==''
    assert review['source_message']==original['id']
    assert review['question'].count('?')==1 and 'return date' in review['question']
    ask(database,uid,sid,review)
    _,reply=source(database,uid,'dec 17th',sid)
    resolved=review_request(database,uid,sid,reply,TODAY)
    assert resolved['status']=='resolved'
    assert (resolved['span']['start'],resolved['span']['end'])==('2026-12-10','2026-12-17')
    assert resolved['source_message']==original['id']
    assert len(resolved['source_message_ids'])==3


def test_one_way_date_does_not_get_unnecessary_return_question(database,users):
    uid=users[0]['id'];sid,current=source(database,uid,'Find a one-way flight Phoenix to Dubai on Dec 10th')
    resolved=review_request(database,uid,sid,current,TODAY)
    assert resolved['status']=='resolved' and resolved['span']['end']==''


def test_missing_return_reply_preserves_confirmed_year(database,users):
    uid=users[0]['id'];sid,current=source(database,uid,'Find hotels for Dubai Dec 10 to Dec 10, 2027')
    review=review_request(database,uid,sid,current,TODAY)
    assert review['reason']=='missing_return'
    ask(database,uid,sid,review)
    _,reply=source(database,uid,'Dec 17th',sid)
    resolved=review_request(database,uid,sid,reply,TODAY)
    assert resolved['status']=='resolved' and resolved['span']['end']=='2027-12-17'


async def test_native_clarification_retains_year_confirmation_protocol(database,users,monkeypatch):
    from dining_test_helpers import agent_service,submit_agent
    from langchain_core.messages import AIMessage
    import personal_agent.service as module
    monkeypatch.setattr(module,'clock_context',lambda:{'date':'2026-12-07'})
    uid=users[0]['id'];sid,_=source(database,uid,REQUEST)
    service=agent_service(database,[AIMessage(content='The confirmed range is retained.')])
    try:
        first=await submit_agent(service,uid,sid,'But that date is in the past?')
        assert 'Which year' in first['reply'] and not service.engine.model.seen
        marker=database.one("SELECT payload FROM events WHERE run_id=? AND kind='travel_date_clarification'",(first['run_id'],))
        assert marker
        _,reply=source(database,uid,'2028',sid)
        resolved=review_request(database,uid,sid,reply,TODAY)
        assert resolved['status']=='resolved' and resolved['span']['start']=='2028-12-03'
    finally:await service.close();await service.engine.client.close()
