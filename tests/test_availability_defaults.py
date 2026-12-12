import json
import time
from datetime import datetime,timezone

import pytest
from langchain_core.messages import AIMessage
from availability.contracts import criteria,CriteriaError,describe
from availability.targets import literal_hotels
from test_availability import service_for


class UserClock(datetime):
    @classmethod
    def now(cls,tz=None):return cls(2026,11,21,6,30,tzinfo=timezone.utc).astimezone(tz)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr('availability.contracts.datetime',UserClock)
    monkeypatch.setattr('personal_agent.config.TIMEZONE','America/Phoenix')


def test_unknown_customer_values_have_no_defaults(clock):
    dining,missing=criteria('dining',{'venue':'Peacock','location':'New York'})
    assert set(missing)=={'date','party_size'} and 'date' not in dining and 'party_size' not in dining
    hotel,missing=criteria('hotels',{'hotel':'Hyatt Grand Central'})
    assert set(missing)=={'check_in','check_out','rooms','guests'} and hotel=={'hotel':'Hyatt Grand Central'}
    flight,missing=criteria('flights',{'origin':'LAX','destination':'Paris','departure_date':'2026-12-03','cabin':'business'})
    assert missing==['passengers'] and 'passengers' not in flight and 'rooms' not in flight


def test_explicit_values_are_preserved_without_inventing_checkout(clock):
    hotel,missing=criteria('hotels',{'hotel':'Hyatt','check_in':'2026-12-03','guests':4,'rooms':2})
    assert missing==['check_out'] and 'check_out' not in hotel and hotel['guests']==4 and hotel['rooms']==2
    dining,_=criteria('dining',{'location':'New York','date':'2026-12-03','party_size':6})
    assert dining['date']=='2026-12-03' and dining['party_size']==6
    with pytest.raises(CriteriaError):criteria('hotels',{'hotel':'Hyatt','rooms':0})
    with pytest.raises(CriteriaError):criteria('dining',{'location':'New York','party_size':0})


@pytest.mark.parametrize('candidates',[[],['flights'],['flights from LA to Paris']])
def test_combined_request_never_binds_flights_as_hotel(candidates):
    text='can you check flights from LA to Paris on December 3rd to 21st for 2 people, business class and also check the hotel options'
    assert literal_hotels(text,candidates,hotel_domain=True)==[]


def test_flight_validation_never_asks_for_hotel_room_fields():
    result={'domain':'flights','criteria':{},'status':'needs_input','missing_fields':['rooms']}
    assert 'number of rooms' not in describe(result)


async def test_main_discards_guesses_and_binds_explicit_trip_details(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'user','Check business flights from LA to Paris December 3 to 21, 2099 for three people, two rooms and hotel options')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('defaults-run',?,?,'running',?)",(uid,sid,time.time()))
    service=service_for(database,[AIMessage(content='Hi')])
    try:
        task=service.availability.envelope(uid,'defaults-run',[
            {'domain':'flights','criteria':{'origin':'LAX','destination':'Paris','departure_date':'2099-12-03','return_date':'2099-12-21','cabin':'business','passengers':8}},
            {'domain':'hotels','criteria':{'hotel':'flights','destination':'Paris','rooms':5,'guests':8}}],'travel')
        flight,hotel=task.queries
        assert not task.requested_hotels and 'hotel' not in hotel.criteria
        assert flight.criteria['passengers']==3 and hotel.criteria['guests']==3 and hotel.criteria['rooms']==2
        assert hotel.criteria['check_in']=='2099-12-03' and hotel.criteria['check_out']=='2099-12-21'
    finally:await service.close();await service.engine.client.close()


async def test_unknown_trip_party_is_missing_until_explicitly_supplied(database,users):
    uid=users[0]['id'];sid=database.new_session(uid)
    database.message(uid,sid,'user','Plan New York December 1 to 3, 2099 with dining')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('trip-defaults',?,?,'running',?)",(uid,sid,time.time()))
    database.event('trip-defaults','trip_requested',{'criteria':{'start':'2099-12-01','end':'2099-12-03','location':'New York','party_size':0}})
    service=service_for(database,[AIMessage(content='Hi')])
    try:
        task=service.availability.envelope(uid,'trip-defaults',[{'domain':'dining','criteria':{}}],'dining')
        assert len(task.queries)==1 and 'party_size' not in task.queries[0].criteria
        database.message(uid,sid,'user','Actually for 4 people')
        task=service.availability.envelope(uid,'trip-defaults',[{'domain':'dining','criteria':{}}],'dining')
        assert all(q.criteria['party_size']==4 for q in task.queries)
    finally:await service.close();await service.engine.client.close()
