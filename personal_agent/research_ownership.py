"""One research owner for each requested domain; no provider calls here."""
from typing import Literal
from pydantic import BaseModel,Field,ConfigDict


class SpecialistResearch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    domain:Literal['dining','hotels','flights']
    goal:str=Field(min_length=1,max_length=800)


def ownership(decision):
    if decision.dining_booking or decision.travel_intent=='execute' or decision.browser_research or decision.research_surface=='website':
        return {},decision.main_research_topics, set()
    goals={task.domain:task.goal for task in decision.specialist_research}
    exploring=decision.travel_intent in {'explore','compare'}
    if decision.recommendation_domain=='dining' or decision.dining_availability and not exploring:
        goals.setdefault('dining','Research the requested restaurants and their relevant details.')
    if decision.travel_availability or decision.hotel_nearby_dining or decision.recommendation_domain=='travel' or decision.travel_intent in {'explore','compare'}:
        if not any(d in goals for d in ('hotels','flights')):goals['hotels']='Research the requested travel and hotel options.'
    main=list(decision.main_research_topics)
    if decision.trip_itinerary and not exploring and not main:main=['Research sightseeing and entertainment for the itinerary in '+(decision.trip_destination or 'the destination explicitly identified in the conversation')+'.']
    available=set(decision.availability_domains) if decision.availability_domains is not None else (
        set() if exploring else ({'dining'} if decision.dining_availability else set())|({'hotels','flights'} if decision.travel_availability else set()))
    if decision.hotel_nearby_dining and not decision.trip_itinerary:available.discard('dining')
    return goals,main,available
