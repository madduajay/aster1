"""Resolve user-supplied travel dates without silently rolling a past date forward."""
import json
import re
from datetime import date

MONTHS=('january','february','march','april','may','june','july','august','september','october','november','december')
MONTH=r'(?:'+ '|'.join(name+'|'+name[:3] for name in MONTHS)+r')'
DAY=r'\d{1,2}(?:st|nd|rd|th)?'
RANGE=re.compile(r'\b(?P<m>'+MONTH+r')\.?\s+(?P<d>'+DAY+r')(?:[, ]+(?P<y>20\d{2}))?'
    r'(?:\s*(?:to|through|until|[–—-])\s*(?:(?P<em>'+MONTH+r')\.?\s+)?(?P<ed>'+DAY+r')(?:[, ]+(?P<ey>20\d{2}))?)?\b',re.I)
DAY_FIRST=re.compile(r'\b(?P<d>'+DAY+r')\s+(?:of\s+)?(?P<m>'+MONTH+r')(?:[, ]+(?P<y>20\d{2}))?\b',re.I)
TRAVEL=re.compile(r'\b(?:flights?|hotels?|trip|travel|itinerary|vacation|holiday|departure|check[ -]?in|check[ -]?out)\b',re.I)
CHALLENGE=re.compile(r'\bpast dates?\b|\bdates?\b.{0,45}\b(?:past|passed|wrong)\b|\b(?:but|isn[’\']?t|wasn[’\']?t|already)\b.{0,65}\b(?:past|passed)\b|\bwrong year\b|\byear\b.{0,30}\b(?:wrong|assum|chang)\w*',re.I)


def parse_dates(text,today,year=None):
    iso=re.findall(r'\b(20\d{2}-\d{2}-\d{2})(?=T|\b)',text)
    if iso:
        try:
            first=date.fromisoformat(iso[0]);last=date.fromisoformat(iso[1]) if len(iso)>1 else None
        except ValueError:return {'invalid':True}
        return {'start':first.isoformat(),'end':last.isoformat() if last else '', 'explicit_year':True,
                'month':first.month,'day':first.day,'end_month':last.month if last else None,'end_day':last.day if last else None}
    match=RANGE.search(text) or DAY_FIRST.search(text)
    if not match:return None
    fields=match.groupdict()
    month=lambda value:next(i for i,name in enumerate(MONTHS,1) if name.startswith(value.lower()))
    m=month(fields['m']);d=int(re.match(r'\d+',fields['d'])[0])
    em=month(fields['em']) if fields.get('em') else m
    ed=int(re.match(r'\d+',fields['ed'])[0]) if fields.get('ed') else None
    wrap=bool(ed and fields.get('em') and em<m)
    relative=today.year+1 if re.search(r'\bnext year\b',text,re.I) else today.year if re.search(r'\bthis year\b',text,re.I) else None
    explicit=bool(fields.get('y') or fields.get('ey') or year is not None or relative is not None)
    y=int(fields['y']) if fields.get('y') else int(fields['ey'])-int(wrap) if fields.get('ey') else year if year is not None else relative if relative is not None else today.year
    try:
        first=date(y,m,d);last=date(int(fields.get('ey') or y+int(wrap)),em,ed) if ed else None
        if last and last<first:return {'invalid':True}
    except ValueError:return {'invalid':True}
    return {'start':first.isoformat(),'end':last.isoformat() if last else '', 'explicit_year':explicit,
            'month':m,'day':d,'end_month':em if ed else None,'end_day':ed}


def _question(span,today,reason,source,prior_year=None,prior_explicit=False):
    if span.get('invalid'):
        text='Those travel dates are not a valid date range. Which departure and return dates should I use?'
    else:
        first=date.fromisoformat(span['start'])
        display=first.strftime('%B %-d, %Y')
        if first<today:
            text=f'{"Yes—" if reason=="challenged" else ""}{display} is in the past; today is {today.strftime("%B %-d, %Y")}. '
        else:text=f'{display} is not in the past; today is {today.strftime("%B %-d, %Y")}. '
        if prior_year and prior_year!=first.year:
            text+=(f'Your earlier request specified {prior_year}. ' if prior_explicit else f'I used {prior_year} without confirming the year. ')
        if not span['explicit_year']:
            text+='Which year did you mean, or would you like different future travel dates?'
        else:text+='Which future departure and return dates should I use?'
    return {'status':'clarify','reason':reason,'question':text,'span':span,'source_message':source}



def _return_question(span,source):
    first=date.fromisoformat(span['start'])
    return {'status':'clarify','reason':'missing_return',
            'question':f"What return date should I use for your {first.strftime('%B %-d')} departure? I have the other trip details.",
            'span':{**span,'end':'','end_month':None,'end_day':None},'source_message':source}


def _resolved(span,source,current,users):
    ids=sorted(m['id'] for m in users if source<=m['id']<=current)
    return {'status':'resolved','span':span,'source_message':source,'confirmation_message':current,'source_message_ids':ids}


def review_request(db,user,session,current,today):
    """Only inspect owned visible user evidence and scoped clarification metadata."""
    owned=db.owned_session(user,session)
    # The memory service has resolved these dates as a historical search window,
    # not a new trip. Keep that evidence scope out of future-travel validation.
    historical=db.one('''SELECT e.id FROM events e JOIN runs r ON r.id=e.run_id
        WHERE r.user_id=? AND r.session_id=? AND e.kind='session_recalled'
        AND json_extract(e.payload,'$.request_message_id')=? AND json_extract(e.payload,'$.read_only')=1 LIMIT 1''',(user,session,current['id']))
    if historical:return None
    users=db.rows("SELECT id,content FROM messages WHERE session_id=? AND role='user' AND id>? AND id<=? AND id NOT IN (SELECT message_id FROM context_exclusions) ORDER BY id DESC LIMIT 30",(session,owned['context_floor'],current['id']))
    prior=next((m for m in users if m['id']<current['id'] and TRAVEL.search(m['content'])),None)
    latest=db.one("SELECT e.payload FROM events e JOIN runs r ON r.id=e.run_id WHERE r.user_id=? AND r.session_id=? AND e.kind='travel_date_clarification' ORDER BY e.id DESC LIMIT 1",(user,session))
    pending=json.loads(latest['payload']) if latest else None
    previous=db.one('SELECT id,role FROM messages WHERE session_id=? AND id<? AND id>? AND id NOT IN (SELECT message_id FROM context_exclusions) ORDER BY id DESC LIMIT 1',(session,current['id'],owned['context_floor']))
    immediate=bool(pending and pending['source_message'] in {m['id'] for m in users} and previous and previous['role']=='assistant' and previous['id']==pending.get('answer_message'))
    text=current['content'].strip()
    if immediate and pending.get('reason')=='missing_return':
        reply=parse_dates(text,today)
        if reply and not reply.get('invalid') and not reply.get('end'):
            old=pending['span'];end=date.fromisoformat(reply['start'])
            if not reply['explicit_year']:
                first=date.fromisoformat(old['start']);end=date(first.year+int(end.month<first.month),end.month,end.day)
            span={**old,'end':end.isoformat(),'end_month':end.month,'end_day':end.day,'explicit_year':old['explicit_year'] or reply['explicit_year']}
            if span['end']<=span['start']:return _return_question(old,pending['source_message'])
            return _resolved(span,pending['source_message'],current['id'],users)
        if not reply and re.fullmatch(r'(?:yes|no|sure|ok|okay|go ahead|not sure|(?:can you )?(?:retry|try again))[.!]?',text,re.I):
            return {**pending,'status':'clarify'}
    if immediate:
        match=re.fullmatch(r'(?:(?:yes|yeah|actually|in|for|use|I mean|I meant|make it)[, ]+)*(20\d{2}|next year|this year)(?:[, ]+(?:please|pls|thanks|works|is fine|is correct))?[.!]?',text,re.I)
        if match and not pending['span'].get('invalid'):
            token=match[1].lower();year=int(token) if token.isdigit() else today.year+int(token=='next year')
            old=pending['span']
            try:
                start=date(year,old['month'],old['day'])
                end=date(year+int(old.get('end_month',old['month'])<old['month']),old['end_month'],old['end_day']) if old.get('end_day') else None
            except ValueError:return _question({'invalid':True},today,'invalid',pending['source_message'])
            span={**old,'start':start.isoformat(),'end':end.isoformat() if end else '', 'explicit_year':True}
            if start<today:return _question(span,today,'past',pending['source_message'])
            if pending.get('reason')=='missing_return':return _return_question(span,pending['source_message'])
            return _resolved(span,pending['source_message'],current['id'],users)
        if re.fullmatch(r'(?:yes|no|sure|ok|okay|go ahead|not sure)[.!]?',text,re.I):
            return {**pending,'question':'Please specify the travel year (for example, 2027), or provide different future dates.','status':'clarify'}
    if not immediate and re.fullmatch(r'(?:(?:please|pls|can you|could you)\s+)*(?:retry|try again)[.!]?',text,re.I):
        saved=db.one("SELECT e.payload FROM events e JOIN runs r ON r.id=e.run_id WHERE r.user_id=? AND r.session_id=? AND e.kind='travel_date_resolution' ORDER BY e.id DESC LIMIT 1",(user,session))
        saved=json.loads(saved['payload']) if saved else None
        original=next((m for m in users if saved and m['id']==saved.get('source_message')),None)
        if original and re.search(r'\bhotels?\b',original['content'],re.I):
            old=saved.get('span',{})
            if old.get('start') and old.get('end') and old['end']<=old['start']:
                if date.fromisoformat(old['start'])<today:return _question(old,today,'past',original['id'])
                return _return_question(old,original['id'])
    challenge=bool(CHALLENGE.search(text) and prior)
    direct=bool(TRAVEL.search(text))
    previous_user=next((m for m in users if m['id']<current['id']),None)
    date_only=bool(prior and previous_user and prior['id']==previous_user['id'] and len(text)<80 and re.fullmatch(r'(?:on |from |actually )?'+MONTH+r'.*',text,re.I))
    if not (direct or challenge or date_only or immediate):return None
    if not challenge and re.search(r'\b(?:receipt|invoice|past bookings|past trips|last trip|what was|what were)\b',text,re.I):return None
    span=parse_dates(text,today)
    if immediate and span and not span.get('invalid') and not span.get('end') and pending['span'].get('end'):
        # A departure-only correction changes that field, not the whole range.
        old=pending['span']
        first=date.fromisoformat(span['start'])
        old_first=date.fromisoformat(old['start']);old_end=date.fromisoformat(old['end'])
        try:
            if re.search(r'\b(?:return|back|check[ -]?out|end)\b',text,re.I):
                end=first if span['explicit_year'] else date(old_first.year+int(first.month<old_first.month),first.month,first.day)
                first=old_first
                span={**old,'explicit_year':old['explicit_year'] or span['explicit_year']}
            else:end=date(first.year+(old_end.year-old_first.year),old_end.month,old_end.day)
            span={**span,'start':first.isoformat(),'month':first.month,'day':first.day,'end':end.isoformat(),'end_month':end.month,'end_day':end.day}
            if end<=first:return _return_question(span,pending['source_message'])
        except ValueError:span={'invalid':True}
    source=pending['source_message'] if immediate and not re.search(r'\b(?:new|different) trip\b|forget (?:that|the previous)',text,re.I) else current['id']
    if challenge:
        original=parse_dates(prior['content'],today)
        if original:span=original;source=prior['id']
        if not span:return None
        checked=db.one("SELECT e.payload FROM events e JOIN runs r ON r.id=e.run_id WHERE r.user_id=? AND r.session_id=? AND r.created<=? AND e.kind='trip_context' ORDER BY e.id DESC LIMIT 1",(user,session,db.one('SELECT created FROM messages WHERE id=?',(current['id'],))['created']))
        year=None
        if checked:
            for q in json.loads(checked['payload']).get('queries',[]):
                value=q.get('criteria',{}).get('departure_date') or q.get('criteria',{}).get('check_in')
                if value:
                    try:year=date.fromisoformat(value).year
                    except ValueError:pass
                    break
        return _question(span,today,'challenged',source,year,bool(original and original.get('explicit_year')))
    if not span:return None
    if span.get('invalid'):return _question(span,today,'invalid',source)
    if span.get('end') and span['end']<=span['start']:
        basis=next((m['content'] for m in users if m['id']==source),text)
        if re.search(r'\b(?:hotels?|check[ -]?in|check[ -]?out)\b',basis,re.I):return _return_question(span,source)
    if date.fromisoformat(span['start'])<today:
        return _question(span,today,'past' if span['explicit_year'] else 'missing_year',source)
    return _resolved(span,source,current['id'],users)
