"""Timezone-aware date windows and topic-filtered history tables over owned user messages."""
import calendar
import html
import re
from datetime import date,datetime,time,timedelta
from zoneinfo import ZoneInfo
from .. import config
from .storage import DOMAIN_TERMS,domain_for

HISTORY_INTENT=re.compile(r'\b(?:ask(?:ed|ing)?|questions?|requests?|discuss(?:ed|ing)?|talk(?:ed|ing)?|said|told|what did (?:i|we) do)\b',re.I)
DATE_PHRASE=re.compile(r'\b(?:today|yesterday|last\s+(?:week|month|year)|(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:days?|weeks?|months?|years?)\s+(?:ago|back)|(?:past|last)\s+(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:days?|weeks?|months?|years?)|\d{4}-\d{2}-\d{2})\b',re.I)
COUNTS={'a':1,'an':1,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10}


def history_candidate(text):
    personal=re.search(r'\b(?:i|we|my|our)\b',text,re.I)
    past_question=DATE_PHRASE.search(text) and personal and re.match(r'^\s*(?:(?:please|can you|could you|would you)\s+)*(?:what|which|show|list|recall|remember|remind|tell)\b',text,re.I)
    return bool(past_question or HISTORY_INTENT.search(text) and (DATE_PHRASE.search(text) or re.search(r'\b(?:i|we|my|our|about|regarding|related to|history|past|earlier|before)\b',text,re.I)))


def fast_history_reference(text):
    """Common date grammar; less direct topics/phrasing go to the structured classifier."""
    if not HISTORY_INTENT.search(text):return None
    low=text.casefold();topic=''
    match=re.search(r'\b(?:about|regarding|related to|on the topic of)\s+(.+?)(?:[?.!]|$)',text,re.I)
    if match:
        topic=DATE_PHRASE.sub('',match[1]).strip(' ,.-')[:160]
        topic=re.sub(r'^(?:my|our|the)\s+','',topic,flags=re.I)
        topic=re.sub(r'(?:\s+(?:from|to|through|between|and|during|on|in|until|since))+\s*$','',topic,flags=re.I)
        if len(topic.split())>1:return None
    # An embedded topic (e.g. "travel questions") needs semantic classification,
    # unless the topic was explicitly separated by about/regarding.
    remainder=DATE_PHRASE.sub('',low)
    if match:remainder=remainder[:match.start()]
    ordinary=set('what which did do have has had i we my our me you ask asked question questions request requests discuss discussed say said tell told talk talked about in on during from to through between and until since the this can could would please show list recall remember back ago'.split())
    if set(re.findall(r'\w+',remainder))-ordinary:return None
    base={'mode':'history','topic':topic}
    if re.search(r'\byesterday\b',low):return {**base,'date_mode':'day','date_unit':'day','date_count':1}
    if re.search(r'\btoday\b',low):return {**base,'date_mode':'day','date_unit':'day','date_count':0}
    match=re.search(r'\blast\s+(week|month|year)\b',low)
    if match:return {**base,'date_mode':'calendar','date_unit':match[1],'date_count':1}
    number=r'(\d{1,4}|a|an|one|two|three|four|five|six|seven|eight|nine|ten)'
    match=re.search(r'\b'+number+r'\s+(day|week|month|year)s?\s+(?:ago|back)\b',low)
    if match:
        count=int(match[1]) if match[1].isdigit() else COUNTS[match[1]]
        return {**base,'date_mode':'day' if match[2]=='day' else 'calendar','date_unit':match[2],'date_count':count}
    match=re.search(r'\b(?:past|last)\s+'+number+r'\s+(day|week|month|year)s?\b',low)
    if match:
        count=int(match[1]) if match[1].isdigit() else COUNTS[match[1]]
        return {**base,'date_mode':'rolling','date_unit':match[2],'date_count':count}
    iso=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text)
    if len(iso) in {1,2}:return {**base,'date_mode':'explicit','start_date':iso[0],'end_date':iso[-1]}
    if topic:return {**base,'date_mode':'none'}
    return None


def clock_for(db,user,message):
    row=db.one('SELECT created FROM messages WHERE id=?',(message,))
    settings=db.one('SELECT timezone FROM memory_user_settings WHERE user_id=?',(user,))
    zone=settings['timezone'] if settings else config.TIMEZONE
    now=datetime.fromtimestamp(row['created'],ZoneInfo(zone))
    return now,zone


def _shift_months(value,months):
    year,month=divmod(value.year*12+value.month-1+months,12)
    return value.replace(year=year,month=month+1,day=min(value.day,calendar.monthrange(year,month+1)[1]))


def date_filters(db,user,message,reference):
    now,zone=clock_for(db,user,message);today=now.date()
    mode,unit,count=reference.date_mode,reference.date_unit,reference.date_count
    midnight=lambda day:datetime.combine(day,time.min,ZoneInfo(zone))
    start=end=None
    if mode=='none':pass
    elif mode=='explicit':
        if not reference.start_date or not reference.end_date:raise ValueError('Specify both ends of the date range.')
        start=midnight(reference.start_date);end=midnight(reference.end_date+timedelta(days=1))
    elif mode=='day':
        if unit=='day':day=today-timedelta(days=count)
        elif unit=='week':day=today-timedelta(weeks=count)
        else:day=_shift_months(today,-count*(12 if unit=='year' else 1))
        start=midnight(day);end=midnight(day+timedelta(days=1))
    elif mode=='calendar':
        if count<1:raise ValueError('Use a positive calendar lookback.')
        if unit=='day':
            start=midnight(today-timedelta(days=count));end=start+timedelta(days=1)
        elif unit=='week':
            first=today-timedelta(days=today.weekday(),weeks=count);start=midnight(first);end=midnight(first+timedelta(days=7))
        elif unit=='month':
            first=_shift_months(today.replace(day=1),-count);start=midnight(first);end=midnight(_shift_months(first,1))
        else:
            start=midnight(date(today.year-count,1,1));end=midnight(date(today.year-count+1,1,1))
    elif mode=='rolling':
        if count<1:raise ValueError('Use a positive rolling lookback.')
        start=now-timedelta(days=count) if unit=='day' else now-timedelta(weeks=count) if unit=='week' else _shift_months(now,-count*(12 if unit=='year' else 1))
        end=now
    if start and (start>now or end<=start):raise ValueError('Use a past date range with the start no later than the end.')
    # Display the requested calendar window, then clamp reads to the request time.
    label_start=start.date().isoformat() if start else None
    label_end=(min(end,now)-timedelta(microseconds=1)).date().isoformat() if end else None
    return {'timezone':zone,'start_at':start.timestamp() if start else None,'end_at':min(end.timestamp(),now.timestamp()) if end else now.timestamp(),
            'start_date':label_start,'end_date':label_end,'topic':reference.topic,'query_groups':reference.query_groups,
            'date_mode':mode,'date_unit':unit,'date_count':count}


def _groups(topic,groups):
    if groups:return groups
    if not topic.strip():return []
    known=DOMAIN_TERMS.get(topic.strip().casefold())
    if known:return [list(known)]
    words=re.findall(r'\w{2,}',topic.casefold())[:4]
    return [[word,word.rstrip('s')] if word.endswith('s') and len(word)>3 else [word] for word in words]


def _where(user,message,filters,exclude_session=None):
    parts=["s.user_id=?","m.role='user'","m.id<?","m.id>s.context_floor","m.id>u.memory_opt_in_after",
           'm.id NOT IN (SELECT message_id FROM context_exclusions)','m.created<?']
    args=[user,message,filters['end_at']]
    if filters.get('start_at') is not None:parts.append('m.created>=?');args.append(filters['start_at'])
    if exclude_session:parts.append('s.id!=?');args.append(exclude_session)
    for group in _groups(filters.get('topic',''),filters.get('query_groups',[])):
        parts.append('('+' OR '.join('instr(lower(m.content),?)>0' for term in group)+')')
        args.extend(term.casefold() for term in group)
    return ' AND '.join(parts),args


def matching_sessions(db,user,session,message,topic,groups):
    _,zone=clock_for(db,user,message)
    end=db.one('SELECT created FROM messages WHERE id=?',(message,))['created']
    where,args=_where(user,message,{'end_at':end,'topic':topic,'query_groups':groups},session)
    return db.rows('''SELECT s.id,s.title,MAX(m.id) last_user_message,MAX(m.created) last_user_at FROM messages m JOIN sessions s ON s.id=m.session_id
        JOIN users u ON u.id=s.user_id WHERE '''+where+' GROUP BY s.id ORDER BY last_user_at DESC,last_user_message DESC LIMIT 2',args)


def search_history(db,user,session,message,reference):
    from ..memory import SECRET
    try:filters=date_filters(db,user,message,reference)
    except (ValueError,OverflowError):
        return {'read_only':True,'scope':'history','resolution_mode':'history','status':'needs_clarification','reference_label':'requested history',
                'session':None,'messages':[],'fact_ids':[],'partial':False,'clarification':'Which past date range should I search? Please give a valid start and end date.'}
    where,args=_where(user,message,filters)
    rows=db.rows('''SELECT m.id,m.session_id,m.role,m.content,m.created FROM messages m JOIN sessions s ON s.id=m.session_id
        JOIN users u ON u.id=s.user_id WHERE '''+where+' ORDER BY m.created DESC,m.id DESC LIMIT 201',args)
    selected=[];size=0;omitted=False
    for row in rows:
        if SECRET.search(row['content']):omitted=True;continue
        if len(selected)>=50:omitted=True;break
        if size+len(row['content'])>24000:
            if selected:omitted=True;break
            row={**row,'content':row['content'][:8000]+'… [truncated]'};omitted=True
        if re.fullmatch(r'\s*(?:ok(?:ay)?|cool|thanks|thank you|great|sure|yes|hi|hello)[.! ]*',row['content'],re.I):continue
        selected.append({**row,'local_date':datetime.fromtimestamp(row['created'],ZoneInfo(filters['timezone'])).date().isoformat(),
                         'topic':reference.topic.title() if reference.topic else ('General' if domain_for(row['content'])=='global' else domain_for(row['content']).title())})
        size+=len(row['content'])
    ids=[r['id'] for r in selected];facts=[]
    if ids:
        facts=db.rows('''SELECT DISTINCT f.id FROM facts f LEFT JOIN message_facts d ON d.fact_id=f.id
            WHERE f.user_id=? AND f.status='active' AND (f.source_message IN ('''+','.join('?' for _ in ids)+') OR d.message_id IN ('+','.join('?' for _ in ids)+'))',(user,*ids,*ids))
    return {'read_only':reference.read_only,'scope':'history','resolution_mode':'history','reference_label':'dated/topic history',
            'status':'found' if selected else 'unavailable','session':None,'messages':selected,'fact_ids':[f['id'] for f in facts],
            'partial':omitted or len(rows)>200,'filters':filters,'format':'dated_topic_table','offset':None,'current_session_id':session}


def render_history_table(result):
    if result['status']=='needs_clarification':return result['clarification']
    filters=result['filters'];start,end=filters.get('start_date'),filters.get('end_date')
    window=(start if start==end else start+' through '+end) if start else 'all available dates'
    if filters.get('date_mode')=='rolling':
        zone=ZoneInfo(filters['timezone'])
        window=datetime.fromtimestamp(filters['start_at'],zone).strftime('%Y-%m-%d %H:%M')+' through '+datetime.fromtimestamp(filters['end_at'],zone).strftime('%Y-%m-%d %H:%M')
    topic=filters.get('topic')
    def cell(value):
        text=html.escape(' '.join(str(value).split()))
        for char in ('\\','|','`','[',']','*','_'):text=text.replace(char,'\\'+char)
        return text
    intro=f"History searched: {window} ({filters['timezone']})"+(f"; topic: {cell(topic)}" if topic else '')+'.'
    if not result['messages']:return intro+'\n\nNo matching messages were found in your available history for this search.'
    lines=[intro,'','| Date | Topic | What you asked or shared |','|---|---|---|']
    for row in result['messages']:
        lines.append('| '+row['local_date']+' | '+cell(row['topic'])+' | '+cell(row['content'])+' |')
    if result['partial']:lines+=['','Showing a bounded set of available matches. Narrow the date range or topic to see more specific results.']
    return '\n'.join(lines)
