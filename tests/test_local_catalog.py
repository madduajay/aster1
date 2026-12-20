import pytest
from availability.catalog_cities import cities
from availability.local_catalog import LocalCatalog
from availability.local_tools import LocalTools


@pytest.fixture
def catalog(tmp_path):return LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[r for r in cities() if r['name'] in {'New York','Phoenix','Paris','London'}])


def test_catalog_covers_cities_and_has_reproducible_variety(catalog):
    coverage=catalog.coverage()
    assert coverage['cities']==4 and coverage['records']=={'dining':480,'hotels':320,'activities':240}
    assert len(cities())>=350
    first=catalog.call('dining_search_venues',{'location':'NYC','cuisine':'Indian','limit':20},'one')
    second=catalog.call('dining_search_venues',{'location':'New York','cuisine':'Indian','limit':20},'two')
    assert first['records']==second['records'] and len(first['records'])>10
    assert all(r['generated'] and 'Indian' in r['cuisine'] for r in first['records'])


def test_hotel_filters_and_private_quote_ownership(catalog):
    args={'destination':'Paris','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5,'amenities':['swimming_pool']}
    result=catalog.call('travel_search_rooms',args,'one');assert result['records']
    assert all(r['stars']==5 and 'swimming_pool' in r['amenities'] for r in result['records'])
    record=result['records'][0];assert record['total_price']==record['nightly_rate']*9
    assert catalog.call('travel_get_rate_rules',{'rate_id':record['rate_id']},'two')['status']=='not_found'
    assert catalog.call('travel_get_rate_rules',{'rate_id':record['rate_id']},'one')['records']


async def test_tools_never_default_missing_customer_criteria(catalog,tmp_path):
    broker=LocalTools(tmp_path,catalog=catalog)
    result=await broker.call('travel_search_rooms',{'destination':'New York'},'one')
    assert set(result['missing_fields'])=={'check_in','check_out','guests','rooms'}
    result=await broker.call('travel_search_flights',{'origin':'New York','destination':'Paris'},'one')
    assert set(result['missing_fields'])=={'departure_date','passengers','cabin'}
    result=await broker.call('dining_create_reservation',{'venue':'Semma','date':'2099-12-21','party_size':2,'preferred_time':'19:00'},'one')
    assert result['status']=='approval_required'


def test_local_flights_preserve_dates_cabin_counts_and_offer_ownership(catalog):
    p={'origin':'JFK','destination':'Paris','departure_date':'2099-12-21','return_date':'2099-12-30','passengers':2,'cabin':'business'}
    result=catalog.call('travel_search_flights',p,'one');assert result['records']
    record=result['records'][0]
    assert record['cabin']=='business' and record['passengers']==2 and record['return_date']=='2099-12-30'
    assert catalog.call('travel_get_flight',{'offer_id':record['id']},'two')['status']=='not_found'
    assert catalog.call('travel_get_baggage_policy',{'offer_id':record['id']},'one')['records'][0]['baggage_policy']
    direct=catalog.call('travel_search_flights',{**p,'connections':[]},'one')
    assert direct['records'] and all(not r['connections'] for r in direct['records'])
    assert all(r['return_departure'] and r['return_arrival'] for r in direct['records'])


def test_requested_room_type_and_meal_are_preserved(catalog):
    rooms=catalog.call('travel_search_rooms',{'destination':'Paris','check_in':'2099-12-21',
        'check_out':'2099-12-30','guests':2,'rooms':1,'room_type':'suite'},'one')
    assert rooms['records'] and all(r['room_type']=='Suite' for r in rooms['records'])
    tables=catalog.call('dining_check_availability',{'location':'New York','venue':'Semma',
        'date':'2099-12-21','party_size':2,'meal':'lunch'},'one')
    assert tables['available'] and all(t<'15:00' for r in tables['records'] for t in r['times'])
    none=catalog.call('dining_check_availability',{'location':'New York','venue':'Semma',
        'date':'2099-12-21','party_size':2,'meal':'lunch','preferred_time':'19:00'},'one')
    assert none['available'] is False


def test_nearby_dining_excludes_the_anchor_hotel_restaurant(catalog):
    result=catalog.call('dining_search_venues',{'location':'New York','near':{'name':'The St. Regis New York','destination':'New York'},'placement':'nearby','limit':20},'one')
    assert result['records']
    assert all(r['placement']=='nearby' and r.get('onsite_hotel')!='The St. Regis New York' for r in result['records'])


async def test_local_approval_is_bound_to_user_tool_and_arguments_and_is_idempotent(catalog,tmp_path):
    broker=LocalTools(tmp_path,catalog=catalog)
    p={'venue':'Semma','location':'New York','date':'2099-12-21','party_size':2,'preferred_time':'19:00'}
    proof=broker.security.action_proof('one','run','dining_create_reservation',p)
    result=await broker.call('dining_create_reservation',p,'one',proof)
    assert result['records'][0]['status']=='confirmed'
    assert await broker.call('dining_create_reservation',p,'one',proof)==result
    assert (await broker.call('dining_create_reservation',{**p,'party_size':3},'one',proof))['status']=='approval_required'
    assert (await broker.call('dining_create_reservation',p,'two',proof))['status']=='approval_required'
    bid=result['records'][0]['id']
    assert catalog.call('dining_get_reservation',{'reservation_id':bid},'two')['status']=='not_found'
    args={'reservation_id':bid}
    cancel=broker.security.action_proof('one','cancel','dining_cancel_reservation',args)
    assert (await broker.call('dining_cancel_reservation',args,'one',cancel))['records'][0]['status']=='cancelled'
