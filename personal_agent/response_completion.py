"""Finish only explicitly covered, fully validated lookup results."""
from availability.contracts import leaves
import re
import json


def narrative_requested(text):
    return bool(re.search(r'\b(?:why|how|which|compare|comparison|rank|ranking|explain|evaluate|describe|analy[sz]e|pros|cons|tradeoffs?|versus|vs|best|tell|suggest|recommend|plan|itinerary|book|reserve|cancel|write|create|make|calculate|summari[sz]e)\b',text,re.I))


def simple_lookup_request(text):
    """Conservative fallback for a router omitting its optional coverage flag.

    These verbs request lookup outputs; narrative and action requests keep the
    full path. Domain coverage and all validation are checked separately.
    """
    remaining=re.sub(r'\band\s+(?:check\s*[- ]?out|checkout|return(?:ing)?(?:\s+on)?)\b','',text,flags=re.I)
    if re.search(r'\b(?:and|also|plus|then)\b',remaining,re.I):return False
    return bool(re.match(r'^\s*(?:(?:please|can you|could you|would you)\s+)*(?:show|find|list|search|check)\b',text,re.I)) and not narrative_requested(text)


def phase_results(db,run):
    floor=db.one("SELECT COALESCE(MAX(id),0) n FROM events WHERE run_id=? AND kind='response_reset'",(run,))['n']
    return [json.loads(r['payload']) for r in db.rows("SELECT payload FROM events WHERE run_id=? AND kind='availability_result' AND id>? ORDER BY id",(run,floor))]


def completion_event(db,run,message):
    return db.one("SELECT id FROM events WHERE run_id=? AND kind='canonical_response_ready' AND json_extract(payload,'$.source_message_id')=? AND id>(SELECT COALESCE(MAX(id),0) FROM events WHERE run_id=? AND kind='response_reset') LIMIT 1",(run,message,run))


def complete_lookup(groups,expected):
    if not expected or not groups:return False
    if any(r.get('status')!='completed' for group in groups for r in group.get('results',[])):return False
    records=[r for group in groups for r in leaves(group.get('results',[]))]
    if not records or not expected.issubset({r.get('domain') for r in records}):return False
    if any(r.get('status')!='completed' or r.get('missing_fields') for r in records):return False
    for group in groups:
        for section in group.get('response_sections',[]):
            if section.get('status') not in {None,'completed'}:return False
    return True


def lookup_draft_update(db,user,session,run,message):
    """Copy proven lookup inputs to a draft without generating another plan.

    This changes no preference or user selection. The existing draft update
    validator remains authoritative; uncertain/conflicting inputs keep the
    model path. Saved preferences must not become confirmed user statements.
    """
    from .travel_planning import ConfirmedDetail,DraftUpdate,Destination,grounded_detail
    from .sources import evidence_sources
    from availability.task_brief import Parameter,Citation,checked_parameter
    mapping={'destination':'destination','origin':'origin','check_in':'start_date','departure_date':'start_date',
        'check_out':'end_date','return_date':'end_date','guests':'travelers','passengers':'travelers',
        'rooms':'rooms','cabin':'cabin','stars':'hotel_quality'}
    visible={m['id']:m for m in db.visible_messages(user,session) if m['id']<=message}
    current=visible.get(message)
    if not current:return None
    floor=db.one("SELECT COALESCE(MAX(id),0) n FROM events WHERE run_id=? AND kind='response_reset'",(run,))['n']
    events=db.rows("SELECT payload FROM events WHERE run_id=? AND kind='delegation_task_brief' AND id>? ORDER BY id",(run,floor))
    confirmed={}
    for event in events:
        event=json.loads(event['payload']);brief=event.get('brief',{})
        if event.get('role')!='travel':continue
        if event.get('failure') or brief.get('validation_errors')!=[] or brief.get('unknown_fields')!=[]:return None
        queries=event.get('queries',[])
        for row in brief.get('field_evidence',[]):
            field=row.get('field');index=row.get('query_index',-1)
            if field not in mapping or not 0<=index<len(queries):continue
            query=queries[index];value=query.get('criteria',{}).get(field)
            if value is None:continue
            for source in sorted(row.get('sources',[]),key=lambda s:s['message_id'],reverse=True):
                original=visible.get(source['message_id'])
                if not original or original['role']!='user' or source['quote'].casefold() not in original['content'].casefold():continue
                parameter=Parameter(query_index=index,field=field,value=str(value),sources=[Citation(**source)])
                if checked_parameter(parameter,query,visible,current) is None:continue
                item=ConfirmedDetail(field=mapping[field],value=value,source_message_id=original['id'],evidence=source['quote'])
                if not grounded_detail(item):continue
                previous=confirmed.get(item.field)
                if previous and previous.value!=item.value:return None
                confirmed[item.field]=item;break
    if not confirmed:return None
    allowed={s['url'] for s in evidence_sources(db,run)}
    destinations=[];seen=set()
    for group in phase_results(db,run):
        for row in leaves(group.get('results',[])):
            name=row.get('criteria',{}).get('hotel')
            sources=[s['url'] for s in row.get('sources',[]) if s.get('url') in allowed]
            if row.get('domain')!='hotels' or row.get('status')!='completed' or not name or not sources or name in seen:continue
            seen.add(name)
            destinations.append(Destination(name=name,reason=(row.get('description') or 'Sourced hotel option for the requested stay.')[:500],source_urls=sources[:8]))
    return DraftUpdate(confirmed=list(confirmed.values()),destinations=destinations[:3] or None)
