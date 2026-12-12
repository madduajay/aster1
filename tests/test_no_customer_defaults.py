from datetime import date
from availability.contracts import Query,criteria
from availability.preference_policy import bind
from personal_agent.travel_planning import DEFAULTS,trip_duration,itinerary_details


def test_unknown_inputs_remain_missing():
    assert DEFAULTS=={} and trip_duration('Plan a trip') is None
    assert itinerary_details('Plan a trip to Paris',date(2026,12,12),allow_defaults=True) is None
    c,missing=criteria('hotels',{'destination':'Paris'})
    assert set(missing)>={'check_in','check_out','guests','rooms'}
    assert not any(k in c for k in ('check_in','check_out','guests','rooms','stars'))
    c,missing=criteria('dining',{'venue':'Semma','location':'New York'})
    assert {'date','party_size'}<=set(missing) and 'date' not in c and 'party_size' not in c


def test_model_guesses_are_removed_and_known_preferences_applied():
    query=Query(domain='flights',criteria={'origin':'PHX','destination':'CDG','passengers':2,'cabin':'economy','departure_date':'2027-01-01'})
    bind(query,['Find flights to Paris'],[])
    assert not any(k in query.criteria for k in ('passengers','cabin','departure_date'))
    bind(query,['Find flights to Paris for three travelers on 2027-01-01'],[
        {'memory_key':'preference.travel.cabin','text':'I prefer business class flights.'}])
    assert query.criteria['passengers']==3 and query.criteria['cabin']=='business'


def test_new_hotel_stay_has_no_automatic_checkout():
    c,missing=criteria('hotels',{'destination':'Paris','check_in':'2027-01-01','guests':3,'rooms':2})
    assert missing==['check_out'] and 'check_out' not in c


def test_specific_group_preference_wins_over_an_unrelated_occasion():
    query=bind(Query(domain='dining'),['Find a restaurant'],[
        {'memory_key':'preference.dining.reservations','text':'I prefer a table for four.'},
        {'memory_key':'preference.dining.occasion','text':'I enjoy relaxed solo lunches.'}])
    assert query.criteria['party_size']==4
