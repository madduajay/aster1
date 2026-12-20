"""Closed follow-ups resolve pending fields through native provider output."""
import json
from unittest.mock import Mock,AsyncMock
import pytest
from langchain_core.messages import AIMessage,AIMessageChunk
from langchain_core.outputs import ChatResult,ChatGeneration,ChatGenerationChunk
from langchain_openai import ChatOpenAI
from dining_test_helpers import agent_service,submit_agent
from personal_agent.nlu_schema import Prediction,stored
from personal_agent.nlu_policy import apply
from test_turn_analysis import prediction
from test_system1_middleware import HOTEL

FOLLOW='Using only the three hotels you just listed, compare them for a romantic stay. Do not search again or recheck availability.'


@pytest.mark.parametrize('mode',['auto','laya'])
@pytest.mark.parametrize('user_index',[0,5,-1])
@pytest.mark.parametrize('uncertain_topics',[False,True])
async def test_native_answer_also_repairs_interpretation_without_second_call(database,users,monkeypatch,mode,user_index,uncertain_topics):
    user=users[user_index]['id'];sid=database.new_session(user);service=agent_service(database)
    service.engine.model=ChatOpenAI(model='gpt-5.4-mini',api_key='sk-test',use_responses_api=True)
    service.analyzer.llm=Mock(with_structured_output=Mock(side_effect=AssertionError('No separate repair is necessary')))
    service.memory.save_declared_name=service.memory_gateway.legacy.save_declared_name
    service.analyzer.model=object();calls=[]
    def local(text,mid,*args):
        first='2099-12-21' in text
        pairs=[('city','New York'),('check_in','2099-12-21'),('check_out','2099-12-30'),('adults','2 people'),('rooms','1 room'),('star_rating','5')] if first else []
        entities=[]
        for kind,value in pairs:
            at=text.index(value+' star') if kind=='star_rating' else text.index(value)
            entities.append(dict(type=kind,text=value,source_message=mid,start=at,end=at+len(value),confidence=.99))
        p=prediction(mid,action='travel_search_rooms' if first else 'planning_or_reasoning',topics=['Travel'],
            intents=['research'] if first else ['compare'],complexity='low' if first else 'high',entities=entities)
        raw={'_conversation_context':not first};p=Prediction.model_validate(apply(p,raw))
        if not first:raw['_entity_review_required']=True
        if not first and uncertain_topics:
            raw['topics']=[{'label':'Travel','confidence':.6}]
            p=p.model_copy(update={'confidence':{**p.confidence,'topics':.6}})
        return p,raw
    service.analyzer._extract=Mock(side_effect=local)
    if mode=='laya':
        async def laya(text,topics,**kwargs):
            mid=database.one("SELECT id FROM messages WHERE session_id=? AND role='user' ORDER BY id DESC",(sid,))['id']
            p,raw=local(text.split('\nPRIOR CONTEXT')[0].removeprefix('CURRENT REQUEST (classify only this request): '),mid)
            # Laya has no NER; simple task still needs its one LLM entity call.
            if p.complexity=='low':return p,raw,{}
            return p.model_copy(update={'entities':[]}),raw,{}
        service.analyzer.laya.extract=AsyncMock(side_effect=laya)
    records=[{'id':str(i),'name':'Hotel '+name,'city':'New York','total_price':2835+198*i,'stars':5,
        'source_urls':['https://example.com/hotel-'+str(i)]} for i,name in enumerate(['Alpha','Beta','Gamma'])]
    caller=AsyncMock(return_value={'status':'completed','records':records,'sources':[{'url':r['source_urls'][0],'title':r['name']} for r in records]})
    monkeypatch.setattr('availability.discovery.call_unified',caller)
    async def generate(self,messages,**kwargs):
        calls.append(messages)
        from personal_agent.nlu_merge import COMBINED_INTERPRETATION_INSTRUCTIONS
        compact=next(m.content for m in messages if isinstance(m.content,str) and m.content.startswith(COMBINED_INTERPRETATION_INSTRUCTIONS))
        envelope=json.loads(compact[len(COMBINED_INTERPRETATION_INSTRUCTIONS)+1:])
        assert 'current_message' not in envelope and 'recent_dialogue' not in envelope and 'checkpoint_facts' not in envelope
        scoped=next(json.loads(m.content.split(': ',1)[1]) for m in messages
            if isinstance(m.content,str) and m.content.startswith('Current scoped Aster context'))
        assert not {'prediction','tool_task','deferred_fields'}&set(scoped['turn_analysis'])
        assert scoped['turn_analysis']['checkpoint_entities']
        assert sum(getattr(m,'type',None)=='human' and m.content==FOLLOW for m in messages)==1
        schema=kwargs['response_format']['json_schema']['schema']
        assert 'turn_interpretation' in schema['properties']
        ref=schema['properties']['turn_interpretation']['$ref'].split('/')[-1]
        fields=schema['$defs'][ref]['properties']
        assert 'dialogue_act' in fields # contradictory confident standalone must be reviewed
        mid=database.one("SELECT id FROM messages WHERE session_id=? AND role='user' ORDER BY id DESC",(sid,))['id']
        patch={}
        if 'topics' in fields:patch['topics']={'value':['Travel'],'confidence':.99}
        if 'dialogue_act' in fields:patch['dialogue_act']={'value':'follow_up','confidence':.99}
        if 'entities' in fields:
            at=FOLLOW.index('romantic');patch['entities']=[dict(type='occasion',text='romantic',source_message=mid,start=at,end=at+8,confidence=.99,condition='stated',name=None)]
        if 'entity_conditions' in fields:patch['entity_conditions']=[]
        call=next(m.tool_call_id for m in messages if m.type=='tool')
        content={'parts':[{'text':'Hotel Alpha, Hotel Beta and Hotel Gamma are compared from the saved records. Hotel Alpha is my recommendation.','tool_call_ids':[call]}], 'turn_interpretation':patch}
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=json.dumps(content)))])
    async def stream(self,messages,**kwargs):
        result=await generate(self,messages,**kwargs)
        yield ChatGenerationChunk(message=AIMessageChunk(content=result.generations[0].message.content))
    monkeypatch.setattr(ChatOpenAI,'_agenerate',generate);monkeypatch.setattr(ChatOpenAI,'_astream',stream)
    try:
        # Establish the same native checkpoint with an accepted model result.
        from test_system1_middleware import analyzer
        original=service.analyzer.analyze
        service.analyzer.analyze=AsyncMock(side_effect=analyzer(database,'auto'))
        first=await submit_agent(service,user,sid,HOTEL)
        service.analyzer.analyze=original
        result=await service.submit(user,sid,FOLLOW,analysis_mode=mode)
        from test_agent import wait_service
        await wait_service(service,result['run_id'])
        assert database.one('SELECT status,error FROM runs WHERE id=?',(result['run_id'],))['status']=='completed'
        mid=database.one("SELECT id FROM messages WHERE session_id=? AND role='user' ORDER BY id DESC",(sid,))['id']
        value=stored(database,user,sid,mid)
        assert value['status']=='completed' and value['accepted']
        assert value['deferred_resolved_by']=='native_deepagent_structured_response'
        assert value['prediction']['dialogue_act']=='follow_up'
        assert all(e['source_message']==mid for e in value['prediction']['entities'])
        assert value['checkpoint_entities'] and all(e['source_message']<mid for e in value['checkpoint_entities'])
        assert value.get('analysis_llm_calls',[])==[] and value['main_interpretation_llm_calls']==1
        assert any(e['backend']=='llm' for e in value['entity_sources'])
        assert len(calls)==1;caller.assert_awaited_once()
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='system1_result_reused'",(result['run_id'],))
        profile=json.loads(database.one("SELECT payload FROM events WHERE run_id=? AND kind='combined_interpretation_prompt'",(result['run_id'],))['payload'])
        assert profile['context_analysis_chars']<profile['legacy_context_analysis_chars']
    finally:await service.close();await service.engine.client.close()


@pytest.mark.parametrize('reasoning',[True,False])
def test_native_gliner_schema_omits_exact_tool_head_for_confident_reasoning(database,reasoning,fake_tensor_runtime):
    from personal_agent.nlu import TurnAnalyzer
    class Schema:
        def __init__(self):self.heads=[]
        def classification(self,name,*args,**kwargs):self.heads.append(name);return self
        def entities(self,*args,**kwargs):return self
    class Model:
        def __init__(self):self.schemas=[]
        def create_schema(self):
            schema=Schema();self.schemas.append(schema);return schema
        def extract(self,text,schema,**kwargs):
            if 'complexity' in schema.heads:
                return {k:[{'label':v,'confidence':.99}] if k in {'topics','intents'} else {'label':v,'confidence':.99}
                    for k,v in {'topics':'Travel','intents':'compare' if reasoning else 'research','complexity':'high' if reasoning else 'low','dialogue_act':'standalone_request'}.items()}
            return {'entities':{},**({'action':{'label':'travel_search_rooms','confidence':.99}} if 'action' in schema.heads else {})}
    a=TurnAnalyzer(database);a.model=Model()
    p,raw=a._extract('Compare these options' if reasoning else 'Show available hotel rooms',1,['Travel'])
    assert len(a.model.schemas)==(2 if reasoning else 3)
    assert all('action' not in schema.heads for schema in a.model.schemas[:2])
    if not reasoning:assert 'action' in a.model.schemas[2].heads
    assert raw['_action_classification_skipped'] is reasoning
    assert p.action==('planning_or_reasoning' if reasoning else 'travel_search_rooms')
    a.executor.shutdown(wait=False)


def test_current_prompt_validation_cannot_accept_old_entity_source(database):
    from personal_agent.nlu import TurnAnalyzer
    from personal_agent.nlu_merge import patch_schema
    schema=patch_schema(['entities'])
    entity=dict(type='city',text='Phoenix',source_message=54,start=0,end=7,confidence=.99)
    source={'id':55,'role':'user','content':'Phoenix'}
    analyzer=TurnAnalyzer(database)
    old=prediction(55,entities=schema.model_validate({'entities':[entity]}).entities)
    assert analyzer._validate(old,[source]).entities==[]
    valid=prediction(55,entities=[{**entity,'source_message':55}])
    assert analyzer._validate(valid,[source]).entities[0].source_message==55
    analyzer.executor.shutdown(wait=False)


async def test_resolved_new_topic_refreshes_context_through_native_model_hook(database,users):
    from types import SimpleNamespace
    from personal_agent.system1_middleware import System1Middleware
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Compare these and explain dining nearby')
    current=database.one('SELECT * FROM messages WHERE id=?',(mid,))
    completed={'accepted':True,'status':'completed','prediction':prediction(mid,topics=['Dining'],intents=['compare']).model_dump()}
    service=SimpleNamespace(db=database,analyzer=SimpleNamespace(complete_deferred=Mock(return_value=completed)),prepare_system1_context=AsyncMock())
    context={'session_id':sid,'current_user_message':current,'turn_analysis':{'status':'deferred'},
        'completed_evidence_plan':{'calls':[{'topic':'Travel'}]}}
    runtime=SimpleNamespace(context=SimpleNamespace(user_id=uid,run_id='run',data=context))
    patch=await System1Middleware(service).aafter_model({'structured_response':{'parts':[],'turn_interpretation':{}}},runtime)
    assert patch['jump_to']=='model' and patch['structured_response'] is None
    service.prepare_system1_context.assert_awaited_once()
    assert context['_interpretation_needs_native_planning']


def test_structured_deferred_request_preserves_scores_through_redaction(database,users):
    from personal_agent.nlu_schema import prepare,save
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Compare these records')
    prepare(database,user,sid,mid,'auto')
    confidence=.999051034450531
    save(database,user,sid,mid,{'status':'deferred','deferred_request':{'system':'Resolve current fields',
        'request':{'locked_entities':[{'type':'city','confidence':confidence}]}}})
    result=stored(database,user,sid,mid)
    request=json.loads(json.dumps(result['deferred_request']['request']))
    assert request['locked_entities'][0]['confidence']==confidence


async def test_invalid_combined_ner_repairs_only_failed_spans(database,users):
    from personal_agent.nlu import TurnAnalyzer,DeferredEntitySourceError
    from personal_agent.nlu_schema import prepare,save
    from personal_agent.nlu_merge import select
    user=users[0]['id'];sid=database.new_session(user)
    text='Compare these three options for a romantic stay.'
    mid=database.message(user,sid,'user',text);prepare(database,user,sid,mid,'laya')
    p=prediction(mid,topics=['Travel'],intents=['compare'],complexity='high',action='planning_or_reasoning')
    raw={'_conversation_context':True};p=Prediction.model_validate(apply(p,raw))
    selected=select(p,raw,text,.85,entity_review=True,backend='laya')
    assert set(selected['pending'])=={'entities'}
    value={'status':'deferred','requested_mode':'laya','accepted':False,'prediction':selected['base'],
        'deferred_selection':selected,'deferred_fields':['entities'],'timings_ms':{'laya':1,'gliner':0,'llm':0}}
    save(database,user,sid,mid,value)
    def entity(kind,word):
        start=text.index(word);return dict(type=kind,text=word,source_message=mid,start=start,end=start+len(word),confidence=.99)
    valid=entity('occasion','romantic stay');fixed=entity('quantity','three')
    bad={**fixed,'text':'3'}
    patch={'entities':[valid,bad]};a=TurnAnalyzer(database)
    repaired=Mock(ainvoke=AsyncMock(return_value={'entities':[fixed]}))
    a.llm=Mock(with_structured_output=Mock(return_value=repaired))
    try:
        with pytest.raises(DeferredEntitySourceError) as caught:a.complete_deferred(user,sid,mid,patch,123)
        result=await a.fallback_deferred(user,sid,mid,entity_error=caught.value,main_duration_ms=123)
        assert result['accepted'] and result['main_resolution_ms']==123
        assert result['prediction']['intents']==['compare']
        assert {e['text'] for e in result['prediction']['entities']}=={'three','romantic stay'}
        assert result['deferred_entity_repair']
        assert result['analysis_llm_calls'][0]['fields']==['entities']
        schema=a.llm.with_structured_output.call_args.args[0]
        assert set(schema.model_fields)=={'entities'}
        sources={e['type']:e['resolution_stage'] for e in result['entity_sources']}
        assert sources=={'occasion':'main_deepagent','quantity':'llm_entity_repair'}
    finally:await a.close()


@pytest.mark.parametrize('topic',['Dining','Travel','Spending','Gardening'])
def test_combined_prompt_preserves_memory_and_repairs_without_duplicate_payload(topic):
    from copy import deepcopy
    from personal_agent.nlu_merge import combined_repair_request,entity_key
    from personal_agent.system1_middleware import model_context,checkpoint_context
    e=dict(type='other_parameter',text='avoid crowds',source_message=9,start=0,end=12,condition='unknown',confidence=.97)
    fields={'topics':'uncertain_labels','entities':'uncovered','entity_conditions':'polarity'}
    source={'current_message':{'id':9,'content':'avoid crowds'},'recent_dialogue':[{'content':'prior utterance'}],
        'checkpoint_facts':[{'text':'source-grounded fact'}],'fields_to_resolve':fields,
        'locked_fields':{'complexity':'high','memory_required':True,'action':'planning_or_reasoning'},
        'retained_labels':{'topics':[topic],'intents':[]},'uncertain_candidates':{'topics':['Events']},
        'locked_entities':[e],'uncertain_entities':[],'entity_conditions_to_resolve':[{k:e[k] for k in ('type','source_message','start','end')}],
        'entity_types':{'other_parameter':'Other explicit parameter'},'topic_examples':[topic,'Events']}
    analysis={'status':'deferred','requested_mode':'auto','backend':'gliner','prediction':{'topics':[topic],'entities':[e]},
        'deferred_fields':list(fields),'tool_task':{'action':'planning_or_reasoning'},'checkpoint_entities':[{'source_message':7,'text':'prior fact'}],
        'deferred_request':{'system':'Full standalone classifier instructions','request':source}}
    context={'turn_analysis':analysis,'shared_memory':{'L1':['verified note'],'L2':['relationship'],'L3':['summary']},
        'memory_publication':{'version':3,'watermarks':{'conversation':{'through_turn':2}}},
        'uncovered_memory_events':[{'id':'pending-event','text':'new relevant fact'}],
        'harness_turns':[{'source_message_id':7,'resolved_context':{'topic':topic},'resolved_task':{'parameters':{'location':'Phoenix'}},'memory_reference':{'version':3}}]}
    before=deepcopy(context);compact=model_context(context,combined_interpretation=True);regular=model_context(context)
    payload=combined_repair_request(analysis,9)
    assert context==before
    assert payload['fields_to_resolve']==fields
    assert payload['locked_fields']=={'complexity':'high','action':'planning_or_reasoning'}
    assert payload['locked_entities']==[e] and payload['condition_entity_indices']==[0]
    assert {entity_key(payload['locked_entities'][i]) for i in payload['condition_entity_indices']}=={entity_key(e)}
    assert not {'current_message','recent_dialogue','checkpoint_facts','entity_conditions_to_resolve'}&set(payload)
    assert payload['retained_labels']=={'topics':[topic]}
    for key in ('shared_memory','memory_publication','uncovered_memory_events','turn_parameters'):
        assert compact[key]==regular[key]
    assert compact['turn_analysis']['checkpoint_entities']==analysis['checkpoint_entities']
    assert not {'prediction','tool_task','deferred_fields'}&set(compact['turn_analysis'])
    assert checkpoint_context(context)['turn_analysis']['prediction']==analysis['prediction']
