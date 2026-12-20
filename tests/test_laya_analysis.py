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
    assert {v[0] for v in mapping.values()}|set(spec).intersection(HEADS)|{'memory_required'}==set(HEADS)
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
    patch={k:{'value':['Travel'] if k=='topics' else ['compare'] if k=='intents' else [],'confidence':.96}
        for k in selection['pending'] if k!='entities'}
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
    assert set(selected['pending'])=={'entities'}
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


def test_targeted_checks_confirm_only_agreeing_low_confidence_heads():
    from personal_agent.laya_classifier import coverage_questions
    answers,mapping=confident_answers()
    answers['complexity']=choice_answer(['low','medium','high'],'low',score=.65)
    answers['dialogue_act']=choice_answer(list(questions(TOPICS)[0]['dialogue_act']['criteria']),'standalone_request',score=.6)
    spec=coverage_questions(answers,mapping,.85)
    assert {'bounded_task','standalone_request'}<=set(spec)
    for score in [.84,.9]:
        coverage={key:choice_answer(['yes','no'],'yes',score) for key in ['bounded_task','standalone_request']}
        p,raw=convert(answers,mapping,TOPICS,.85,coverage)
        selected=select(p,raw,'Find dining options',.85,entity_review=True,backend='laya')
        assert ('complexity' in selected['pending'])==(score<.85)
        assert ('dialogue_act' in selected['pending'])==(score<.85)
        assert selected['field_sources']['complexity']['verification']['confidence']==score
    answers['complexity']=choice_answer(['low','medium','high'],'high',score=.99)
    assert 'bounded_task' not in coverage_questions(answers,mapping,.85)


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
        assert set(r['llm_requested_fields'])=={'topics','intents','entities'}
        assert all(r['field_sources'][k]['backend']==('hybrid' if k in {'topics','intents'} else 'laya') for k in HEADS)
        assert r['field_sources']['memory_required']['derived_from']=='memory_scopes'
        assert r['entity_sources'][0]['backend']=='grounded_parser' and r['prediction']['entities'][0]['text']=='phoenix'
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
