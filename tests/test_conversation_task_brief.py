"""Conversation carry-over survives topic changes, memory misses and validation."""
import json
import time
from datetime import datetime,timezone
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from availability.contracts import Query,criteria
from availability.preference_policy import bind
from availability.task_brief import BriefDecision,Parameter,checked_parameter,date_values,build
from test_availability import service_for


class BriefModel:
    def __init__(self,decision):self.decision=decision;self.inputs=[]
    def with_structured_output(self,schema,**kwargs):return self
    async def ainvoke(self,messages):
        self.inputs.append(json.loads(messages[-1].content))
        return BriefDecision.model_validate(self.decision)


def parameter(field,value,message,quote,index=0):
    return {'query_index':index,'field':field,'value':str(value),'sources':[{'message_id':message,'quote':quote}]}


def message(db,user,session,text,role='user'):
    mid=db.message(user,session,role,text)
    db.execute('UPDATE messages SET created=? WHERE id=?',(datetime(2030,1,10,18,tzinfo=timezone.utc).timestamp(),mid))
    return mid


async def dispatch(db,user,session,raw,role,decision):
    service=service_for(db,[AIMessage(content='Hi')]);model=BriefModel(decision);service.engine.model=model
    gateway=service.availability;gateway.check=AsyncMock(return_value={'results':[]});gateway.prepare_watches=AsyncMock()
    run='brief-'+str(time.time_ns())
    db.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',?)",(run,user,session,time.time()))
    try:
        await gateway.delegate(user,run,raw,role)
        return gateway.check.call_args.args[0],model
    finally:await service.close();await service.engine.client.close()


@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_dining_followup_retains_city_and_tmrw_despite_empty_long_term_context(database,users,user_index):
    user=users[user_index]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Suggest restaurants in Phoenix for dinner tonight')
    message(database,user,sid,'INDIBAR is one of the restaurant options.','assistant')
    current=message(database,user,sid,'show me availability for indibar for lunch for tmrw for 2')
    fields=[parameter('venue','INDIBAR',current,'indibar'),parameter('location','Phoenix',first,'Phoenix'),
        parameter('date','2030-01-11',current,'tmrw'),parameter('meal','lunch',current,'lunch'),parameter('party_size',2,current,'for 2')]
    task,model=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':'INDIBAR','date':'2030-01-11'}}],'dining',
        {'purpose':'Check lunch availability for the selected restaurant.','parameters':fields})
    assert task.queries[0].criteria=={'venue':'INDIBAR','location':'Phoenix','date':'2030-01-11','meal':'lunch','party_size':2}
    assert criteria('dining',task.queries[0].criteria)[1]==[]
    assert task.memory['contexts']==[] # No long-term route is needed for conversation facts.
    assert not task.task_brief['unknown_fields']
    assert [m['id'] for m in model.inputs[0]['conversation']]==[first,first+1,current]
    assert len(task.task_brief['field_evidence'])==5


async def test_hotel_stay_preserves_all_fields_after_other_topic_and_partial_correction(database,users):
    user=users[2]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Find hotels in Paris, check in 2099-06-10 and check out 2099-06-15 for four guests and two rooms. Under EUR 900 per night, connecting rooms.')
    unrelated=message(database,user,sid,'Now suggest restaurants in Rome for two tonight')
    current=message(database,user,sid,'Back to the Paris hotel: three rooms instead, check-out 2099-06-17; keep the other details.')
    fields=[parameter('destination','Paris',first,'Paris'),parameter('check_in','2099-06-10',first,'2099-06-10'),
        parameter('check_out','2099-06-17',current,'2099-06-17'),parameter('guests',4,first,'four guests'),parameter('rooms',3,current,'three rooms')]
    task,_=await dispatch(database,user,sid,[{'domain':'hotels','criteria':{'destination':'Paris'}}],'travel',
        {'purpose':'Check the revised hotel stay.','parameters':fields,
         'requirements':[{'sources':[{'message_id':first,'quote':'Under EUR 900 per night, connecting rooms.'}]}]})
    assert task.queries[0].criteria=={'destination':'Paris','check_in':'2099-06-10','check_out':'2099-06-17','guests':4,'rooms':3}
    assert criteria('hotels',task.queries[0].criteria)[1]==[]
    assert unrelated not in {s['message_id'] for e in task.task_brief['field_evidence'] for s in e['sources']}
    assert 'EUR 900' in json.dumps(task.task_brief['requirements'])
    assert 'preferences' not in task.model_dump()


@pytest.mark.parametrize('user_index,city',[(0,'New York'),(5,'Kyoto'),(-1,'Lisbon')])
async def test_labeled_checkin_and_checkout_survive_full_sentence_citations(database,users,user_index,city):
    uid=users[user_index]['id'];sid=database.new_session(uid)
    text=f'Find 5 star hotels in {city}, checkin 21st dec and checkout 30th dec, 2 people. Show dining around the first hotel.'
    mid=database.message(uid,sid,'user',text)
    database.execute('UPDATE messages SET created=? WHERE id=?',(datetime(2026,12,15,18,tzinfo=timezone.utc).timestamp(),mid))
    fields=[parameter('destination',city,mid,text),parameter('check_in','2026-12-21',mid,text),
        parameter('check_out','2026-12-30',mid,text),parameter('guests',2,mid,text),parameter('stars',5,mid,text)]
    task,_=await dispatch(database,uid,sid,[{'domain':'hotels','criteria':{'destination':city,'check_in':'2026-12-21','check_out':'2026-12-30'}}],
        'travel',{'purpose':'Hotel search with related dining.','parameters':fields})
    assert task.queries[0].criteria['check_in']=='2026-12-21'
    assert task.queries[0].criteria['check_out']=='2026-12-30'
    assert task.queries[0].criteria['guests']==2


async def test_flight_brief_retains_round_trip_and_cabin_across_followup(database,users):
    user=users[3]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Flights from Phoenix to Paris 2099-06-10 to 2099-06-17, two passengers in business class')
    current=message(database,user,sid,'Yes, check those flights now')
    fields=[parameter('origin','Phoenix',first,'Phoenix'),parameter('destination','Paris',first,'Paris'),
        parameter('departure_date','2099-06-10',first,'2099-06-10 to 2099-06-17'),
        parameter('return_date','2099-06-17',first,'2099-06-10 to 2099-06-17'),
        parameter('passengers',2,first,'two passengers'),parameter('cabin','business',first,'business class')]
    task,_=await dispatch(database,user,sid,[{'domain':'flights','criteria':{}}],'travel',{'purpose':'Check the agreed round-trip flights.','parameters':fields})
    assert task.queries[0].criteria=={'origin':'Phoenix','destination':'Paris','departure_date':'2099-06-10','return_date':'2099-06-17','passengers':2,'cabin':'business'}


async def test_unknown_hotel_checkout_is_not_defaulted_to_the_flight_return(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    current=message(database,user,sid,'Flights from Phoenix to Paris 2099-06-10 to 2099-06-17 for two passengers in business class. Hotel check-in 2099-06-11; hotel checkout and rooms are undecided.')
    fields=[parameter('origin','Phoenix',current,'Phoenix'),parameter('destination','Paris',current,'Paris'),
        parameter('departure_date','2099-06-10',current,'2099-06-10 to 2099-06-17'),
        parameter('return_date','2099-06-17',current,'2099-06-10 to 2099-06-17'),
        parameter('passengers',2,current,'two passengers'),parameter('cabin','business',current,'business class'),
        parameter('destination','Paris',current,'Paris',1),parameter('check_in','2099-06-11',current,'2099-06-11',1)]
    task,_=await dispatch(database,user,sid,[{'domain':'flights','criteria':{}},{'domain':'hotels','criteria':{}}],'travel',
        {'purpose':'Check flights and the partial hotel stay.','parameters':fields})
    assert task.queries[0].criteria['return_date']=='2099-06-17'
    assert task.queries[1].criteria=={'destination':'Paris','check_in':'2099-06-11'}
    assert set(task.task_brief['unknown_fields'][0]['fields'])=={'check_out','guests','rooms'}


async def test_room_counts_are_bound_to_each_hotel_query_not_shared_between_them(database,users):
    user=users[1]['id'];sid=database.new_session(user)
    current=message(database,user,sid,'Paris stay 2099-06-10 to 2099-06-12: two rooms. London stay 2099-06-12 to 2099-06-15: rooms not decided.')
    fields=[parameter('destination','Paris',current,'Paris'),parameter('check_in','2099-06-10',current,'2099-06-10 to 2099-06-12'),
        parameter('check_out','2099-06-12',current,'2099-06-10 to 2099-06-12'),parameter('rooms',2,current,'two rooms'),
        parameter('destination','London',current,'London',1),parameter('check_in','2099-06-12',current,'2099-06-12 to 2099-06-15',1),
        parameter('check_out','2099-06-15',current,'2099-06-12 to 2099-06-15',1)]
    task,_=await dispatch(database,user,sid,[{'domain':'hotels','criteria':{}},{'domain':'hotels','criteria':{}}],'travel',
        {'purpose':'Check two distinct stays.','parameters':fields})
    assert task.queries[0].criteria['rooms']==2
    assert 'rooms' not in task.queries[1].criteria


async def test_missing_details_remain_unknown_and_invented_quotes_cannot_authorize_them(database,users):
    user=users[4]['id'];sid=database.new_session(user)
    current=message(database,user,sid,'Find hotels in Paris')
    task,_=await dispatch(database,user,sid,[{'domain':'hotels','criteria':{'destination':'Paris','rooms':3,'guests':6,'check_out':'2099-06-17'}}],
        'travel',{'purpose':'Find hotel options.','parameters':[parameter('destination','Paris',current,'Paris'),
            parameter('rooms',3,current,'three rooms'),parameter('check_out','2099-06-17',current,'2099-06-17')]})
    assert task.queries[0].criteria=={'destination':'Paris'}
    assert set(task.task_brief['unknown_fields'][0]['fields'])=={'check_in','check_out','guests','rooms'}


async def test_selected_venue_location_can_use_its_cited_recommendation(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    old=message(database,user,sid,'INDIBAR — Paradise Valley, AZ.','assistant')
    current=message(database,user,sid,'Check INDIBAR tomorrow for 2')
    brief=await build(database,user,sid,database.one('SELECT * FROM messages WHERE id=?',(current,)),
        [{'domain':'dining','criteria':{'venue':'INDIBAR'}}],'dining',BriefModel({'purpose':'Check selected venue.',
            'parameters':[parameter('location','Paradise Valley',old,'INDIBAR — Paradise Valley, AZ.')]}))
    assert brief['queries'][0]['criteria']['location']=='Paradise Valley'
    wrong=parameter('location','Phoenix',old,'INDIBAR — Paradise Valley, AZ.')
    assert checked_parameter(Parameter.model_validate(wrong),{'domain':'dining','criteria':{'venue':'INDIBAR'}},
        {old:database.one('SELECT * FROM messages WHERE id=?',(old,))},database.one('SELECT * FROM messages WHERE id=?',(current,))) is None


async def test_unconfirmed_time_is_removed_without_crashing_the_conversation_handoff(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Suggest restaurants in Phoenix for dinner tonight')
    current=message(database,user,sid,'show me availability for ledu thai for tmrw for 2 people')
    fields=[parameter('venue','LeDu Thai',current,'ledu thai'),parameter('location','Phoenix',first,'Phoenix'),
        parameter('date','2030-01-11',current,'tmrw'),parameter('party_size',2,current,'2 people'),parameter('meal','dinner',first,'dinner')]
    task,_=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':'LeDu Thai','location':'Phoenix, AZ',
        'date':'2030-01-11','party_size':2,'meal':'dinner','preferred_time':'19:00'}}],'dining',
        {'purpose':'Check the selected restaurant.','parameters':fields})
    assert task.queries[0].criteria=={'venue':'LeDu Thai','location':'Phoenix','date':'2030-01-11','party_size':2,'meal':'dinner'}
    assert 'preferred_time' not in task.queries[0].criteria


@pytest.mark.parametrize('city,venue,time_text',[
    ('Phoenix','NADU','1 pm'),('Paris','Venue One','13:00'),('Singapore','Harbor Kitchen','1:00 p.m.')])
async def test_full_sentence_citations_preserve_city_and_explicit_time(database,users,city,venue,time_text):
    user=users[0]['id'];sid=database.new_session(user)
    initial=f'Can you suggest restaurants in {city} for dinner tonight'
    latest=f'Check {venue} availability for tmrw {time_text} for 2 people'
    first=message(database,user,sid,initial);current=message(database,user,sid,latest)
    fields=[parameter('venue',venue,current,latest),parameter('location',city+', AZ',first,initial),
        parameter('date','2030-01-11',current,latest),parameter('party_size',2,current,latest),
        parameter('preferred_time','13:00',current,latest)]
    task,_=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':venue,'location':city+', AZ',
        'date':'2030-01-11','party_size':2,'preferred_time':'13:00'}}],'dining',
        {'purpose':'Check the selected restaurant at the requested time.','parameters':fields})
    assert task.queries[0].criteria['location']==city # Uncited state is not invented.
    assert task.queries[0].criteria['preferred_time']=='13:00'
    assert task.task_brief['unknown_fields']==[]
    assert {'location','preferred_time'}<={e['field'] for e in task.task_brief['field_evidence']}


async def test_recommendation_intro_can_carry_forward_user_requested_search_city(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Suggest restaurants in Phoenix')
    reply=message(database,user,sid,'Phoenix restaurant picks: NADU and other options.','assistant')
    current=message(database,user,sid,'Check NADU for tomorrow for 2 people')
    brief=await build(database,user,sid,database.one('SELECT * FROM messages WHERE id=?',(current,)),
        [{'domain':'dining','criteria':{'venue':'NADU'}}],'dining',BriefModel({'purpose':'Check the selected venue.',
            'parameters':[parameter('location','Phoenix, AZ',reply,'Phoenix restaurant picks')]}))
    assert brief['queries'][0]['criteria']['location']=='Phoenix'


def test_time_evidence_does_not_choose_between_multiple_unresolved_times():
    source={'id':1,'role':'user','created':time.time(),'content':'Check either 1 pm or 2 pm'}
    p=Parameter.model_validate(parameter('preferred_time','13:00',1,source['content']))
    assert checked_parameter(p,{'domain':'dining','criteria':{}},{1:source},source) is None


def test_city_alias_and_written_time_can_be_grounded_inside_full_sentences():
    source={'id':1,'role':'user','created':time.time(),'content':'Find restaurants in NYC for one pm'}
    query={'domain':'dining','criteria':{}}
    city=Parameter.model_validate(parameter('location','New York, NY',1,source['content']))
    clock=Parameter.model_validate(parameter('preferred_time','13:00',1,source['content']))
    assert checked_parameter(city,query,{1:source},source)=='New York'
    assert checked_parameter(clock,query,{1:source},source)=='13:00'


async def test_model_field_aliases_and_paraphrased_quotes_do_not_erase_request(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Suggest restaurants in Phoenix for dinner tonight')
    reply=message(database,user,sid,'Here are Phoenix dinner picks: NADU is an option.','assistant')
    current=message(database,user,sid,'check nadu availability for tmrw 1 pm for 2 people')
    rewritten='Check NADU availability for tomorrow at 1 pm for two people'
    fields=[parameter('venue','NADU',current,rewritten),parameter('city','Phoenix',reply,'Phoenix restaurant suggestions'),
        parameter('date','2030-01-11',current,rewritten),parameter('time','13:00',current,rewritten),
        parameter('party_size',2,current,rewritten)]
    task,_=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':'NADU','location':'Phoenix',
        'date':'2030-01-11','preferred_time':'13:00','party_size':2}}],'dining',
        {'purpose':'Check the selected restaurant.','parameters':fields})
    assert task.queries[0].criteria=={'venue':'NADU','location':'Phoenix','date':'2030-01-11','preferred_time':'13:00','party_size':2}
    assert task.task_brief['unknown_fields']==[]
    actual={r['id']:r['content'] for r in database.visible_messages(user,sid)}
    assert all(s['quote'].casefold() in actual[s['message_id']].casefold() for e in task.task_brief['field_evidence'] for s in e['sources'])


async def test_city_only_answer_keeps_venue_original_date_time_and_party(database,users):
    user=users[1]['id'];sid=database.new_session(user)
    original=message(database,user,sid,'check nadu availability for tmrw 1 pm for 2 people')
    message(database,user,sid,'Which city should I use for NADU?','assistant')
    current=message(database,user,sid,'Phoenix')
    rewritten='Check NADU for tomorrow at 1 pm for two people'
    fields=[parameter('venue','NADU',original,rewritten),parameter('city','Phoenix',current,'Phoenix'),
        parameter('date','2030-01-11',original,rewritten),parameter('time','13:00',original,rewritten),
        {'query_index':0,'field':'party_size','value':'2','sources':[
            {'message_id':original,'quote':rewritten},{'message_id':current,'quote':'Phoenix'}]}]
    task,_=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':'NADU','location':'Phoenix',
        'date':'2030-01-11','preferred_time':'13:00','party_size':2}}],'dining',
        {'purpose':'Complete the same availability request.','parameters':fields})
    assert task.queries[0].criteria=={'venue':'NADU','location':'Phoenix','date':'2030-01-11','preferred_time':'13:00','party_size':2}
    assert task.task_brief['unknown_fields']==[]


async def test_explicit_time_does_not_keep_an_older_dinner_restriction(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Suggest restaurants in Phoenix for dinner tonight')
    current=message(database,user,sid,'Check NADU tomorrow at 1 pm for two people')
    fields=[parameter('venue','NADU',current,'NADU'),parameter('location','Phoenix',first,'Phoenix'),
        parameter('date','2030-01-11',current,'tomorrow'),parameter('preferred_time','13:00',current,'1 pm'),
        parameter('party_size',2,current,'two people'),parameter('meal','dinner',first,'dinner')]
    task,_=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':'NADU'}}],'dining',
        {'purpose':'Check the selected restaurant at the new time.','parameters':fields})
    assert task.queries[0].criteria['preferred_time']=='13:00'
    assert 'meal' not in task.queries[0].criteria


def test_verified_fields_cannot_silently_turn_into_missing_user_input():
    from availability.task_brief import ensure_preserved
    brief={'parameters':[{'query_index':0,'domain':'dining','field':'location','value':'Phoenix','sources':[]}]}
    with pytest.raises(ValueError,match='Verified conversation fields were lost'):
        ensure_preserved(brief,[Query(domain='dining',criteria={'venue':'NADU'})])


async def test_incomplete_secondary_brief_preserves_grounded_primary_parameters(database,users):
    user=users[2]['id'];sid=database.new_session(user)
    message(database,user,sid,'Suggest restaurants in Phoenix for dinner tonight')
    message(database,user,sid,'Phoenix restaurant picks: NADU and other restaurants.','assistant')
    message(database,user,sid,'check nadu availability for tmrw 1 pm for 2 people')
    task,_=await dispatch(database,user,sid,[{'domain':'dining','criteria':{'venue':'NADU','location':'Phoenix',
        'date':'2030-01-11','preferred_time':'13:00','party_size':2}}],'dining',{'purpose':'Check the selected restaurant.','parameters':[]})
    assert task.queries[0].criteria=={'venue':'NADU','location':'Phoenix','date':'2030-01-11','preferred_time':'13:00','party_size':2}
    assert task.task_brief['unknown_fields']==[]


def test_structured_output_schema_constrains_field_names_and_accepts_known_aliases_locally():
    fields=set(Parameter.model_json_schema()['properties']['field']['enum'])
    assert {'location','preferred_time','check_in','check_out','rooms','guests'}<=fields
    assert not fields.intersection({'city','time','checkin','checkout'})
    assert Parameter.model_validate(parameter('city','Phoenix',1,'Phoenix')).field=='location'
    assert Parameter.model_validate(parameter('time','13:00',1,'1 pm')).field=='preferred_time'


@pytest.mark.parametrize('explicit_reuse',[False,True])
async def test_room_count_cannot_move_between_destinations_without_explicit_reuse(database,users,explicit_reuse):
    from personal_agent.knowledge.engine import KnowledgeService
    from test_active_context import Router
    user=users[0]['id'];sid=database.new_session(user)
    first=message(database,user,sid,'Plan Dubai hotels for two guests and one room')
    def routing(request):
        return {'context_ref':None,'topic':'Travel','scope':'topic','scope_kind':'topic','label':'Travel',
            'intent':'Dubai hotels','attributes':[{'key':'destination','kind':'constraint','value':'Dubai',
                'source_message':first,'quote':'Dubai'}],'source_message_ids':[first],'memory_needs':['Travel'],
            'standalone':True,'confidence':1.0,'reason':'Explicit destination.'}
    kernel=KnowledgeService(database,context_model=Router(routing))
    await kernel.acall('resolve_context',user,(sid,first))
    text='Find five-star New York hotels 2099-12-21 to 2099-12-30 for two people'
    if explicit_reuse:text+='; use the same room count as Dubai'
    current=message(database,user,sid,text)
    fields=[parameter('destination','New York',current,'New York'),
        parameter('check_in','2099-12-21',current,'2099-12-21 to 2099-12-30'),
        parameter('check_out','2099-12-30',current,'2099-12-21 to 2099-12-30'),
        parameter('guests',2,current,'two people'),parameter('stars',5,current,'five-star'),
        parameter('rooms',1,first,'one room')]
    task,_=await dispatch(database,user,sid,[{'domain':'hotels','criteria':{'destination':'New York',
        'check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5}}],'travel',
        {'purpose':'Find New York hotels.','parameters':fields})
    if explicit_reuse:assert task.queries[0].criteria['rooms']==1
    else:
        assert 'rooms' not in task.queries[0].criteria
        assert task.task_brief['unknown_fields'][0]['fields']==['rooms']


def test_citation_without_a_message_role_is_rejected_without_exception():
    source={'id':1,'content':'no reservation time was specified','created':time.time()}
    p=Parameter.model_validate(parameter('preferred_time','19:00',1,'no reservation time was specified'))
    assert checked_parameter(p,{'domain':'dining','criteria':{}},{1:source},source) is None


@pytest.mark.parametrize('token',['tmrw','tmr','tomorrow','2moro','day after tomorrow','in 3 days'])
def test_relative_dates_are_anchored_to_the_cited_turn(token):
    anchor=datetime(2030,1,10,18,tzinfo=timezone.utc).timestamp()
    days=2 if token=='day after tomorrow' else 3 if token=='in 3 days' else 1
    assert date_values(token,anchor,'date')=={'2030-01-'+str(10+days)}


def test_checkout_arithmetic_requires_explicit_start_and_duration():
    anchor=datetime(2030,1,10,18,tzinfo=timezone.utc).timestamp()
    sources={1:{'id':1,'created':anchor,'role':'user','content':'Check in 2099-06-10 for five nights'}}
    p=Parameter.model_validate(parameter('check_out','2099-06-15',1,'Check in 2099-06-10 for five nights'))
    query={'domain':'hotels','criteria':{}}
    assert checked_parameter(p,query,sources,sources[1])=='2099-06-15'
    p=p.model_copy(update={'value':'2099-06-17'})
    assert checked_parameter(p,query,sources,sources[1]) is None
    q=Query(domain='hotels',criteria={'check_out':'2099-06-15'})
    bind(q,[],[],proven_dates={'check_out'})
    assert q.criteria['check_out']=='2099-06-15'


def test_location_cannot_be_authorized_by_a_substring_of_another_city():
    source={'id':1,'role':'user','content':'Check hotels in Dallas','created':time.time()}
    p=Parameter.model_validate(parameter('destination','LA',1,'Dallas'))
    assert checked_parameter(p,{'domain':'hotels','criteria':{}},{1:source},source) is None


async def test_brief_cannot_cite_another_users_or_excluded_turns(database,users):
    user,other=[u['id'] for u in users[:2]]
    sid=database.new_session(user);other_session=database.new_session(other)
    foreign=message(database,other,other_session,'Find hotels in Tokyo for six guests')
    removed=message(database,user,sid,'Two rooms in Paris')
    database.execute("INSERT INTO context_exclusions(message_id,reason) VALUES(?,'withdrawn')",(removed,))
    current=message(database,user,sid,'Find a hotel')
    brief=await build(database,user,sid,database.one('SELECT * FROM messages WHERE id=?',(current,)),
        [{'domain':'hotels','criteria':{}}],'travel',BriefModel({'purpose':'Find hotel options.',
            'parameters':[parameter('guests',6,foreign,'six guests'),parameter('rooms',2,removed,'Two rooms')]}))
    assert brief['parameters']==[] and brief['queries'][0]['criteria']=={}


async def test_new_turn_during_brief_construction_prevents_stale_delegation(database,users):
    from personal_agent.steering import FollowupPending
    user=users[0]['id'];sid=database.new_session(user)
    current=message(database,user,sid,'Check restaurants tomorrow for two in Phoenix')
    class ChangedModel(BriefModel):
        async def ainvoke(self,messages):
            message(database,user,sid,'Actually make it Friday for four')
            return await super().ainvoke(messages)
    service=service_for(database,[AIMessage(content='Hi')]);service.engine.model=ChangedModel({'purpose':'Check restaurants.'})
    service.availability.check=AsyncMock()
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('changed-brief',?,?,'running',?)",(user,sid,time.time()))
    try:
        with pytest.raises(FollowupPending):await service.availability.delegate(user,'changed-brief',[{'domain':'dining','criteria':{}}],'dining')
        service.availability.check.assert_not_called()
    finally:await service.close();await service.engine.client.close()
