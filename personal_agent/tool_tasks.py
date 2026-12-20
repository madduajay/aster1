"""Registry-backed action proposals and lossless local parameter grounding.

This is a conservative parser, not a replacement for uncertain-field inference.
Any unconsumed word, ambiguous value, second domain or unsafe action leaves the
request with the existing model fallback. No user-specific rules live here.
"""
import json
import re
from functools import lru_cache

from availability.capabilities import CAPABILITIES
from .nlu_schema import Prediction

VERSION='tool-task-v3'
HEADS=('topics','intents','complexity','memory_required','memory_scopes','subagents','dialogue_act')
DOMAIN_TOPIC={'dining':'Dining','hotels':'Travel','flights':'Travel','activities':'Entertainment',
    'destinations':'Travel','cars':'Travel','transfers':'Travel','travel':'Travel'}
TOOL_DOMAIN={'dining':'dining','hotels':'hotels','flights':'flights','activities':'activities','destinations':'destinations'}
FAMILY_WORDS={'dining':r'\b(?:restaurants?|dining|dining venues?|cuisines?|menus?)\b',
    'hotels':r'\b(?:hotels?|resorts?|lodging|rooms?)\b',
    'flights':r'\b(?:flights?|airfares?|airports?)\b',
    'activities':r'\b(?:activities|attractions?|entertainment venues?)\b',
    'destinations':r'\b(?:destinations?|cities to visit)\b'}
UNSAFE=re.compile(r"\b(?:not|no|never|without|except|avoid|exclude|instead|don't|dont|book|reserve|cancel|modify|watch|monitor|buy|pay|plan|itinerary|compare|rank|explain|why|cheapest|best|only|unless)\b",re.I)
SYNTAX=set('please pls can could would you i we want need like some any find search show list look for give recommend in at on with of and the a an to from near around check out checkin checkout departure depart return date dates available availability options venues venue hotels hotel restaurants restaurant dining rooms room flights flight airfares airfare activities attractions destinations cities visit me us during till until starting ending between'.split())
SYNTAX.update('tell about more details describe menu menus amenities facilities reviews cuisines neighborhoods'.split())
DATE=re.compile(r'\b(?:\d{4}-\d{2}-\d{2}|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|today|tonight|tomorrow)\b',re.I)
NUM=r'(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)'
COUNT_WORDS={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,
    'nine':9,'ten':10,'eleven':11,'twelve':12,'thirteen':13,'fourteen':14,'fifteen':15,
    'sixteen':16,'seventeen':17,'eighteen':18,'nineteen':19,'twenty':20}
COUNT_NUMBER=r'(?:\d{1,3}|'+ '|'.join(COUNT_WORDS)+r')'
RESULT_NOUNS={'dining':r'restaurants?|dining venues?|venues?|options?|choices?',
    'hotels':r'hotels?|resorts?|options?|choices?',
    'flights':r'flights?|airfares?|options?|choices?',
    'activities':r'activities|attractions?|entertainment venues?|options?|choices?',
    'destinations':r'destinations?|cities|options?|choices?'}


def count_value(text):
    token=text.casefold()
    return int(token) if token.isdigit() else COUNT_WORDS.get(token)


def quantity_spans(text,entities,family):
    """A result count may precede supported filters, never occupancy or stars."""
    nouns=RESULT_NOUNS.get(family)
    if not nouns:return []
    found=[]
    for noun in re.finditer(r'\b(?:'+nouns+r')\b',text,re.I):
        tail=text[noun.end():]
        if re.match(r'\s+(?:rooms?|guests?|passengers?|seats?|tickets?)\b',tail,re.I):continue
        if re.fullmatch(r'options?|choices?',noun.group(),re.I):
            target=re.match(r'\s+(?:for\s+)?(hotels?|flights?|restaurants?|activities|destinations)\b',tail,re.I)
            if target and not re.fullmatch(nouns,target[1],re.I):continue
        for number in re.finditer(r'\b'+COUNT_NUMBER+r'\b',text[max(0,noun.start()-120):noun.start()],re.I):
            start=max(0,noun.start()-120)+number.start();end=start+len(number.group())
            if any(start<e['end'] and end>e['start'] for e in entities):continue
            gap=list(text[end:noun.start()])
            for entity in entities:
                left=max(end,entity['start']);right=min(noun.start(),entity['end'])
                if left<right:gap[left-end:right-end]=' '*(right-left)
            # Do not erase arbitrary adjectives, units, polarity or extra tasks.
            if re.sub(r'\b(?:different|nearby)\b','',''.join(gap),flags=re.I).strip():continue
            found.append((start,end));break
    return list(dict.fromkeys(found))


def explicit_count(text,family):
    values={count_value(e['text']) for e in spans(text,0,family) if e['type']=='quantity'}
    return next(iter(values)) if len(values)==1 else None


def options(tool):
    cap=CAPABILITIES[tool]
    return {tool:cap.description,
        'planning_or_reasoning':'Planning, comparing, explaining, dependent tasks or more than one requested operation',
        'other':'A different action, an unclear request or a missing interpretation'}


@lru_cache(maxsize=1)
def vocabulary():
    from availability.catalog_cities import cities,ALIASES
    from availability.local_catalog import CUISINES,BRANDS,AMENITIES,VIBES
    city_names={r['name'].casefold():r['name'] for r in cities()}
    for alias,value in ALIASES.items():
        if len(alias)>2:city_names[alias.casefold()]=value
    return {'city':city_names,'cuisine':CUISINES,'hotel_brand':BRANDS,
        'amenity':[v.replace('_',' ') for v in AMENITIES]+['pool','beachfront','ocean view'],
        'vibe':VIBES,'cabin':['economy','premium economy','business class','business','first class'],
        'room_type':['king room','twin room','suite','family room'],
        'dietary_requirement':['vegetarian','vegan','gluten free','halal','kosher'],
        'meal':['breakfast','lunch','dinner'],'seating':['indoor','outdoor']}


@lru_cache(maxsize=4)
def named_records(path):
    import sqlite3
    from pathlib import Path
    from availability.local_catalog import ANCHORS,norm
    names={}
    for city,groups in ANCHORS.items():
        for kind,values in groups.items():
            for value in values:names.setdefault(norm(value),set()).add('hotel' if kind=='hotels' else 'restaurant')
    if Path(path).exists():
        with sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True) as c:
            for name,kind in c.execute("SELECT name,kind FROM records WHERE kind IN ('dining','hotels')"):
                names.setdefault(norm(name),set()).add('hotel' if kind=='hotels' else 'restaurant')
    return names


def spans(text,mid,family):
    found=[]
    def add(kind,start,end):
        if any(start<e['end'] and end>e['start'] for e in found):return
        found.append({'type':kind,'text':text[start:end],'start':start,'end':end,
            'source_message':mid,'confidence':1.,'condition':'stated'})
    keys=({'dining':['cuisine','dietary_requirement','vibe','meal','seating'],
        'hotels':['hotel_brand','amenity','vibe','room_type'],'flights':['cabin']}.get(family,[]))
    from availability.locations import city_spans
    matches=[('city',start,end) for start,end,_ in city_spans(text)]
    from . import config
    from availability.local_catalog import norm
    names=named_records(str(config.RUNTIME/'dining-travel-catalog.sqlite'))
    words=list(re.finditer(r'[\w’]+',text))
    for i,first in enumerate(words):
        for last in words[i:i+14]:
            kinds=names.get(norm(text[first.start():last.end()]),set())
            expected='restaurant' if family=='dining' else 'hotel' if family=='hotels' else None
            if expected in kinds and len(kinds)==1:matches.append((expected,first.start(),last.end()))
    for kind in keys:
        for value in vocabulary()[kind]:
            pattern=re.escape(value).replace(r'\ ',r'[\s\-‐‑–]+')
            if kind=='dietary_requirement':pattern+=r'(?:[\s\-‐‑–]+friendly)?'
            for m in re.finditer(r'(?<!\w)'+pattern+r'(?!\w)',text,re.I):matches.append((kind,m.start(),m.end()))
    for kind,start,end in sorted(matches,key=lambda r:-(r[2]-r[1])):add(kind,start,end)
    if family=='flights':
        for e in found:
            if e['type']=='city':
                prefix=text[max(0,e['start']-8):e['start']]
                e['type']='origin' if re.search(r'\bfrom\s*$',prefix,re.I) else 'destination' if re.search(r'\bto\s*$',prefix,re.I) else 'city'
    for m in DATE.finditer(text):
        prefix=text[max(0,m.start()-20):m.start()]
        kind='date'
        if family=='hotels':
            kind='check_out' if re.search(r'(?:check[ -]?out|until|till|to)\s*$',prefix,re.I) else 'check_in' if re.search(r'(?:check[ -]?in|from)\s*$',prefix,re.I) else 'date'
        if family=='flights':kind='return_date' if re.search(r'\breturn(?:ing)?\s*$',prefix,re.I) else 'departure_date'
        add(kind,m.start(),m.end())
    for kind,pattern in [('star_rating',r'\b(?:[1-5]|one|two|three|four|five)[ -]stars?\b'),
        ('rooms',r'\b'+NUM+r'\s+rooms?\b'),
        ('party_size' if family=='dining' else 'passengers' if family=='flights' else 'adults',
            r'\b'+NUM+r'\s+(?:people|persons?|guests?|adults?|diners?|passengers?|travelers?)\b'),
        ('time',r'\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b'),
        ('budget',r'\$\s*\d+(?:\.\d{1,2})?')]:
        for m in re.finditer(pattern,text,re.I):add(kind,m.start(),m.end())
    for start,end in quantity_spans(text,found,family):add('quantity',start,end)
    return sorted(found,key=lambda e:e['start'])


def nominate(text,family,entities):
    if family=='dining':
        if re.search(r'\bcuisines\b',text,re.I):return 'dining_list_cuisines'
        if re.search(r'\bneighborhoods\b',text,re.I):return 'dining_list_neighborhoods'
        if re.search(r'\bmenu\b',text,re.I):return 'dining_get_menu'
        if re.search(r'\b(?:availability|available|slots?|tables?)\b',text,re.I):return 'dining_check_availability'
        if any(e['type']=='restaurant' for e in entities):return 'dining_get_venue'
        return 'dining_search_venues'
    if family=='hotels':
        if any(e['type']=='hotel' for e in entities):
            if re.search(r'\b(?:amenities|facilities)\b',text,re.I):return 'travel_get_hotel_amenities'
            if re.search(r'\breviews?\b',text,re.I):return 'travel_get_hotel_reviews'
            if re.search(r'\b(?:details|describe|more|about)\b',text,re.I):return 'travel_get_hotel'
        return 'travel_search_rooms' if any(e['type'] in {'check_in','check_out','date'} for e in entities) or re.search(r'\b(?:availability|check[ -]?(?:in|out))\b',text,re.I) else 'travel_get_hotel' if any(e['type']=='hotel' for e in entities) else 'travel_search_hotels'
    return {'flights':'travel_search_flights','activities':'travel_search_activities','destinations':'travel_search_destinations'}[family]


def propose(db,user,session,current,sources):
    text=current['content'];families=[k for k,p in FAMILY_WORDS.items() if re.search(p,text,re.I)]
    if families==['hotels'] and not re.search(r'\b(?:hotels?|resorts?|lodging|show|find|search|list)\b',text,re.I):families=[]
    # "hotel with restaurant" is an amenity, while a requested restaurant list
    # is a second task. Unclear mixed requests are never silently shortened.
    if families==['dining','hotels'] and re.search(r'\bwith (?:a )?restaurant\b',text,re.I):families=['hotels']
    dialogue='standalone_request';prior=None
    if not families:
        if db is None:return None
        row=db.one('''SELECT a.message_id FROM prompt_analysis a JOIN messages m ON m.id=a.message_id
            WHERE a.user_id=? AND a.session_id=? AND m.id<? ORDER BY m.id DESC LIMIT 1''',(user,session,current['id']))
        from .nlu_schema import stored
        old=(stored(db,user,session,row['message_id']) or {}) if row else {}
        prior=old.get('tool_task')
        visible={m['id'] for m in db.visible_messages(user,session) if m['id']<=current['id']}
        if old.get('accepted') and prior and prior.get('action_status')=='resolved' and prior.get('source_message_id') in visible and prior.get('bounded'):
            family=prior['domain'];entities=spans(text,current['id'],family)
            # Only a reply consisting entirely of known parameters may inherit
            # a task. Topic switches and free text retain model interpretation.
            if entities:families=[family];dialogue='clarification_answer'
    if len(families)!=1:return None
    family=families[0];entities=spans(text,current['id'],family)
    masked=list(text)
    for e in entities:masked[e['start']:e['end']]=' '*(e['end']-e['start'])
    remaining=''.join(masked)
    unknown=[{'text':m.group(),'start':m.start(),'end':m.end()} for m in re.finditer(r"[\w'-]+",remaining) if m.group().casefold() not in SYNTAX]
    if UNSAFE.search(text):unknown.append({'text':'action, polarity or reasoning requires interpretation'})
    if re.search(r'\b(?:i|we)\s+(?:like|love|prefer|usually|always)\b',text,re.I):unknown.append({'text':'preference statement requires interpretation'})
    if family!='flights' and len({e['text'].casefold() for e in entities if e['type']=='city'})>1:unknown.append({'text':'multiple places'})
    if family=='flights' and any(e['type']=='city' for e in entities):unknown.append({'text':'route direction needs interpretation'})
    if any(e['type']=='date' for e in entities) and family=='hotels':unknown.append({'text':'stay date role needs interpretation'})
    for kind in {'check_in','check_out','date','departure_date','return_date','rooms','adults','party_size','passengers','star_rating','cuisine','hotel_brand','cabin','budget','quantity'}:
        if len({e['text'].casefold() for e in entities if e['type']==kind})>1:unknown.append({'text':'multiple values for '+kind})
    if any(e['type']=='quantity' and not 1<=count_value(e['text'])<=100 for e in entities):
        unknown.append({'text':'requested result count exceeds the supported tool limit'})
    if not entities and dialogue!='standalone_request':return None
    operation=bool(re.search(r'\b(?:details|describe|more|about|amenities|facilities|reviews?|menu|availability|available)\b',text,re.I))
    tool=prior['action'] if dialogue=='clarification_answer' and not operation else nominate(text,family,entities)
    cap=CAPABILITIES[tool]
    entity_specific=any(e['type'] in {'restaurant','hotel'} for e in entities)
    prior_facts=None
    if dialogue=='clarification_answer':
        prior_facts={'action':prior['action'],'source_message_id':prior['source_message_id'],
            'source_message_ids':prior.get('source_message_ids',[prior['source_message_id']]),
            'parameters':{k:v for k,v in prior.get('parameters',{}).items() if k not in {'preferences','context_id'}}}
    return {'schema_version':VERSION,'action':tool,'domain':family,'topic':DOMAIN_TOPIC[cap.domain],
        'required_parameters':list(cap.required),'mutation':cap.mutation,'entities':entities,
        'source_message_id':current['id'],'source_message_ids':[current['id']],
        'dialogue_act':dialogue,'bounded':not unknown,'unresolved':unknown,'prior_task':prior_facts,
        'context_policy':{'scopes':['entity_context'] if entity_specific else ['user_context'],'authority':'capability_registry'},
        'parameter_backend':'shared_grounded_parser','candidate_options':options(tool)}


def prediction(task,score):
    availability=task['action'] in {'travel_search_rooms','travel_search_flights','dining_check_availability'}
    intents=['check_availability'] if availability else ['recommend']
    scopes=task['context_policy']['scopes']
    p=Prediction(topics=[task['topic']],intents=intents,complexity='low',memory_required=bool(scopes),
        memory_scopes=scopes,subagents=[],dialogue_act=task['dialogue_act'],
        confidence={k:score for k in HEADS},entities=task['entities'])
    raw={k:[{'label':v,'confidence':score} for v in getattr(p,k)] if isinstance(getattr(p,k),list)
        else {'label':('yes' if p.memory_required else 'no') if k=='memory_required' else getattr(p,k),'confidence':score} for k in HEADS}
    raw['subagents']=[{'label':'none','confidence':score}]
    raw['_conversation_context']=task['dialogue_act']!='standalone_request'
    raw['_derived_fields']={k:'validated_capability_action' for k in HEADS}
    raw['_capability_action']=task['action']
    return p,raw
