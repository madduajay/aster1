"""Shared source-grounded task parameters for classification and execution."""
import json
import re

ENTITY_FIELDS={'city':'location','country':'country','neighborhood':'neighborhood','restaurant':'venue',
    'hotel':'hotel','hotel_brand':'brand','airline':'carrier','airport':'destination','origin':'origin',
    'destination':'destination','cuisine':'cuisine','check_in':'check_in','check_out':'check_out',
    'departure_date':'departure_date','return_date':'return_date','date':'date','time':'preferred_time',
    'amenity':'amenities','dietary_requirement':'dietary_requirements','allergy':'dietary_requirements',
    'vibe':'vibes','seating':'seating','meal':'meal','budget':'budget','currency':'currency','room_type':'room_type',
    'accessibility':'accessibility','star_rating':'stars','rooms':'rooms','party_size':'party_size',
    'adults':'guests','passengers':'passengers','cabin':'cabin','quantity':'limit'}
COLLECTIONS={'amenities','dietary_requirements','vibes','accessibility'}
AMENITY_ALIASES={'pool':'swimming_pool','swimming pool':'swimming_pool','swimming pools':'swimming_pool',
    'sea view':'sea_view','sea views':'sea_view','ocean view':'sea_view','beachfront':'beach_access',
    'near sea beach':'beach_access','beach access':'beach_access','fitness center':'gym'}


def normalized_filter(field,value):
    if field=='amenities':return AMENITY_ALIASES.get(value.casefold(),value.casefold().replace(' ','_'))
    if field=='dietary_requirements':
        value=re.sub(r'[\-‐‑–]+',' ',value.casefold())
        return re.sub(r'\s+friendly$','',' '.join(value.split()))
    if field=='vibes':return re.sub(r'[\-‐‑–]+',' ',value.casefold())
    return value


def discovery_filter_evidence(task):
    """Immutable explicit filters from a complete, source-grounded task."""
    if not task or not task.get('bounded'):return {},[]
    from availability.capabilities import DISCOVERY_FILTERS
    from .tool_tasks import count_value
    allowed=DISCOVERY_FILTERS.get(task['domain'],set());values={};evidence=[]
    for entity in task['entities']:
        field=ENTITY_FIELDS.get(entity['type'])
        if field not in allowed:continue
        value=count_value(entity['text']) if field=='limit' else normalized_filter(field,entity['text'])
        if field in COLLECTIONS:
            values.setdefault(field,[])
            if value not in values[field]:values[field].append(value)
        else:values[field]=value
        evidence.append({'field':field,'sources':[{'message_id':entity['source_message'],'quote':entity['text']}]})
    return values,evidence


def parameters_for(db,user,session,context,domain):
    """Use source-checked spans and the current task's owned conversation state."""
    from availability.contracts import Query
    from availability.preference_policy import bind
    from availability.task_brief import date_values
    analysis=context['turn_analysis'];current=context['current_user_message']
    visible={m['id']:m for m in db.visible_messages(user,session) if m['id']<=current['id']}
    resolved=context.get('active_context') or {};source_ids=set(resolved.get('source_message_ids',[]))|{current['id']}
    for row in context.get('active_request_messages',[]):source_ids.add(row['id'])
    from .harness_turns import previous_task
    prior=previous_task(context,domain)
    if context.get('execution_architecture')!='deepagent_system1_v2':
        previous=db.one('''SELECT e.payload FROM events e JOIN runs r ON r.id=e.run_id
            WHERE r.user_id=? AND r.session_id=? AND e.kind IN ('system1_execution','system1_gate')
            AND json_extract(e.payload,'$.domain')=? ORDER BY e.id DESC LIMIT 1''',(user,session,domain))
        prior=json.loads(previous['payload']) if previous else prior
    if prior and prior.get('source_message_id') not in visible:prior=None
    if prior and set(prior.get('source_message_ids',[]))-set(visible):prior=None
    p={};evidence=[];unknown=[]
    followup=analysis['prediction'].get('dialogue_act') in {'follow_up','clarification_answer','correction','acknowledgement','topic_return'}
    if followup and prior:
        # The context resolver, not a loose keyword match, bounds inheritance.
        same=prior.get('context_id')==resolved.get('context_id')
        if same:
            p.update(prior.get('parameters',{}));source_ids.update(prior.get('source_message_ids',[]))
            if prior.get('selected_entity'):p['venue' if domain=='dining' else 'hotel']=prior['selected_entity']
            selected=[r for r in prior.get('result',{}).get('records',[]) if r.get('name')==prior.get('selected_entity')]
            if len(selected)==1 and selected[0].get('city'):
                p.setdefault('location' if domain=='dining' else 'destination',selected[0]['city'])
                evidence.append({'field':'location' if domain=='dining' else 'destination',
                    'source_kind':'local_catalog_entity','record_id':selected[0]['id']})
        elif resolved.get('topic','').casefold()==('dining' if domain=='dining' else 'travel'):
            # A selected venue/property has its own durable context. Task dates
            # and counts can still come from this same conversation, with their
            # original source IDs; do not import the old entity or its city.
            carry={'date','party_size','preferred_time','meal'} if domain=='dining' else {'check_in','check_out','guests','rooms','departure_date','return_date','passengers','cabin'}
            p.update({k:v for k,v in prior.get('parameters',{}).items() if k in carry})
            source_ids.update(prior.get('source_message_ids',[]))
    selection=re.search(r'\b(first|second|third|fourth|fifth)\b',current['content'],re.I)
    if prior and selection and domain in {'dining','hotels'}:
        options=prior.get('result',{}).get('records',[])
        index=['first','second','third','fourth','fifth'].index(selection[1].casefold())
        if index<len(options):
            chosen=options[index];p['venue' if domain=='dining' else 'hotel']=chosen['name']
            p['location' if domain=='dining' else 'destination']=chosen.get('city') or chosen.get('destination')
            source_ids.add(prior['source_message_id'])
    for entity in sorted(analysis['prediction'].get('entities',[]),key=lambda e:e['source_message']):
        source=visible.get(entity['source_message'])
        if not source or source['role']!='user' or source['content'][entity['start']:entity['end']]!=entity['text']:continue
        if entity['source_message']!=current['id'] and entity['source_message'] not in source_ids:continue
        if entity.get('condition','stated')!='stated':unknown.append(entity);continue
        field=ENTITY_FIELDS.get(entity['type'])
        if field is None:
            if entity['type'] not in {'person','organization'}:unknown.append(entity)
            continue
        value=entity['text']
        if field in {'location','destination','origin'}:
            from availability.locations import canonical_location
            value=canonical_location(value) or value
        if field in {'stars','rooms','party_size','guests','passengers','limit'}:continue # Ground counts below, without model normalization.
        if field in {'date','check_in','check_out','departure_date','return_date'}:
            values=date_values(value,source['created'],field)
            if len(values)!=1:unknown.append(entity);continue
            value=next(iter(values))
        if field=='preferred_time':
            from availability.contracts import local_time
            try:value=local_time(value)
            except ValueError:unknown.append(entity);continue
        if field=='budget':
            values=re.findall(r'\d+(?:\.\d+)?',value)
            if len(values)!=1:unknown.append(entity);continue
            value=float(values[0])
        if field in COLLECTIONS:
            value=normalized_filter(field,value);p.setdefault(field,[])
            if value not in p[field]:p[field].append(value)
        elif field in p and entity['source_message']==current['id'] and field in {'location','destination','origin'} and p[field]!=value:
            # A new explicit current value can replace inherited state. Multiple
            # current destinations are a planning task, never silently merged.
            current_values=[e['text'] for e in analysis['prediction']['entities'] if ENTITY_FIELDS.get(e['type'])==field and e['source_message']==current['id']]
            if len(set(current_values))>1:unknown.append(entity);continue
            p[field]=value
        else:p[field]=value
        evidence.append({'field':field,'source_message_id':source['id'],'quote':entity['text']})
    texts=[visible[mid]['content'] for mid in sorted(source_ids,reverse=True) if mid in visible and visible[mid]['role']=='user']
    text=current['content']
    if domain in {'hotels','flights','activities'} and p.get('location') and not p.get('destination'):p['destination']=p.pop('location')
    if domain=='dining' and p.get('destination') and not p.get('location'):p['location']=p.pop('destination')
    if domain in {'dining','hotels','flights'}:
        q=Query(domain=domain,criteria={k:v for k,v in p.items() if k in {'venue','hotel','carrier','location','destination','origin','date','check_in','check_out','departure_date','return_date','preferred_time','party_size','guests','rooms','stars','passengers','cabin','meal','cuisine'}})
        preferences=[n for n in context.get('shared_memory',{}).get('notes',[]) if n.get('kind')=='preference' and n.get('memory_key')]
        q=bind(q,texts,preferences,dates_known=True)
        p.update(q.criteria)
        span=(context.get('travel_date_resolution') or {}).get('span')
        if domain=='hotels' and span:
            if span.get('start'):p['check_in']=span['start']
            if span.get('end'):p['check_out']=span['end']
        # A date entity alone may represent a dining follow-up, but never infer
        # a hotel checkout or room/party count from it.
        if domain=='dining' and 'date' not in p:
            values=date_values(text,visible[current['id']]['created'],'date')
            if len(values)==1:p['date']=next(iter(values))
    # A pool mentioned explicitly is not dependent on successful entity recall.
    if domain=='hotels' and re.search(r'\b(?:swimming pool|pool)\b',text,re.I):
        if re.search(r'\b(?:no|without|not|exclude|avoid)\b',text,re.I):unknown.append({'text':'pool polarity'})
        else:p['amenities']=list(dict.fromkeys([*p.get('amenities',[]),'swimming_pool']))
    from .tool_tasks import explicit_count
    count=explicit_count(text,domain)
    if count is not None:p['limit']=count
    from .recommendations import preference_brief
    brief=preference_brief(context,'dining' if domain=='dining' else 'travel') if domain!='activities' else None
    if brief:p['preferences']=[{'text':n['text'],'memory_key':n.get('memory_key')} for n in brief['preferences']]
    return p,evidence,unknown,sorted(source_ids)

