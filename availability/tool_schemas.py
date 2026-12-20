"""Typed MCP contracts shared by the server and its native LangChain tools."""
from functools import lru_cache
from typing import Any
from pydantic import ConfigDict,create_model
from .capabilities import CAPABILITIES,PARAMETERS

INTEGERS={'party_size','guests','adults','children','rooms','stars','passengers','limit'}
LISTS={'amenities','dietary_requirements','vibes','connections'}
COMMON={'limit','sort','context_id','data_mode','preferences','currency','budget','accessibility','near','radius','placement'}
FIELDS={
 'dining':{'location','country','venue','cuisine','neighborhood','date','preferred_time','party_size','dietary_requirements','vibes','seating','meal','reservation_id','watch_id'},
 'hotels':{'destination','location','country','hotel','check_in','check_out','guests','adults','children','child_ages','rooms','stars','amenities','brand','room_type','vibes','rate_id'},
 'flights':{'origin','destination','location','country','carrier','departure_date','return_date','passengers','cabin','offer_id','connections'},
 'activities':{'destination','location','activity_id','date','party_size','language'},
 'destinations':{'destination','location','country'},
 'cars':{'location','pickup_date','return_date','guests','room_type'},
 'transfers':{'origin','destination','date','party_size'},
 'travel':{'offer_id','booking_id','watch_id','destination','check_in','check_out','guests','rooms'},
}

@lru_cache(maxsize=None)
def parameter_model(name):
    cap=CAPABILITIES[name];fields={}
    for key in sorted((FIELDS[cap.domain]|COMMON|set(cap.required))&PARAMETERS):
        kind=int if key in INTEGERS else list[str]|str if key in LISTS else str
        if key=='child_ages':kind=list[int]
        elif key=='preferences':kind=list[dict[str,Any]]
        elif key=='near':kind=dict[str,Any]|str
        elif key in {'budget','radius'}:kind=float|str|dict[str,Any]
        fields[key]=(kind,... ) if key in cap.required else (kind|None,None)
    return create_model(name+'_Input',__config__=ConfigDict(extra='forbid'),**fields)


def schema(name):return parameter_model(name).model_json_schema()
