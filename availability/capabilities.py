"""Dining/Travel tool contracts shared by MCP and the System 1 router."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Capability:
    name:str
    domain:str
    description:str
    required:tuple[str,...]=()
    mutation:bool=False


CAPABILITIES={c.name:c for c in [
    Capability('catalog_search_cities','destinations','List supported cities and tourist destinations, optionally filtered by location or country.'),
    Capability('dining_list_cuisines','dining','List cuisine categories available in the local catalog.'),
    Capability('dining_list_neighborhoods','dining','List dining neighborhoods in a supported city.',('location',)),
    Capability('dining_search_venues','dining','Find dining venues using location, cuisine, neighborhood, atmosphere, dietary and price filters.',('location',)),
    Capability('dining_get_venue','dining','Get provider-backed details of a specific dining venue.',('venue',)),
    Capability('dining_get_menu','dining','Get a venue menu and provider-published dietary information.',('venue',)),
    Capability('dining_check_availability','dining','Check simulated local table availability for a venue, date and party size.',('venue','location','date','party_size')),
    Capability('dining_list_reservations','dining','List the authenticated user’s dining reservations.'),
    Capability('dining_get_reservation','dining','Get one authenticated user-owned reservation.',('reservation_id',)),
    Capability('dining_create_reservation','dining','Create a reservation after explicit transaction approval.',('venue','date','party_size','preferred_time'),True),
    Capability('dining_modify_reservation','dining','Modify a user-owned reservation after transaction approval.',('reservation_id',),True),
    Capability('dining_cancel_reservation','dining','Cancel a user-owned reservation after transaction approval.',('reservation_id',),True),
    Capability('dining_watch_availability','dining','Register an explicitly requested table-opening watch.',('venue','location','date','party_size'),True),
    Capability('dining_cancel_watch','dining','Cancel a user-owned availability watch.',('watch_id',),True),
    Capability('dining_get_watch','dining','Inspect a user-owned local watch.',('watch_id',)),
    Capability('travel_search_hotels','hotels','Discover hotels with destination, star rating, amenities, brand, budget and location filters.',('destination',)),
    Capability('travel_get_hotel','hotels','Get provider-backed details of a specific hotel.',('hotel',)),
    Capability('travel_search_rooms','hotels','Get room availability and rates for explicit stay dates and occupancy.',('destination','check_in','check_out','guests','rooms')),
    Capability('travel_get_hotel_amenities','hotels','Get published hotel facilities and amenities.',('hotel',)),
    Capability('travel_get_hotel_reviews','hotels','Get provider-supplied hotel review records.',('hotel',)),
    Capability('travel_get_rate_rules','hotels','Get cancellation, refund, payment and rate conditions.',('rate_id',)),
    Capability('travel_search_flights','flights','Find flight offers for an explicit route, date, passengers and cabin.',('origin','destination','departure_date','passengers','cabin')),
    Capability('travel_get_flight','flights','Get one provider flight offer.',('offer_id',)),
    Capability('travel_get_fare_rules','flights','Get fare change, refund and ticket conditions.',('offer_id',)),
    Capability('travel_get_baggage_policy','flights','Get baggage allowance for a specific provider flight offer.',('offer_id',)),
    Capability('travel_list_airports','flights','Find airports serving an explicitly supplied city.',('location',)),
    Capability('travel_search_activities','activities','Find destination activities and attractions from provider inventory.',('destination',)),
    Capability('travel_get_activity','activities','Get details of an activity.',('activity_id',)),
    Capability('travel_search_cars','cars','Find rental cars for explicit pickup and return details.',('location','pickup_date','return_date')),
    Capability('travel_search_transfers','transfers','Find transfers for an explicit origin and destination.',('origin','destination')),
    Capability('travel_get_destination','destinations','Get provider destination information.',('destination',)),
    Capability('travel_search_destinations','destinations','Browse supported destinations with optional country or location filters.'),
    Capability('travel_list_hotel_brands','hotels','List hotel brands in the local catalog.'),
    Capability('travel_list_bookings','travel','List authenticated user-owned travel bookings.'),
    Capability('travel_get_booking','travel','Get one authenticated user-owned travel booking.',('booking_id',)),
    Capability('travel_create_booking','travel','Book a selected provider offer after explicit transaction approval.',('offer_id',),True),
    Capability('travel_modify_booking','travel','Modify a user-owned booking after transaction approval.',('booking_id',),True),
    Capability('travel_cancel_booking','travel','Cancel a user-owned booking after transaction approval.',('booking_id',),True),
    Capability('travel_watch_availability','travel','Watch an explicitly requested provider offer.',('offer_id',),True),
    Capability('travel_cancel_watch','travel','Cancel a user-owned travel watch.',('watch_id',),True),
    Capability('travel_get_watch','travel','Inspect a user-owned local watch.',('watch_id',)),
]}

# Extra supported filters are forwarded intact. Unsupported constraints must
# never silently disappear merely because a fast route was selected.
PARAMETERS={'location','destination','origin','country','venue','hotel','carrier','cuisine','neighborhood',
    'date','preferred_time','party_size','check_in','check_out','guests','adults','children','child_ages',
    'rooms','stars','departure_date','return_date','passengers','cabin','amenities','dietary_requirements',
    'vibes','budget','currency','brand','room_type','seating','meal','accessibility','near','radius',
    'limit','sort','placement','reservation_id','booking_id','watch_id','offer_id','rate_id','activity_id',
    'pickup_date','language','context_id','data_mode','preferences','connections'}

DISCOVERY_FILTERS={'dining':{'dietary_requirements','vibes','seating','limit'},
    'hotels':{'amenities','vibes','limit'},'flights':{'limit'}}


def check_parameters(capability,parameters):
    if not isinstance(parameters,dict) or set(parameters)-PARAMETERS:raise ValueError('Unsupported tool parameters')
    if any(k in parameters and parameters[k] in (None,'') for k in capability.required):
        return [k for k in capability.required if not parameters.get(k)]
    missing=[k for k in capability.required if not parameters.get(k)]
    for k in ('party_size','guests','adults','children','rooms','stars','passengers','limit'):
        if k in parameters and (type(parameters[k]) is not int or parameters[k]<int(k!='children')):
            raise ValueError('Invalid '+k)
    if parameters.get('stars',1)>5:raise ValueError('Invalid stars')
    if 'connections' in parameters and (not isinstance(parameters['connections'],list) or any(not isinstance(v,str) for v in parameters['connections'])):raise ValueError('Invalid connections')
    if 'cabin' in parameters and parameters['cabin'] not in {'economy','premium economy','business','first class'}:
        raise ValueError('Unknown cabin')
    from datetime import date
    for k in ('date','check_in','check_out','departure_date','return_date','pickup_date'):
        if k in parameters:date.fromisoformat(parameters[k])
    if parameters.get('check_in') and parameters.get('check_out') and parameters['check_out']<=parameters['check_in']:
        raise ValueError('Checkout must follow check-in')
    if parameters.get('departure_date') and parameters.get('return_date') and parameters['return_date']<parameters['departure_date']:
        raise ValueError('Return cannot precede departure')
    return missing
