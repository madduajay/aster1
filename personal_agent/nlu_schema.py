"""Versioned, topic-extensible turn analysis. No model imports or inference here."""
import hashlib
import json
import time
from typing import Literal

from pydantic import BaseModel,ConfigDict,Field

SCHEMA_VERSION='aster_nlu_v7_complete_label_sets'
MODEL_ID='fastino/gliner2.5-base-v1'
INTENTS={
    'answer_question':'Answer a general question using established knowledge',
    'explain':'Explain a concept, behavior or result',
    'research':'Find current external information or investigate sources',
    'recommend':'Recommend suitable options or places',
    'compare':'Compare two or more alternatives',
    'plan':'Develop a plan, itinerary or coordinated set of tasks',
    'check_availability':'Check inventory, openings or available reservation times',
    'prepare_booking':'Prepare a booking without executing it',
    'request_booking':'Explicitly request executing a reservation or purchase',
    'modify_booking':'Change an existing reservation',
    'cancel_booking':'Cancel an existing reservation',
    'check_status':'Check the status of an existing task or reservation',
    'monitor_availability':'Repeatedly monitor inventory and notify about openings',
    'stop_monitoring':'Stop an EXISTING registered recurring availability watch; not a prohibition on new searches or rechecks for this answer',
    'account_lookup':'Read private account information',
    'transaction_lookup':'Look up individual transaction records',
    'spending_aggregation':'Compute spending totals or breakdowns from the transaction ledger',
    'benefit_lookup':'Look up product or membership benefits',
    'offer_lookup':'Find or inspect merchant offers',
    'recall_history':'Recall something from previous conversations or past interactions',
    'state_preference':'Explicitly state a user preference',
    'correct_preference':'Correct or replace a previous preference',
    'forget_memory':'Request forgetting saved personal information',
    'summarize':'Summarize supplied content or a conversation',
    'create_content':'Create or rewrite text, including stories',
    'generate_image':'Create or edit an image or illustration',
    'navigate_website':'Open or navigate a named website',
    'website_interaction':'Interact with a specific website or signed-in page',
    'unknown':'The requested action is outside these labels or unclear',
}
TOPICS=['Dining','Travel','Spending','Transactions','Accounts','Benefits','Offers',
    'Shopping','Lifestyle','Events','Entertainment','General','Unknown']
DIALOGUE=['standalone_request','follow_up','clarification_answer','correction',
    'acknowledgement','topic_switch','topic_return']
COMMON_ENTITIES={
    'person':'Explicitly named person', 'organization':'Named organization',
    'city':'Explicit city or town', 'country':'Country', 'neighborhood':'Neighborhood or district',
    'address':'Street address', 'landmark':'Named landmark or point of interest',
    'website':'Explicit website or URL', 'date':'Calendar date or relative date phrase',
    'time':'Clock time or time window', 'timezone':'Explicit timezone',
    'duration':'Length of a stay or activity', 'budget':'Explicit spending or price constraint',
    'currency':'Explicit currency', 'occasion':'Stated occasion',
    'quantity':'Explicit number of requested results or items, distinct from occupancy and star ratings',
    'other_entity':'Explicitly named subject not covered by a more specific entity type',
    'other_parameter':'Explicit task constraint or parameter not covered by another type',
}
DOMAIN_ENTITIES={
    'Dining':{'restaurant':'Restaurant or dining venue name','cuisine':'Cuisine type',
        'dietary_requirement':'Dietary restriction or requirement','allergy':'Stated food allergy',
        'vibe':'Desired atmosphere','seating':'Seating preference','meal':'Meal type',
        'party_size':'Number of people dining'},
    'Travel':{'hotel':'Named hotel or property','hotel_brand':'Hotel brand',
        'check_in':'Hotel check-in date phrase','check_out':'Hotel check-out date phrase',
        'adults':'Number of adult travelers','children':'Number of children','child_age':'Age of a child',
        'rooms':'Number of hotel rooms','star_rating':'Requested hotel star rating',
        'room_type':'Hotel room or bed type','amenity':'Requested amenity',
        'airline':'Airline name','airport':'Airport name or code','origin':'Travel origin',
        'destination':'Travel destination','departure_date':'Flight departure date phrase',
        'return_date':'Return flight date phrase','passengers':'Passenger count',
        'cabin':'Cabin class','stops':'Flight stop constraint','baggage':'Baggage requirement'},
    'Spending':{'merchant':'Transaction merchant','category':'Spending category',
        'amount':'Monetary amount','transaction_type':'Purchase, refund or other transaction type',
        'transaction_status':'Stated transaction status','group_by':'Requested aggregation grouping',
        'comparison_period':'Requested comparison period'},
    'Accounts':{'card_product':'Card or account product name','account_reference':'Non-secret account reference'},
    'Benefits':{'card_product':'Card or membership product','benefit':'Benefit name','eligibility':'Eligibility condition'},
    'Offers':{'offer':'Offer name','merchant':'Offer merchant','expiry':'Offer expiry date'},
    'Shopping':{'product':'Product name','brand':'Product brand','model':'Product model or variant',
        'retailer':'Named retailer','size':'Product size','color':'Product color',
        'quantity':'Requested quantity','specification':'Product specification'},
    'Events':{'event':'Named event','activity':'Activity','venue':'Event venue','participants':'Participant count'},
    'Lifestyle':{'interest':'Stated interest','accessibility':'Accessibility requirement'},
}


class Entity(BaseModel):
    model_config=ConfigDict(extra='forbid')
    type:str=Field(max_length=60)
    text:str=Field(min_length=1,max_length=300)
    source_message:int
    start:int=Field(ge=0)
    end:int=Field(ge=1)
    confidence:float=Field(ge=0,le=1)
    condition:Literal['stated','excluded','unknown']='stated'
    name:str|None=Field(default=None,max_length=60,description='Normalized parameter name for other_entity or other_parameter; otherwise null')


from availability.capabilities import CAPABILITIES
ACTION_LABELS={**{name:cap.description for name,cap in CAPABILITIES.items()},
    'planning_or_reasoning':'Planning, comparing, explaining, multiple dependent operations or a request requiring reasoning',
    'other':'A request outside the registered Dining/Travel tools; use the main harness'}
ACTION_LABELS['travel_search_hotels']='Discover hotel properties without a dated room stay or occupancy; no check-in/checkout room pricing.'
ACTION_LABELS['travel_search_rooms']='Find hotels AND room rates/availability for a stay with check-in, checkout dates, guests or rooms; use this for dated hotel searches.'
ToolAction=Literal[tuple(ACTION_LABELS)]


class Prediction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:ToolAction='other'
    topics:list[str]=Field(min_length=1,max_length=4)
    intents:list[str]=Field(min_length=1,max_length=8)
    complexity:Literal['low','medium','high']
    memory_required:bool
    memory_scopes:list[Literal['user_context','entity_context','history']]=Field(default_factory=list,max_length=3)
    subagents:list[Literal['dining','travel']]=Field(default_factory=list,max_length=2)
    dialogue_act:Literal['standalone_request','follow_up','clarification_answer','correction','acknowledgement','topic_switch','topic_return']
    confidence:dict[str,float]
    entities:list[Entity]=Field(default_factory=list,max_length=80)


class HeadConfidence(BaseModel):
    """Fixed keys make the LLM JSON schema strict and provider-compatible."""
    model_config=ConfigDict(extra='forbid')
    action:float=Field(default=0,ge=0,le=1)
    topics:float=Field(ge=0,le=1)
    intents:float=Field(ge=0,le=1)
    complexity:float=Field(ge=0,le=1)
    memory_required:float=Field(ge=0,le=1)
    memory_scopes:float=Field(ge=0,le=1)
    subagents:float=Field(ge=0,le=1)
    dialogue_act:float=Field(ge=0,le=1)


class LLMPrediction(Prediction):
    confidence:HeadConfidence


def migrate(db):
    with db.connect() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS prompt_analysis(
            message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES users(id),session_id TEXT NOT NULL REFERENCES sessions(id),
            requested_mode TEXT NOT NULL CHECK(requested_mode IN ('auto','laya','llm')),
            rerun_of_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,source_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',analysis_json TEXT,created_at REAL NOT NULL,updated_at REAL NOT NULL)''')
        table_sql=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='prompt_analysis'").fetchone()[0]
        if "'laya'" not in table_sql:
            # Rebuild the old CHECK constraint transactionally, retaining every
            # prompt row and its self-contained audit/lineage columns.
            c.execute(table_sql.replace('prompt_analysis','prompt_analysis_with_laya',1).replace("'auto','llm'","'auto','laya','llm'"))
            c.execute('INSERT INTO prompt_analysis_with_laya SELECT * FROM prompt_analysis')
            c.execute('DROP TABLE prompt_analysis')
            c.execute('ALTER TABLE prompt_analysis_with_laya RENAME TO prompt_analysis')
        c.execute('CREATE INDEX IF NOT EXISTS prompt_analysis_owner ON prompt_analysis(user_id,session_id,message_id)')


def fingerprint(text):return hashlib.sha256(text.encode()).hexdigest()


def prepare(db,user,session,message,mode='auto',rerun_of=None):
    if mode not in {'auto','laya','llm'}:raise ValueError('Choose auto, laya or llm analysis mode')
    source=db.one('''SELECT m.content FROM messages m JOIN sessions s ON s.id=m.session_id
        WHERE m.id=? AND m.session_id=? AND s.user_id=? AND m.role='user' ''',(message,session,user))
    if not source:raise LookupError('Prompt not found')
    now=time.time()
    db.execute('''INSERT OR IGNORE INTO prompt_analysis(message_id,user_id,session_id,requested_mode,
        rerun_of_message_id,source_hash,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)''',
        (message,user,session,mode,rerun_of,fingerprint(source['content']),now,now))


def stored(db,user,session,message):
    row=db.one('''SELECT a.* FROM prompt_analysis a JOIN messages m ON m.id=a.message_id
        JOIN sessions s ON s.id=m.session_id WHERE a.message_id=? AND a.user_id=? AND a.session_id=?
        AND s.user_id=? AND m.id>s.context_floor
        AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id)''',(message,user,session,user))
    if not row:return None
    source=db.one('SELECT content FROM messages WHERE id=?',(message,))
    if row['source_hash']!=fingerprint(source['content']):return None
    result=json.loads(row['analysis_json']) if row['analysis_json'] else {'status':row['status']}
    for mid,digest in result.get('source_hashes',{}).items():
        visible=db.one('''SELECT m.content FROM messages m JOIN sessions s ON s.id=m.session_id
            WHERE m.id=? AND s.id=? AND s.user_id=? AND m.id>s.context_floor
            AND NOT EXISTS(SELECT 1 FROM context_exclusions x WHERE x.message_id=m.id)''',(mid,session,user))
        if not visible or fingerprint(visible['content'])!=digest:
            return {'status':'unavailable','requested_mode':row['requested_mode'],
                'rerun_of_message_id':row['rerun_of_message_id'],'error':'Analysis hidden because contributing conversation context changed'}
    return {**result,'requested_mode':row['requested_mode'],'rerun_of_message_id':row['rerun_of_message_id']}


def save(db,user,session,message,result):
    from .eval_capture import redact
    body=json.dumps(redact(result),ensure_ascii=False,allow_nan=False)
    if len(body)>100000:raise ValueError('Turn analysis exceeds storage budget')
    db.execute('''UPDATE prompt_analysis SET status=?,analysis_json=?,updated_at=?
        WHERE message_id=? AND user_id=? AND session_id=?''',
        (result.get('status','completed'),body,time.time(),message,user,session))


def stage(db,user,session,message,name,backend,reason=None):
    result=stored(db,user,session,message)
    if not result:return
    result.setdefault('stages',{})[name]={'backend':backend,'reason':reason}
    save(db,user,session,message,result)


def context_continuation(analysis,current,active):
    """Reuse an owned broad context for a confidently resolved follow-up.

    A reference to an existing result set is task evidence, not a newly named
    entity. Entity-specific and historical requests still use the full resolver.
    This consumes the same validated analysis in every classifier mode.
    """
    if not analysis or not analysis.get('accepted') or not active:return None
    state=active['state'];p=analysis.get('prediction') or {}
    if state.get('scope')!='topic' or p.get('topics')!=[state.get('topic')]:return None
    if set(p.get('memory_scopes',[]))&{'entity_context','history'}:return None
    if not ((analysis.get('semantic_flags') or {}).get('references')
        or p.get('dialogue_act') in {'follow_up','clarification_answer','correction','acknowledgement'}):return None
    safe={'answer_question','explain','research','recommend','compare','plan','summarize','check_availability',
        'spending_aggregation','transaction_lookup','benefit_lookup','offer_lookup','account_lookup'}
    if not p.get('intents') or not set(p['intents'])<=safe:return None
    confidence=min((p.get('confidence') or {}).get(k,0) for k in ('topics','intents','dialogue_act'))
    from .nlu_policy import confidence_threshold
    if confidence<confidence_threshold(analysis.get('requested_mode','auto')):return None
    entities=[e for e in p.get('entities',[]) if e['source_message']==current['id']]
    subjects={'restaurant','hotel','product','person','organization','venue','event','model','website','other_entity'}
    if any(e['type'] in subjects for e in entities):return None
    fresh=[{'key':e['type'],'value':e['text'],'kind':'constraint','source_message':current['id'],'quote':e['text']}
        for e in entities if e.get('condition','stated')=='stated' and e['type']!='other_parameter']
    fresh={a['key']:a for a in fresh}
    attrs=([a for a in state['attributes'] if a['key'] not in fresh]+list(fresh.values()))[-16:]
    return {'context_ref':'C'+str(active['number']),'supporting_context_refs':[],
        'topic':state['topic'],'scope':'topic','scope_kind':'topic','focus_entities':[],'entity_identities':[],
        'use_topic_memory':p.get('memory_required',True),'label':state['topic'],'intent':', '.join(p['intents']),
        'attributes':attrs,'memory_needs':state['memory_needs'],
        'source_message_ids':sorted({current['id'],*(a['source_message'] for a in attrs)}),
        'standalone':False,'confidence':confidence,
        'reason':'Validated follow-up retains the owned broad topic; existing result references do not create entity identities.'}


def context_proposal(analysis,current,active=None):
    """Conservative fast path; entity identity and ambiguous follow-ups use LLM."""
    continuation=context_continuation(analysis,current,active)
    if continuation:return continuation
    if not analysis or not analysis.get('accepted'):return None
    task=analysis.get('tool_task') or {}
    from availability.capabilities import CAPABILITIES
    bounded=task.get('bounded') and task.get('action_status')=='resolved' and task.get('action') in CAPABILITIES and not CAPABILITIES[task['action']].mutation
    if analysis.get('requested_mode')=='llm' and not bounded:return None
    if analysis.get('backend') not in {'gliner','laya','hybrid'} and not (task.get('bounded') and task.get('action_status')=='resolved'):return None
    if any(analysis.get('semantic_flags',{}).values()):return None
    p=analysis['prediction']
    if p['dialogue_act']!='standalone_request' or len(p['topics'])!=1:return None
    if p['complexity']=='high' or not set(p['intents'])<={'answer_question','explain','research','recommend','compare','check_availability',
        'spending_aggregation','transaction_lookup','benefit_lookup','offer_lookup','account_lookup'}:return None
    if any(e['type'] in {'restaurant','hotel','product','person','organization','venue','event','model','website','other_entity','other_parameter'} for e in p['entities']):return None
    from .knowledge.storage import DOMAIN_TERMS
    topic=p['topics'][0];vocabulary=DOMAIN_TERMS.get(topic.casefold())
    if not vocabulary:return None
    attrs=[{'key':e['type'],'value':e['text'],'kind':'constraint','source_message':e['source_message'],
        'quote':e['text']} for e in p['entities'] if e['source_message']==current['id'] and e['condition']=='stated'][:16]
    return {'context_ref':None,'supporting_context_refs':[],'topic':topic,'scope':'topic','scope_kind':'topic',
        'focus_entities':[],'entity_identities':[],'use_topic_memory':p['memory_required'],
        'label':topic,'intent':', '.join(p['intents']),'attributes':attrs,
        'memory_needs':[' '.join(vocabulary)[:180]],'source_message_ids':[current['id']],
        'standalone':True,'confidence':min(p['confidence'][k] for k in ('topics','intents','dialogue_act')),
        'reason':'Source-checked field-level classification; canonical context reuse is validated by the resolver.'}


def research_proposal(analysis,context):
    """Only simple, complete tasks use a deterministic ResearchDecision adapter."""
    if not analysis or analysis.get('requested_mode')=='llm' or analysis.get('backend') not in {'gliner','laya','hybrid'} or not analysis.get('accepted'):return None
    if any(analysis.get('semantic_flags',{}).values()):return None
    p=analysis['prediction'];intents=set(p['intents'])
    if p['dialogue_act']!='standalone_request' or len(p['topics'])!=1 or p['complexity']=='high':return None
    if any(context.get(k) for k in ('pending_availability','travel_draft','completed_work','attached_files','browser_preview')):return None
    if len(context.get('active_request_messages',[]))>1:return None
    safe={'answer_question','explain','research','recommend','compare','spending_aggregation','transaction_lookup'}
    if not intents or not intents<=safe:return None
    if intents&{'spending_aggregation','transaction_lookup'}:
        return {'requires_research':False,'availability_domains':[]}
    topic=p['topics'][0];text=context['current_user_message']['content']
    if topic=='Dining' and intents&{'research','recommend','compare'}:
        return {'requires_research':True,'recommendation_domain':'dining','availability_domains':[],
            'specialist_research':[{'domain':'dining','goal':text}],'research_surface':'web'}
    # Travel dependencies, website execution and preference interpretation retain
    # the complete existing LLM router rather than dropping fields to fit hints.
    if topic in {'Travel','Shopping'}:return None
    external=bool(intents&{'research','recommend','compare'})
    return {'requires_research':external,'availability_domains':[],
        'main_research_topics':[text] if external else [],'research_surface':'web' if external else 'none'}
