"""Laya is independently selectable, field-scoped, local and auditable."""
import asyncio,json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock,Mock
import pytest
from personal_agent.laya_classifier import questions,convert,LayaClassifier,MODEL_ID,REVISION
from personal_agent.nlu import TurnAnalyzer,HEADS
from personal_agent.nlu_schema import TOPICS,INTENTS,prepare,stored,migrate,context_proposal,research_proposal
from personal_agent.nlu_merge import select
from test_turn_analysis import Judge,prediction
from availability.analysis_policy import policy,mode_context,gliner_allowed
from availability.contracts import Task


def choice_answer(options,chosen,score=.99,entropy=.12):
    tail=(1-score)/(len(options)-1)
    return {'choice':chosen,'probabilities':{v:score if v==chosen else tail for v in options},
        'confidence':entropy,'answer_confidence':score}


def confident_answers(topics=TOPICS):
    spec,mapping=questions(topics);answers={}
    for key,q in spec.items():
        options=list(q['criteria'])
        chosen={'complexity':'low','memory_required':'no','dialogue_act':'standalone_request',
            'subagents':'dining','memory_scopes':'none'}.get(key)
        if chosen is None:chosen=next((v for v in ('Dining','recommend') if v in options),'none')
        answers[key]=choice_answer(options,chosen)
    return answers,mapping


def test_all_classifications_and_custom_topics_are_covered_without_large_choice_sets():
    spec,mapping=questions(TOPICS+['Gardening'])
    assert {v[0] for v in mapping.values()}|set(spec).intersection(HEADS)|{'memory_required'}==set(HEADS)-{'action'}
    assert 'memory_required' not in spec  # Derived from the same saved-information scope question.
    assert any('Gardening' in labels for head,labels in mapping.values() if head=='topics')
    assert {v for head,labels in mapping.values() if head=='intents' for v in labels}==set(INTENTS)-{'unknown'}
    assert all(len(q['criteria'])<=7 for q in spec.values())
    assert len(spec)<20


def test_multiple_labels_in_same_choice_group_are_repaired_without_losing_retained_label():
    from personal_agent.nlu_merge import merge
    answers,mapping=confident_answers();p,raw=convert(answers,mapping,TOPICS,.85)
    selection=select(p,raw,'Compare restaurant and hotel options',.85,entity_review=True,backend='laya')
    assert selection['retained']['topics']==['Dining']
    assert selection['pending']['topics']=='multilabel_coverage_requires_review'
    assert 'Travel' in selection['candidates']['topics']
    patch={k:{'value':['Travel'] if k=='topics' else ['compare'] if k=='intents' else 'planning_or_reasoning' if k=='action' else [],'confidence':.96}
        for k in selection['pending'] if k!='entities'}
    for key in ('topics','intents'):
        if key in patch:patch[key]['value']=[*selection['retained'].get(key,[]),*patch[key]['value']]
    patch['entities']=[]
    merged=merge(selection,patch,lambda e:e)
    assert set(merged['base']['topics'])=={'Dining','Travel'}
    assert set(merged['base']['intents'])=={'recommend','compare'}


def test_option_probability_is_used_instead_of_entropy():
    answers,mapping=confident_answers()
    p,raw=convert(answers,mapping,TOPICS,.85)
    assert p.confidence['topics']==.99 and p.confidence['complexity']==.99
    assert answers['topics_0']['confidence']==.12
    selection=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert selection['retained']['topics']==['Dining']
    assert selection['retained']['intents']==['recommend']


def test_complete_multilabel_checks_keep_confident_heads_local():
    answers,mapping=confident_answers()
    coverage={k:choice_answer(['complete','additional'],'complete') for k in ['topics','intents']}
    p,raw=convert(answers,mapping,TOPICS,.85,coverage)
    selected=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert set(selected['pending'])=={'action','entities'}
    assert selected['field_sources']['memory_required']['derived_from']=='memory_scopes'
    assert selected['base']['memory_required'] is False


def test_additional_or_uncertain_coverage_still_requires_field_repair():
    answers,mapping=confident_answers()
    for score,choice in [(.99,'additional'),(.84,'complete')]:
        coverage={'topics':choice_answer(['complete','additional'],choice,score=score),
            'intents':choice_answer(['complete','additional'],'complete')}
        p,raw=convert(answers,mapping,TOPICS,.85,coverage)
        selected=select(p,raw,'Find dining and hotel options',.85,entity_review=True,backend='laya')
        assert selected['pending']['topics']=='multilabel_coverage_requires_review'
        assert selected['retained']['topics']==['Dining']


def test_uncertain_heads_go_to_existing_ner_call_without_redundant_local_confirmation():
    from personal_agent.laya_classifier import coverage_questions
    answers,mapping=confident_answers()
    answers['complexity']=choice_answer(['low','medium','high'],'low',score=.65)
    answers['dialogue_act']=choice_answer(list(questions(TOPICS)[0]['dialogue_act']['criteria']),'standalone_request',score=.6)
    spec=coverage_questions(answers,mapping,.85)
    assert not {'bounded_task','standalone_request'}&set(spec)
    coverage={key:choice_answer(['complete','additional'],'complete') for key in ['topics','intents']}
    p,raw=convert(answers,mapping,TOPICS,.85,coverage)
    selected=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert {'complexity','dialogue_act','entities'}<=set(selected['pending'])
    assert p.confidence['complexity']==.65 and p.confidence['dialogue_act']==.6


def test_positive_memory_scope_derives_need_without_assuming_full_scope_coverage():
    spec,mapping=questions(TOPICS);answers,_=confident_answers()
    answers['memory_scopes']=choice_answer(spec['memory_scopes']['criteria'],'entity_context',score=.99)
    p,raw=convert(answers,mapping,TOPICS,.85)
    selected=select(p,raw,'Tell me about that restaurant',.85,entity_review=True,backend='laya')
    assert p.memory_required and p.confidence['memory_required']==.99
    assert 'memory_required' not in selected['pending'] and 'memory_scopes' in selected['pending']


def test_inconsistent_reported_answer_probability_is_rejected():
    answers,mapping=confident_answers();answers['topics_0']['answer_confidence']=.5
    with pytest.raises(ValueError,match='disagrees'):convert(answers,mapping,TOPICS,.85)


def test_many_uncertain_topics_do_not_erase_a_confident_topic():
    topics=TOPICS+[f'Custom topic {i}' for i in range(36)]
    spec,mapping=questions(topics);answers,_=confident_answers(topics)
    for key,(head,labels) in mapping.items():
        if head=='topics' and any(v.startswith('Custom topic') for v in labels):
            answers[key]=choice_answer(spec[key]['criteria'],labels[0],score=.6)
    p,raw=convert(answers,mapping,topics,.85)
    assert 'topics' not in raw['_review_heads']
    selection=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert selection['retained']['topics']==['Dining']


def test_confident_route_needs_corroboration_and_missing_route_is_reviewed():
    spec,_=questions(TOPICS);answers,mapping=confident_answers()
    answers['subagents']=choice_answer(spec['subagents']['criteria'],'both')
    p,raw=convert(answers,mapping,TOPICS,.85)
    selection=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert selection['retained']['subagents']==['dining']
    assert 'travel' in selection['candidates']['subagents']
    answers['subagents']=choice_answer(spec['subagents']['criteria'],'neither')
    p,raw=convert(answers,mapping,TOPICS,.85)
    selection=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert selection['pending']['subagents']=='conflicting_topic_and_subagent'


@pytest.mark.parametrize('bad',[{}, {'choice':'yes','probabilities':{'yes':float('nan'),'no':.01}},
    {'choice':'yes','probabilities':{'yes':.2,'no':.8}}, {'choice':'yes','probabilities':{'yes':.99,'no':.3}}])
def test_invalid_native_probabilities_fail_to_fallback(bad):
    answers,mapping=confident_answers();answers['topics_0']=bad
    with pytest.raises(ValueError):convert(answers,mapping,TOPICS,.85)


async def test_laya_keeps_confident_labels_and_repairs_coverage_and_entities(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','show me some dining venues in phoenix')
    prepare(database,uid,sid,mid,'laya');judge=Judge(prediction(mid,intents=['recommend'],entities=[{'type':'city','text':'phoenix','source_message':mid,'start':30,'end':37,'confidence':.99}]));a=TurnAnalyzer(database,judge)
    answers,mapping=confident_answers();p,raw=convert(answers,mapping,TOPICS,.85)
    a.laya.extract=AsyncMock(return_value=(p,raw,{'answers':answers,'question_count':len(answers)}))
    a._extract=Mock(side_effect=AssertionError('Auto Laya must never use GLiNER'))
    try:
        r=await a.analyze(uid,sid,mid)
        assert r['accepted'] and r['backend']=='hybrid' and r['requested_mode']=='laya'
        assert set(r['llm_requested_fields'])=={'action','topics','intents','entities'}
        assert all(r['field_sources'][k]['backend']==('hybrid' if k in {'topics','intents'} else 'llm' if k=='action' else 'laya') for k in HEADS)
        assert r['field_sources']['memory_required']['derived_from']=='memory_scopes'
        assert r['entity_sources'][0]['backend']=='llm' and r['prediction']['entities'][0]['text']=='phoenix'
        assert r['gliner_attempt'] is None and r['laya_attempt']['model']==MODEL_ID
        assert r['timings_ms']['gliner']==0 and r['laya_attempt']['revision']==REVISION
        assert stored(database,uid,sid,mid)['requested_mode']=='laya'
        assert context_proposal(r,{'id':mid,'content':'show me some dining venues in phoenix'})
        assert research_proposal(r,{'current_user_message':{'id':mid,'content':'show me some dining venues in phoenix'}})
        assert len(judge.calls)==1;a._extract.assert_not_called()
    finally:await a.close()


async def test_laya_unavailable_uses_full_llm_without_gliner(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Find restaurants')
    prepare(database,uid,sid,mid,'laya');judge=Judge(prediction(mid));a=TurnAnalyzer(database,judge)
    a.laya.extract=AsyncMock(side_effect=RuntimeError('Unavailable'));a._extract=Mock(side_effect=AssertionError('No GLiNER'))
    try:
        r=await a.analyze(uid,sid,mid)
        assert r['accepted'] and r['backend']=='llm' and len(judge.calls)==1
        assert r['fallback_reason']=='laya_unavailable_or_prediction_invalid'
        a._extract.assert_not_called()
    finally:await a.close()


@pytest.mark.parametrize('topic',['Dining','Travel','Spending','Benefits','Gardening'])
def test_laya_compacts_output_without_removing_entity_vocabulary_or_uncertainty(database,topic):
    from personal_agent.nlu_schema import COMMON_ENTITIES,DOMAIN_ENTITIES,Entity
    from personal_agent.nlu_merge import patch_schema
    from typing import get_args,get_origin
    p=prediction(7,topics=[topic],confidence={head:.6 for head in HEADS})
    s=select(p,{},'Find options',.85,entity_review=True,backend='laya')
    a=TurnAnalyzer(database)
    try:
        schema,messages=a.repair_spec(s,{'id':7,'role':'user','content':'Find options'},[])
        request=json.loads(messages[-1].content)
        assert get_origin(schema.model_fields['entities'].annotation) is list
        assert get_args(schema.model_fields['entities'].annotation)==(Entity,)
        assert set(request['fields_to_resolve'])==set(s['pending'])
        assert set(COMMON_ENTITIES)<=set(request['entity_types'])
        assert set(DOMAIN_ENTITIES.get(topic,{}))<=set(request['entity_types'])
        assert request['list_repair_semantics']=='complete_set_v1'
        assert 'uncertain_candidates' not in request
        assert 'Historical checkpoint facts retain their cited sources' in messages[0].content
        assert len(json.dumps(schema.model_json_schema()))<len(json.dumps(patch_schema(s['pending'],request['entity_types']).model_json_schema()))
    finally:a.laya.close();a.executor.shutdown(wait=False)


async def test_laya_native_raw_metadata_keeps_ner_sources_and_reports_usage(database,users):
    from langchain_core.messages import AIMessage
    from test_model_interpretation import TEXT,extracted
    from personal_agent.nlu_policy import apply
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user',TEXT)
    prepare(database,uid,sid,mid,'laya')
    p=prediction(mid,topics=['Travel'],action='travel_search_rooms',entities=extracted(mid))
    p=type(p).model_validate(apply(p))
    class AuditedJudge(Judge):
        def with_structured_output(self,schema,**kwargs):
            assert kwargs['include_raw'] is True
            assert 'reasoning_effort' not in kwargs
            invoke=super().with_structured_output(schema,**kwargs).ainvoke
            async def wrapped(messages,**config):
                return {'parsed':await invoke(messages,**config),'parsing_error':None,
                    'raw':AIMessage(content='',usage_metadata={'input_tokens':120,'output_tokens':80,'total_tokens':200})}
            return NS(ainvoke=wrapped)
    a=TurnAnalyzer(database,AuditedJudge(p));a._extract=Mock(side_effect=AssertionError('No GLiNER'))
    a.laya.extract=AsyncMock(return_value=(p.model_copy(update={'entities':[]}),{},{}))
    try:
        result=await a.analyze(uid,sid,mid)
        assert result['accepted'] and len(result['prediction']['entities'])==8
        assert {e['backend'] for e in result['entity_sources']}=={'llm'}
        call=result['analysis_llm_calls'][0]
        assert call['usage']['total_tokens']==200
        assert call['payload_profile']['entity_output']=='present_spans_array'
        assert all(call[k]>=0 for k in ('provider_roundtrip_ms','prepare_ms','validation_merge_ms'))
        a._extract.assert_not_called()
    finally:await a.close()


def test_uncertain_core_shares_coverage_and_action_with_required_llm_ner():
    class Model:
        tok=NS(encode=lambda *args,**kwargs:[1]*30)
        def __init__(self):self.calls=[]
        def predict(self,text,schema):
            self.calls.append(schema);answers={}
            for key,q in schema.items():
                chosen={'complexity':'low','dialogue_act':'standalone_request'}.get(key)
                if chosen is None:chosen=next((v for v in ('Travel','recommend') if v in q['criteria']),'none')
                answers[key]=choice_answer(q['criteria'],chosen,score=.65 if key=='complexity' else .99)
            return {'answers':answers,'usage':{}}
    c=LayaClassifier();c.model=Model();c._action=Mock(side_effect=AssertionError('Unnecessary action inference'))
    try:
        p,raw,details=c._infer('Find hotel rooms',TOPICS)
        assert len(c.model.calls)==1 and details['native_predict_calls']==1
        assert details['coverage_deferred_to_llm_ner'] and details['action_deferred_to_llm_ner']
        selected=select(p,raw,'Find hotel rooms',.85,entity_review=True,backend='laya')
        assert {'topics','intents','complexity','action','entities'}<=set(selected['pending'])
        assert selected['retained']['topics']==['Travel']
        assert p.confidence['complexity']==.65 and p.confidence['action']==0
        c._action.assert_not_called()
    finally:c.close()


async def test_llm_only_bypasses_both_local_models(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Find restaurants')
    prepare(database,uid,sid,mid,'llm');a=TurnAnalyzer(database,Judge(prediction(mid)))
    a.laya.extract=AsyncMock(side_effect=AssertionError('No Laya'));a._extract=Mock(side_effect=AssertionError('No GLiNER'))
    try:
        r=await a.analyze(uid,sid,mid);assert r['backend']=='llm'
        a.laya.extract.assert_not_awaited();a._extract.assert_not_called()
    finally:await a.close()


def test_old_analysis_table_migrates_without_losing_existing_audits(database,users):
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Old prompt')
    with database.connect() as c:
        sql=c.execute("SELECT sql FROM sqlite_master WHERE name='prompt_analysis'").fetchone()[0]
        c.execute('DROP TABLE prompt_analysis');c.execute(sql.replace("'auto','laya','llm'","'auto','llm'"))
    prepare(database,uid,sid,mid,'auto');migrate(database);migrate(database)
    assert stored(database,uid,sid,mid)['requested_mode']=='auto'
    new=database.message(uid,sid,'user','New Laya prompt');prepare(database,uid,sid,new,'laya')
    assert stored(database,uid,sid,new)['requested_mode']=='laya'


async def test_busy_laya_worker_does_not_queue_unbounded_inference(monkeypatch):
    c=LayaClassifier();c.model=object();c.inflight=asyncio.get_running_loop().create_future()
    try:
        with pytest.raises(RuntimeError,match='busy'):await c.extract('Hello',TOPICS)
    finally:c.inflight.cancel();c.close()


def test_current_task_is_classified_without_replaying_historical_requests():
    current='Compare these three options. Do not search again.'
    history='CURRENT REQUEST: '+current+'\nPRIOR CONTEXT: Find hotels and book a room.'
    class Model:
        tok=NS(encode=lambda *args,**kwargs:[1]*30)
        def __init__(self):self.calls=[]
        def predict(self,text,schema):
            self.calls.append((text,schema))
            answers={}
            for key,q in schema.items():
                options=q['criteria']
                chosen={'complexity':'high','dialogue_act':'follow_up',
                    'topics':'complete','intents':'complete'}.get(key)
                if chosen is None:chosen=next((v for v in ('Travel','compare') if v in options),'none')
                answers[key]=choice_answer(options,chosen)
            return {'answers':answers,'usage':{}}
    c=LayaClassifier();c.model=Model()
    try:
        p,raw,details=c._infer(current,TOPICS,history)
        assert p.action=='planning_or_reasoning' and p.intents==['compare']
        assert details['classification_input_scope']=='current_prompt_only'
        assert details['dialogue_input_scope']=='conversation'
        assert details['entity_backend']=='llm' and p.entities==[]
        assert [set(q) for text,q in c.model.calls if text==history]==[{'dialogue_act'}]
        assert all(text==current for text,q in c.model.calls if set(q)!={'dialogue_act'})
        assert details['native_predict_calls']==3
        assert not details['action_model_called']
        selected=select(p,raw,current,.85,entity_review=True,backend='laya')
        assert set(selected['pending'])=={'entities'}
    finally:c.close()


def test_single_turn_batches_independent_native_questions_and_rejects_lost_context():
    class Model:
        tok=NS(encode=lambda *args,**kwargs:[1]*30)
        def __init__(self):self.calls=[];self.truncate=False
        def predict(self,text,schema):
            self.calls.append((text,schema))
            answers={}
            for key,q in schema.items():
                chosen={'complexity':'high','dialogue_act':'standalone_request',
                    'topics':'complete','intents':'complete'}.get(key)
                if chosen is None:chosen=next((v for v in ('Travel','explain') if v in q['criteria']),'none')
                answers[key]=choice_answer(q['criteria'],chosen)
            return {'answers':answers,'usage':{'state_tokens_dropped':int(self.truncate)}}
    c=LayaClassifier();c.model=Model()
    try:
        p,raw,details=c._infer('Explain hotel cancellation policies',TOPICS)
        assert 'dialogue_act' in c.model.calls[0][1]
        assert details['native_predict_calls']==2
        c.model.truncate=True
        with pytest.raises(ValueError,match='truncated'):c._infer('Explain these policies',TOPICS,'Earlier conversation')
    finally:c.close()


def test_laya_mode_is_retained_by_specialist_policy_and_never_allows_gliner():
    t=Task(request_id='laya-policy',user_id='u',session_id='s',source_message_id=1,analysis_mode='laya',queries=[{'domain':'dining','criteria':{}}])
    assert Task.model_validate_json(t.model_dump_json()).analysis_mode=='laya'
    token=mode_context.set('laya')
    try:assert not gliner_allowed() and not policy('laya')['gliner_allowed']
    finally:mode_context.reset(token)


def test_uncertain_laya_topic_does_not_lock_a_conflicting_specialist_route():
    answers,mapping=confident_answers();answers['topics_0']=choice_answer(questions(TOPICS)[0]['topics_0']['criteria'],'Dining',score=.6)
    p,raw=convert(answers,mapping,TOPICS,.85)
    selection=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
    assert selection['pending']['subagents']=='unresolved_topic_requires_agent_review'
    assert not selection['retained'].get('subagents')


def test_memory_service_accepts_laya_mode_with_owned_context_proposal(database,users):
    from fastapi.testclient import TestClient
    from personal_agent import config
    from personal_agent.knowledge.app import create_app
    from personal_agent.knowledge.security import MemorySecurity
    from test_active_context import service,Router
    uid=users[0]['id'];sid=database.new_session(uid);mid=database.message(uid,sid,'user','Find dining venues')
    kernel=service(database,Router(lambda r:(_ for _ in ()).throw(AssertionError('Unneeded LLM context routing'))))
    analysis={'requested_mode':'laya','backend':'laya','accepted':True,'prediction':prediction(mid,intents=['recommend']).model_dump()}
    with TestClient(create_app(kernel),base_url='https://memory.test') as client:
        assert 'laya' in client.get('/health').json()['analysis_modes']
        result=client.post('/v1/resolve_context',headers=MemorySecurity(config.RUNTIME).headers(uid),
            json={'args':[sid,mid],'kwargs':{'analysis_mode':'laya','turn_analysis':analysis},'asynchronous':True})
        assert result.status_code==200
        assert result.json()['resolved_context']['method']=='laya'


async def test_model_startup_serializes_transformers_imports(monkeypatch):
    from personal_agent import config
    monkeypatch.setattr(config,'NLU_ENABLED',True);monkeypatch.setattr(config,'LAYA_ENABLED',True)
    a=TurnAnalyzer(None);order=[]
    def gliner():order.append('gliner_loaded');a.model=object()
    def laya():
        assert order==['gliner_loaded']
        order.append('laya_loaded');a.laya.model=object()
    a._load=gliner;a.laya._load=laya
    try:
        a.warm();await a.loading;await a.laya.loading
        assert order==['gliner_loaded','laya_loaded'] and a.laya.health()['ready']
    finally:await a.close()
