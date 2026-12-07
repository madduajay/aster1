import pytest
from personal_agent.travel_planning import render_planning_response,DEFAULTS

OLD={'start':'2026-12-10','end':'2026-12-21','location':'Paris'}
NEW={'start':'2027-01-10','end':'2027-01-17'}
BODY='- **Proposed travel dates:** **Jan 10–17, 2027** (7 days)\n- **Travelers:** 2\n\n| Window | Date |\n|---|---|\n| Value | Jan 17–24, 2027 |'


def test_discovery_does_not_borrow_old_paris_dates_for_aruba():
    draft={'assumptions':{**DEFAULTS,'departure_date':'2026-12-10','return_date':'2026-12-21'},
           'confirmed':{'start_date':{'value':'2026-12-10'},'end_date':{'value':'2026-12-21'}},'destinations':[{'name':'Aruba'}]}
    result=render_planning_response(BODY,draft,{},inherited_trip=OLD,text='Aruba, January',discovery=True)
    assert result==BODY and result.count('Proposed travel dates')==1
    assert 'Dec 10' not in result and '2026' not in result


def test_destination_exploration_without_dates_keeps_no_old_heading():
    body='Here are warm-weather options: Aruba, Cabo, Cancun.'
    assert render_planning_response(body,{'assumptions':DEFAULTS},{},inherited_trip=OLD,discovery=True)==body


@pytest.mark.parametrize('heading',['**Proposed travel dates:** wrong dates','- **Travel dates:** wrong dates','### Travel dates: wrong dates','1. __Proposed travel dates__: wrong dates'])
def test_checked_dates_replace_one_model_heading_and_preserve_options(heading):
    body=heading+'\n\nHotel stay: Jan 11–17.\n| Option | Date |\n|---|---|\n| Alternate | Feb 7–14 |'
    result=render_planning_response(body,{'assumptions':DEFAULTS},{},checked_dates=NEW,inherited_trip=OLD)
    assert result.count('travel dates')==1 and 'Jan 10, 2027 → Jan 17, 2027' in result
    assert 'wrong dates' not in result and 'Hotel stay: Jan 11–17.' in result and 'Alternate | Feb 7–14' in result


def test_user_confirmed_dates_get_one_confirmed_heading():
    resolved={'status':'resolved','span':NEW}
    result=render_planning_response(BODY,{}, {},checked_dates=NEW,resolved_dates=resolved)
    assert result.startswith('**Travel dates:**') and 'Proposed travel dates' not in result


def test_unchecked_inherited_trip_for_different_destination_is_not_displayed():
    result=render_planning_response('Aruba options',{'destinations':[{'name':'Aruba'}]}, {},inherited_trip=OLD)
    assert 'Dec 10' not in result and 'Travel dates' not in result


def test_multiple_inventory_windows_do_not_get_one_global_model_heading():
    result=render_planning_response(BODY,{}, {},checked_dates={'multiple_windows':True})
    assert 'Proposed travel dates' not in result and 'Jan 17–24, 2027' in result


def test_existing_same_trip_followup_keeps_a_single_date_heading():
    result=render_planning_response('Details',{'selected':{'destination':'Paris'}},{},inherited_trip=OLD)
    assert result.count('Proposed travel dates')==1 and 'Dec 10, 2026' in result


def test_mismatched_destination_does_not_resurrect_old_date_assumptions():
    draft={'destinations':[{'name':'Aruba'}],'assumptions':{'departure_date':OLD['start'],'return_date':OLD['end']}}
    result=render_planning_response('Aruba options',draft,{},inherited_trip=OLD)
    assert '2026' not in result
    assert draft['assumptions']['departure_date']==OLD['start']


async def test_service_does_not_prefix_aruba_response_with_previous_paris_dates(database,users):
    import json,time
    from langchain_core.messages import AIMessage
    from personal_agent.travel_planning import TravelPlans
    from test_availability import service_for
    from test_agent import wait_service
    uid=users[0]['id'];sid=database.new_session(uid)
    mid=database.message(uid,sid,'user','Check Paris flights December 10 to 21, 2099')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('previous-paris-trip',?,?,'completed',?)",(uid,sid,time.time()))
    database.event('previous-paris-trip','trip_dates_resolved',{'source_message':mid,'criteria':{**OLD,'start':'2099-12-10','end':'2099-12-21'}})
    plans=TravelPlans(database);draft=plans.activate(uid,sid,mid)
    draft['destinations']=[{'name':'Aruba'}]
    database.execute('UPDATE travel_plans SET draft=? WHERE user_id=? AND session_id=?',(json.dumps(draft),uid,sid))
    service=service_for(database,[AIMessage(content=BODY)])
    try:
        run=(await service.submit(uid,sid,'Aruba, January'))['run_id']
        database.event(run,'travel_intent',{'intent':'compare'})
        await wait_service(service,run)
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        answer=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(sid,))[0]['content']
        assert answer.count('Proposed travel dates')==1
        assert 'Jan 10–17, 2027' in answer and 'Dec 10' not in answer
    finally:await service.close();await service.engine.client.close()
