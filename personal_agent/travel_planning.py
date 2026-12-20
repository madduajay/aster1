"""Session-only travel drafts; research assumptions never become user facts."""
import json
import re
import time
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, ConfigDict, StrictInt, StrictStr

TravelIntent = Literal['none', 'explore', 'compare', 'check_availability', 'prepare', 'execute']
DetailKey = Literal['origin', 'destination', 'start_date', 'end_date', 'duration_days', 'travelers',
                    'rooms', 'cabin', 'hotel_quality', 'budget', 'interests', 'season', 'horizon']


class ConfirmedDetail(BaseModel):
    field: DetailKey
    value: StrictStr | StrictInt
    source_message_id: int
    evidence: str = Field(min_length=1, max_length=1000)


class Destination(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    reason: str = Field(min_length=1, max_length=500)
    tradeoff: str = Field(default='', max_length=500)
    source_urls: list[str] = Field(min_length=1, max_length=8)


class TravelWindow(BaseModel):
    start_date: date
    end_date: date
    label: Literal['best_overall_fit', 'potential_value', 'seasonal_fit']
    reason: str = Field(min_length=1, max_length=500)
    source_urls: list[str] = Field(min_length=1, max_length=8)


class PreparationItem(BaseModel):
    category: Literal['gear', 'transfers', 'connectivity', 'documents', 'forms', 'appointments']
    title: str = Field(min_length=1, max_length=300)
    status: Literal['suggested', 'requested', 'completed'] = 'suggested'


class Selection(BaseModel):
    destination: str = Field(default='', max_length=150)
    window_label: Literal['', 'best_overall_fit', 'potential_value', 'seasonal_fit'] = ''
    source_message_id: int
    evidence: str = Field(min_length=1, max_length=1000)


class DraftUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirmed: list[ConfirmedDetail] = Field(default_factory=list, max_length=16)
    destinations: list[Destination] | None = Field(default=None, max_length=3)
    windows: list[TravelWindow] | None = Field(default=None, max_length=3)
    selected: Selection | None = None
    preparation: list[PreparationItem] | None = Field(default=None, max_length=30)


DEFAULTS = {}  # Customer criteria must come from explicit inputs or source-backed preferences.


def displayed_travel_window(results):
    """Use the dates in checked results, never earlier candidate windows."""
    from availability.contracts import leaves,canonical
    records=[r for group in results for r in leaves(group.get('results',[]))
             if r['domain'] in {'flights','hotels'} and r.get('status')=='completed']
    if not records:return {}
    destinations={canonical(r['criteria'].get('destination','')) for r in records}
    flights={(r['criteria'].get('departure_date'),r['criteria'].get('return_date')) for r in records if r['domain']=='flights'}
    hotels={(r['criteria'].get('check_in'),r['criteria'].get('check_out')) for r in records if r['domain']=='hotels'}
    windows=flights or hotels
    if len(destinations)!=1 or len(windows)!=1 or len(hotels)>1:return {'multiple_windows':True}
    start,end=next(iter(windows))
    return {'start':start,'end':end} if start and end else {'multiple_windows':True}


def planning_disclosure(draft, assumptions, trip=None, text='', *, discovery=False, resolved_dates=None):
    """Show the working dates and provisional inputs before the itinerary."""
    from availability.followup import cabins, party_counts, room_counts, star_ratings
    values=dict((draft or {}).get('assumptions',{}))
    values.update(assumptions)
    confirmed=(draft or {}).get('confirmed',{})
    for key in confirmed:
        values.pop(key,None)
        values.pop({'start_date':'departure_date','end_date':'return_date'}.get(key,key),None)
    for key,parse in [('cabin',cabins),('travelers',party_counts),('rooms',room_counts),('hotel_quality',star_ratings)]:
        if parse(text):values.pop(key,None)
    if trip_duration(text,default=None) is not None:values.pop('duration_days',None)
    if trip and trip.get('start') and trip.get('end'):values.pop('duration_days',None)
    labels={'duration_days':'days','cabin':'cabin','hotel_quality':'hotels','travelers':'travelers','rooms':'room' if values.get('rooms')==1 else 'rooms'}
    lines=[]
    if (trip or {}).get('multiple_windows'):return '\n\n'.join(lines)
    def display(value):
        try:return date.fromisoformat(value).strftime('%b %d, %Y')
        except (ValueError,TypeError):return str(value)
    choice=(draft or {}).get('selected',{})
    selected_window=next((w for w in (draft or {}).get('windows',[]) if w.get('label')==choice.get('window_label') and choice.get('window_label')),None)
    accepted=bool(selected_window and re.search(r'\b(?:first|second|third|option|go with|sounds good|yes|use those|use these|those dates|these dates)\b',choice.get('evidence',''),re.I))
    start=(trip or {}).get('start') or confirmed.get('start_date',{}).get('value') or values.get('departure_date') or (selected_window or {}).get('start_date')
    end=(trip or {}).get('end') or confirmed.get('end_date',{}).get('value') or values.get('return_date') or (selected_window or {}).get('end_date')
    if start or end:
        accepted=accepted and start==selected_window['start_date'] and end==selected_window['end_date']
        confirmed_range=bool(start and end and confirmed.get('start_date',{}).get('value')==start and confirmed.get('end_date',{}).get('value')==end)
        explicit=itinerary_details(text,date.fromisoformat(start),destination='this destination',allow_defaults=True) if start and text else None
        supplied=bool(explicit and not explicit['assumptions'] and explicit['start']==start and explicit['end']==end)
        resolved_match=bool(resolved_dates and resolved_dates.get('status')=='resolved' and resolved_dates['span']['start']==start and resolved_dates['span']['end']==end)
        chosen=not (accepted or confirmed_range or supplied or resolved_match)
        lines.append(('**Proposed travel dates:** ' if chosen else '**Travel dates:** ')
                     +' → '.join(display(value) for value in (start,end) if value)+'.')
    return '\n\n'.join(lines)


def render_planning_response(body, draft, assumptions, checked_dates=None, inherited_trip=None, text='', *, discovery=False, resolved_dates=None):
    """Render one date heading; discovery never borrows another trip's dates."""
    checked_dates=checked_dates or {}
    if discovery and not checked_dates:
        # The researched proposal/options in the response are the relevant dates.
        # An old availability scope or draft does not establish this proposal's range.
        return body
    trip=checked_dates or inherited_trip or {}
    if not checked_dates and trip:
        from availability.contracts import canonical
        known=(draft or {}).get('confirmed',{}).get('destination',{}).get('value') or (draft or {}).get('selected',{}).get('destination')
        candidates=(draft or {}).get('destinations',[])
        known=known or (candidates[0]['name'] if len(candidates)==1 else '')
        if known and trip.get('location') and canonical(str(known))!=canonical(trip['location']):
            # Remove only provisional dates inherited from that mismatched scope.
            # Explicitly confirmed user dates and new proposal windows stay intact.
            draft={**(draft or {}),'assumptions':dict((draft or {}).get('assumptions',{}))}
            assumptions=dict(assumptions)
            for field,key in [('departure_date','start'),('return_date','end')]:
                for values in (draft['assumptions'],assumptions):
                    if values.get(field)==trip.get(key):values.pop(field,None)
            trip={}
    disclosure=planning_disclosure(draft,assumptions,trip,text,discovery=discovery,resolved_dates=resolved_dates)
    def date_heading(line):
        plain=re.sub(r'[*_]', '', line)
        return bool(re.match(r'^\s*(?:(?:[-+•]|\d+[.)])\s+|#{1,6}\s+)?(?:proposed\s+)?travel\s+dates\s*:',plain,re.I))
    if any(date_heading(line) for line in disclosure.splitlines()) or checked_dates.get('multiple_windows'):
        # Keep option tables, dates embedded in prose, and all supporting research.
        # Only replace the standalone global heading owned by the renderer.
        body='\n'.join(line for line in body.splitlines() if not date_heading(line)).strip()
    return (disclosure+'\n\n'+body).strip() if disclosure else body


MONTHS = ('january','february','march','april','may','june','july','august','september','october','november','december')
MONTH_PATTERN = '|'.join(name+'|'+name[:3] for name in MONTHS)


def named_destination(text):
    match=re.search(r'\b(?:trip|vacation|holiday|itinerary)\s+(?:to|in|for)\s+(.+?)(?=\s+from\b|\s+(?:on|starting|leaving|departing|for)\b|\s+(?:'+MONTH_PATTERN+r')\b|\s+\d{4}-\d{2}-\d{2}|[,;\n]|$)',text,re.I)
    match=match or re.search(r'\b(?:pick|choose|go with|visit)\s+(.+?)(?=\s+from\b|[,.;\n]|$)',text,re.I)
    value=match[1].strip() if match else ''
    return '' if re.search(r'\b(?:somewhere|anywhere|undecided|something)\b|^(?:a |an )?(?:place|destination|beach destination|warm place)\b',value,re.I) else value


def trip_duration(text, default=None):
    numbers={'a':1,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,'fourteen':14}
    values={ (int(n) if n.isdigit() else numbers[n])*(7 if unit.startswith('week') else 1)
        for n,unit in re.findall(r'\b(\d{1,3}|a|one|two|three|four|five|six|seven|eight|nine|ten|fourteen)[ -]*(days?|weeks?)\b',text.lower())}
    return next(iter(values)) if len(values)==1 and 1<=next(iter(values))<=31 else default


def itinerary_details(text, today, *, destination='', start='', end='', allow_defaults=False, duration_days=None):
    """Specific itinerary requests outrank a contradictory exploration label."""
    daily=bool(re.search(r'\bday[ -]by[ -]day\b|\bitinerary\b',text,re.I))
    planning=bool(re.search(r'\b(?:plan|build|create|organize|arrange)\b.*\btrip\b',text,re.I))
    destination=named_destination(text) or destination
    if not destination or re.search(r'\b(?:somewhere|anywhere|undecided)\b|^(?:a |an )?(?:place|destination|beach destination|warm place)\b',destination,re.I):return None
    if not (daily or planning or allow_defaults):return None
    if re.search(r"\b(?:dates? (?:are )?flexible|flexible dates?|not sure when|don['’]?t know (?:exactly )?when|undecided|compare (?:date )?windows|best (?:travel )?(?:month|season|time))\b",text,re.I):return None
    assumptions={}
    iso=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text)
    if len(iso)==2:start,end=iso
    else:
        pattern=(r'\b(?P<m1>'+MONTH_PATTERN+r')\.?\s+(?P<d1>\d{1,2})(?:st|nd|rd|th)?'
                 r'(?:[, ]+(?P<y1>20\d{2}))?\s*(?:to|through|until|[–—-])\s*'
                 r'(?:(?P<m2>'+MONTH_PATTERN+r')\.?\s+)?(?P<d2>\d{1,2})(?:st|nd|rd|th)?'
                 r'(?:[, ]+(?P<y2>20\d{2}))?\b')
        match=re.search(pattern,text,re.I)
        if match:
            def month(value):return next(i for i,name in enumerate(MONTHS,1) if name.startswith(value.lower()))
            m1=month(match['m1']);m2=month(match['m2']) if match['m2'] else m1
            d1=int(match['d1']);d2=int(match['d2']);wrap=(m2,d2)<(m1,d1)
            year=int(match['y1'] or (int(match['y2'])-int(wrap) if match['y2'] else today.year))
            try:
                first=date(year,m1,d1)
                if first<today and not match['y1'] and not match['y2']:return None
                last=date(int(match['y2'] or year+int(wrap)),m2,d2)
            except ValueError:return None
            start,end=first.isoformat(),last.isoformat()
    try:
        if date.fromisoformat(start)<today or date.fromisoformat(end)<date.fromisoformat(start):return None
    except (ValueError,TypeError):return None
    return {'start':start,'end':end,'destination':destination,'daily':daily,'planning':planning,'assumptions':assumptions,
            'dining':bool(re.search(r'\b(?:dining|restaurants?|venues?|meals?|breakfast|lunch|dinner)\b',text,re.I))}


def grounded_detail(item):
    """Never turn comparison defaults into confirmed inputs using a generic quote."""
    from availability.followup import cabins, cabin_value, party_counts, room_counts
    value, quote = item.value, item.evidence.casefold()
    if item.field == 'cabin':
        return cabin_value(value) in cabins(quote)
    if item.field in {'travelers', 'rooms', 'duration_days'}:
        numbers = {word: index for index, word in enumerate(
            ['zero','one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen'], 0)}
        bare = quote.strip(' .!')
        explicit = {int(bare)} if bare.isdigit() else ({numbers[bare]} if bare in numbers else set())
        if item.field == 'travelers':return value in party_counts(quote) | explicit
        if item.field == 'rooms':return value in room_counts(quote) | explicit
        durations = set()
        for amount, unit in re.findall(r'\b(\d{1,3}|a|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen)\s*(days?|weeks?)\b', quote):
            n = int(amount) if amount.isdigit() else (1 if amount == 'a' else numbers[amount])
            durations.add(n * (7 if unit.startswith('week') else 1))
        return value in durations | explicit
    if item.field in {'start_date','end_date'}:
        date.fromisoformat(str(value))
        return bool(re.search(r'\d|today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday', quote))
    if item.field=='hotel_quality':
        rating=re.fullmatch(r'([1-5])(?:\s*[- ]?\s*stars?)?',str(value).casefold())
        if rating:return bool(re.search(r'\b'+rating[1]+r'\s*[- ]?\s*stars?\b',quote))
    return isinstance(value, str) and value.casefold().strip() in quote

ROUTING = (
    'Travel criteria must come from the current request, relevant conversation or source-backed user preferences. '
    'Never assume dates, trip length, destination, origin, budget, travelers, rooms, cabin or star rating. '
    'Leave unknown fields empty/zero and ask one concise batched clarification for the missing necessary details. '
    'Exploration can offer sourced destination/season ideas when requested, but never select dates or a duration for the user. '
    'Concrete inventory checks require known relevant criteria. A named destination does not establish dates or occupancy. '
    'Reuse explicit corrections and confirmations; never make the user repeat known details. '
    'Classify travel_intent as none for unrelated requests, explore for destination inspiration, compare for requested '
    'comparisons, check_availability for inventory checks, prepare for logistics, execute for explicit booking actions. '
    'Set trip_itinerary only for an actual itinerary request. General sightseeing remains main-agent work. '
    'Short follow-ups refer to the active trip when supported; do not borrow details from a different trip. '
)


INSTRUCTIONS = (
    'Travel planning has no customer defaults. Use explicit details and relevant saved preferences; ask for unknown '
    'necessary dates/season, destination/origin, duration, budget, party size, rooms, cabin and hotel quality. '
    'Ask one concise grouped question, not a sequence of repeated questions, and preserve everything already known. '
    'A general preference is not permission to manufacture exact trip dates or a numeric price range. '
    'Research requested destination or season options without treating proposals as confirmed choices. '
    'Do not choose a seven-day trip, next-week departure, economy cabin, four-star hotel, two guests or one room. '
    'Show sourced options only within the user-provided or preference-backed criteria. No invented availability or prices. '
    'Save source-grounded confirmed details and user-selected candidates in update_travel_plan. '
    'Copy evidence directly from visible user text without adding surrounding quotation marks. '
    'When check-in and check-out are known, save both dates; do not also confirm a derived duration_days. '
    'Omit unknown confirmed fields entirely; never encode an unknown budget or count as zero. '
    'For complete itineraries use verified flights/hotels/dining and sourced activities after necessary details are known. '
    'Final bookings and purchases still require the existing transaction approval. '
)


class TravelPlans:
    def __init__(self, db):
        self.db = db

    def load(self, user, session):
        owned = self.db.owned_session(user, session)
        row = self.db.one('SELECT * FROM travel_plans WHERE user_id=? AND session_id=?', (user, session))
        if not row or row['source_message_id'] <= owned['context_floor']:
            return None
        draft = json.loads(row['draft'])
        ids = draft.get('source_message_ids', [row['source_message_id']])
        if ids:
            excluded = self.db.rows('SELECT message_id FROM context_exclusions WHERE message_id IN ('+
                                    ','.join('?' for _ in ids)+')', ids)
            if excluded:
                return None
        # Never reuse legacy agent-chosen assumptions as user preferences.
        draft['assumptions']={}
        return {**draft, 'version': row['version']}

    def _source(self, user, session, mid, evidence=None):
        self.db.owned_session(user, session)
        source = next((m for m in self.db.visible_messages(user, session) if m['id'] == mid and m['role'] == 'user'), None)
        if not source or (evidence and evidence.casefold() not in source['content'].casefold()):
            raise ValueError('Use an exact quote from a visible user message in this chat.')
        return source

    def resolve_sources(self,user,session,patch):
        """Repair model-supplied IDs only from unique exact user quotes in this chat."""
        self.db.owned_session(user,session)
        messages=[m for m in self.db.visible_messages(user,session) if m['role']=='user']
        def resolve(item):
            if any(m['id']==item.source_message_id and item.evidence.casefold() in m['content'].casefold() for m in messages):return item
            # Strip presentation-only wrapping from an exact substring bound
            # to its supplied user message. Never recover from paraphrases.
            evidence=item.evidence.strip()
            while len(evidence)>1 and (evidence[0],evidence[-1]) in {('"','"'),("'","'"),('\u201c','\u201d'),('\u2018','\u2019')}:
                evidence=evidence[1:-1].strip()
            bound=[m for m in messages if m['id']==item.source_message_id and evidence and evidence.casefold() in m['content'].casefold()]
            if len(bound)==1:return item.model_copy(update={'evidence':evidence})
            exact_substrings=[m for m in messages if evidence and evidence.casefold() in m['content'].casefold()]
            if evidence!=item.evidence and len(exact_substrings)==1:
                return item.model_copy(update={'source_message_id':exact_substrings[0]['id'],'evidence':evidence})
            # Model formatting such as User said: "lisbon" is not itself a
            # user quote. Recover only a quoted COMPLETE visible message,
            # never a paraphrase, inferred value, or ambiguous source.
            quotes=re.findall(r'"([^"\n]+)"|\u201c([^\u201d\n]+)\u201d|\x27([^\x27\n]+)\x27',item.evidence)
            exact={part.casefold().strip() for group in quotes for part in group if part}
            quoted=[m for m in messages if m['content'].strip().casefold() in exact and len(m['content'])<=1000]
            bound=[m for m in quoted if m['id']==item.source_message_id]
            if len(bound)==1 or len(quoted)==1:
                source=(bound or quoted)[0]
                return item.model_copy(update={'source_message_id':source['id'],'evidence':source['content']})
            matches=[m for m in messages if item.evidence.casefold() in m['content'].casefold()]
            return item.model_copy(update={'source_message_id':matches[0]['id']}) if len(matches)==1 else item
        confirmed=[resolve(item) for item in patch.confirmed]
        # A duration calculated from an explicitly supplied hotel date range is
        # derived state, not a separately confirmed user preference. Save the
        # grounded dates without making the model retry an otherwise valid patch.
        dates={i.field:i for i in confirmed if i.field in {'start_date','end_date'} and
            any(m['id']==i.source_message_id and i.evidence.casefold() in m['content'].casefold() for m in messages)}
        if len(dates)==2:
            try:
                nights=(date.fromisoformat(str(dates['end_date'].value))-date.fromisoformat(str(dates['start_date'].value))).days
                confirmed=[i for i in confirmed if not (i.field=='duration_days' and i.value==nights and not grounded_detail(i))]
            except ValueError:pass
        return patch.model_copy(update={'confirmed':confirmed,
            'selected':resolve(patch.selected) if patch.selected else None})

    def supported_update(self,user,session,patch):
        """Preserve valid user details when a model also proposes unsupported ones.

        The strict update validator still checks the resulting patch. Omitted
        fields are diagnostic only: they never become defaults or user facts.
        A wholly ungrounded patch retains the existing explicit failure path.
        """
        supported=[];omitted=[]
        for item in patch.confirmed:
            try:
                self._source(user,session,item.source_message_id,item.evidence)
                if not grounded_detail(item):raise ValueError('Value is not stated in user evidence')
            except (ValueError,LookupError) as exc:
                omitted.append({'field':item.field,'reason':str(exc)})
            else:supported.append(item)
        if not supported:return patch,[]
        changes={'confirmed':supported}
        explicit_dates={i.field:str(i.value) for i in supported if i.field in {'start_date','end_date'}}
        if len(explicit_dates)==2 and patch.windows and not (patch.selected and patch.selected.window_label):
            windows=[w for w in patch.windows if (w.start_date.isoformat(),w.end_date.isoformat())!=
                (explicit_dates['start_date'],explicit_dates['end_date'])]
            if len(windows)!=len(patch.windows):
                changes['windows']=windows or None
                omitted.append({'field':'windows','reason':'Redundant proposal duplicates the confirmed user dates; no duration or date choice is needed'})
        return patch.model_copy(update=changes),omitted

    def activate(self, user, session, mid, *, reset=False):
        self._source(user, session, mid)
        old = self.load(user, session)
        if old and not reset:
            return old
        draft = {'schema_version': 1, 'confirmed': {}, 'assumptions': dict(DEFAULTS),
                 'destinations': [], 'windows': [], 'selected': {}, 'preparation': [],
                 'source_message_ids': [mid], 'created_message_id': mid}
        self._save(user, session, mid, draft)
        return self.load(user, session)

    def _save(self, user, session, mid, draft):
        self.db.execute('''INSERT INTO travel_plans(user_id,session_id,source_message_id,version,draft,updated) VALUES(?,?,?,1,?,?)
            ON CONFLICT(user_id,session_id) DO UPDATE SET source_message_id=excluded.source_message_id,
            version=travel_plans.version+1,draft=excluded.draft,updated=excluded.updated''',
            (user, session, mid, json.dumps(draft), time.time()))

    def propose_window(self, user, session, mid, destination, today):
        """Choose researched dates for planning, without confirming them for the user."""
        self._source(user,session,mid)
        draft=self.load(user,session)
        if not draft:return None
        known=draft['confirmed'].get('destination',{}).get('value') or draft['selected'].get('destination')
        if known and str(known).casefold()!=destination.casefold():return None
        selected=draft.get('selected',{}).get('window_label')
        if not selected or not draft.get('selected',{}).get('evidence'):return None
        window=next((w for w in draft['windows'] if w['label']==selected),None)
        if not window:return None
        start,end=window['start_date'],window['end_date']
        days=draft['confirmed'].get('duration_days',{}).get('value')
        if days is None or date.fromisoformat(start)<today or (date.fromisoformat(end)-date.fromisoformat(start)).days!=days-1:return None
        for key,value in [('start_date',start),('end_date',end)]:
            if key in draft['confirmed'] and draft['confirmed'][key]['value']!=value:return None
        draft['assumptions'].update(departure_date=start,return_date=end,date_destination=destination)
        self._save(user,session,draft['created_message_id'],draft)
        return {'start':start,'end':end,'location':destination,'party_size':draft['confirmed'].get('travelers',{}).get('value',0)}

    def update(self, user, session, mid, patch, sources, today):
        self._source(user, session, mid)
        draft = self.load(user, session)
        if not draft:
            raise ValueError('Start a travel draft for this request first.')
        draft.pop('version', None)
        allowed_urls = {s['url'] for s in sources}
        changed = set()
        for item in patch.confirmed:
            self._source(user, session, item.source_message_id, item.evidence)
            if not grounded_detail(item):
                raise ValueError('Confirmed values must be stated in the quoted user evidence; keep other values provisional.')
            prior = draft['confirmed'].get(item.field)
            if prior and prior['source_message_id'] > item.source_message_id:
                continue
            if item.field in {'duration_days', 'travelers', 'rooms'} and (type(item.value) is not int or not 1 <= item.value <= 365):
                raise ValueError('Travel counts and duration must be positive integers.')
            if item.field in {'travelers','rooms'} and item.value > 20:
                raise ValueError('Traveler and room counts must be between 1 and 20.')
            if not prior or prior['value'] != item.value:
                changed.add(item.field)
            draft['confirmed'][item.field] = item.model_dump()
            draft['assumptions'].pop(item.field, None)
            draft['source_message_ids'].append(item.source_message_id)
        # A changed destination/date/quality must not retain incompatible old choices.
        if changed & {'destination', 'duration_days', 'start_date', 'end_date', 'season', 'horizon', 'budget', 'hotel_quality', 'cabin'}:
            draft['windows'] = []
            draft['selected'].pop('window_label', None)
            for key in ('departure_date','return_date','date_destination'):draft['assumptions'].pop(key,None)
        if 'destination' in changed:
            draft['destinations'] = []
            draft['selected'] = {}
        for field in ('destinations', 'windows'):
            items = getattr(patch, field)
            if items is None:
                continue
            if any(url not in allowed_urls for item in items for url in item.source_urls):
                raise ValueError('Candidate sources must come from verified research in this run.')
            if field == 'windows':
                days = draft['confirmed'].get('duration_days', {}).get('value')
                if days is None:raise ValueError('Ask the user for the trip duration before proposing exact date windows.')
                if len({w.label for w in items}) != len(items):
                    raise ValueError('Use a different comparison label for each window.')
                for window in items:
                    if window.start_date < today or (window.end_date-window.start_date).days != days-1:
                        raise ValueError('Candidate windows must be future dates with the requested trip length (inclusive days).')
            replacements = [item.model_dump(mode='json') for item in items]
            if field == 'windows' and replacements != draft['windows']:
                draft['selected'].pop('window_label', None)
            if field == 'destinations' and draft['selected'].get('destination') not in {item.name for item in items}:
                draft['selected'].pop('destination', None)
                draft['selected'].pop('window_label', None)
            draft[field] = replacements
        if patch.selected:
            choice = patch.selected
            source = self._source(user, session, choice.source_message_id, choice.evidence)
            choosing = bool(re.search(r'\b(choose|pick|select|go with|option|first|second|third|yes|sounds good|you decide)\b', source['content'], re.I))
            named = bool(choice.destination and choice.destination.casefold() in source['content'].casefold())
            if not choosing and not named:
                raise ValueError('Save candidates first; selection requires a user choice or delegated choice.')
            if choice.destination and choice.destination not in {d['name'] for d in draft['destinations']} and choice.destination.casefold() not in source['content'].casefold():
                raise ValueError('Select a saved destination or one explicitly named by the user.')
            if choice.window_label and choice.window_label not in {w['label'] for w in draft['windows']}:
                raise ValueError('Select an existing candidate window.')
            draft['selected'].update(choice.model_dump(exclude_defaults=True))
            draft['source_message_ids'].append(choice.source_message_id)
        if patch.preparation is not None:
            # Completion is recorded only by the existing verified execution flow, not model assertion.
            if any(item.status == 'completed' for item in patch.preparation):
                raise ValueError('Keep preparation items suggested/requested; report verified execution separately.')
            draft['preparation'] = [item.model_dump() for item in patch.preparation]
        draft['source_message_ids'] = sorted(set(draft['source_message_ids'] + [mid]))
        self._save(user, session, draft['created_message_id'], draft)
        return self.load(user, session)

    def metrics(self, user, session, run, reply):
        event = self.db.one("SELECT payload FROM events WHERE run_id=? AND kind='travel_intent' ORDER BY id DESC LIMIT 1", (run,))
        if not event:
            return
        intent = json.loads(event['payload'])['intent']
        if intent == 'none':
            return
        saved = self.db.one("SELECT payload FROM events WHERE run_id=? AND kind='travel_draft_updated' ORDER BY id LIMIT 1", (run,))
        draft = self.load(user, session) or {}
        names = [item['name'] for item in draft.get('destinations', [])]
        names += [item['start_date'] for item in draft.get('windows', [])]
        options = bool(saved and any(name.casefold() in reply.casefold() for name in names))
        created = self.db.one('SELECT created FROM runs WHERE id=?', (run,))['created']
        self.db.event(run, 'travel_response_metrics', {'intent': intent, 'has_options': options,
            'clarification_only': bool('?' in reply and not options and len(reply.split()) < 60),
            'seconds_to_first_options': json.loads(saved['payload']).get('elapsed_seconds',round(time.time()-created, 3)) if options else None})
