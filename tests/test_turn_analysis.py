"""Routing escape hatch and provenance regressions. No model downloads/inference."""
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock

import pytest

from personal_agent.nlu import TurnAnalyzer,HEADS
from personal_agent.nlu_schema import Prediction,LLMPrediction,prepare,stored,context_proposal,research_proposal
from personal_agent.service import Service
from personal_agent.knowledge.active_context import ActiveContextResolver,ContextDecision
from personal_agent.nlu_merge import select,merge,patch_schema
from pydantic import ValidationError
import json


def prediction(mid,**updates):
    data=dict(topics=['Dining'],intents=['research'],complexity='low',memory_required=False,
        memory_scopes=[],subagents=['dining'],dialogue_act='standalone_request',
        confidence={head:.96 for head in HEADS},entities=[])
    return Prediction.model_validate({**data,**updates})


class Judge:
    model_name='fixture-llm'
    def __init__(self,result):self.result=result;self.calls=[]
    def with_structured_output(self,schema,**kwargs):
        async def invoke(messages,**kwargs):
            self.calls.append(messages)
            if schema.__name__=='CapabilityActionRepair':
                request=json.loads(messages[-1].content)
                return schema.model_validate({'action':request['proposed_action'],'confidence':.99})
            if schema is LLMPrediction:return LLMPrediction.model_validate(self.result.model_dump())
            request=json.loads(messages[-1].content);result={}
            for key in request['fields_to_resolve']:
                if key=='entities':
                    values=self.result.model_dump()['entities'];annotation=schema.model_fields[key].annotation
                    result[key]=({kind:[e for e in values if e['type']==kind] for kind in annotation.model_fields}
                        if hasattr(annotation,'model_fields') else values)
                elif key=='entity_conditions':
                    result[key]=[{**e,'condition':'stated','confidence':.99} for e in request['entity_conditions_to_resolve']]
                else:
                    value=getattr(self.result,key);locked=request['retained_labels'].get(key,[])
                    if isinstance(value,list):
                        value=(list(dict.fromkeys([*locked,*value])) if request.get('list_repair_semantics')=='complete_set_v1'
                            else [v for v in value if v not in locked])
                    result[key]={'value':value,'confidence':self.result.confidence[key]}
            return schema.model_validate(result)
        return SimpleNamespace(ainvoke=invoke)


async def test_llm_override_never_calls_local_model_and_is_cached(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Research restaurants')
    prepare(database,user,sid,mid,'llm');judge=Judge(prediction(mid));analyzer=TurnAnalyzer(database,judge)
    analyzer.model=object();analyzer._extract=Mock(side_effect=AssertionError('Local model must be bypassed'))
    try:
        first=await analyzer.analyze(user,sid,mid);second=await analyzer.analyze(user,sid,mid)
        assert first==second and first['backend']=='llm' and first['requested_mode']=='llm'
        assert first['gliner_attempt'] is None and len(judge.calls)==1
        analyzer._extract.assert_not_called()
    finally:await analyzer.close()


async def test_auto_records_low_confidence_attempt_before_llm_fallback(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Research restaurants')
    low=prediction(mid,confidence={head:.6 for head in HEADS});judge=Judge(prediction(mid))
    analyzer=TurnAnalyzer(database,judge);analyzer.model=object();analyzer._extract=lambda *args:(low,{})
    try:
        result=await analyzer.analyze(user,sid,mid)
        assert result['backend']=='llm' and result['fallback_reason']=='uncertain_fields'
        assert result['gliner_attempt']['prediction']['confidence']['intents']==.6
        assert result['score_type']=='per_field'
    finally:await analyzer.close()


async def test_high_confidence_local_result_and_entity_provenance(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Research restaurants in Boston')
    entity=dict(type='city',text='Boston',source_message=mid,start=24,end=30,confidence=.98,condition='stated')
    p=prediction(mid,entities=[entity]);judge=Judge(p)
    analyzer=TurnAnalyzer(database,judge);analyzer.model=object();analyzer._extract=lambda *args:(p,{})
    try:
        result=await analyzer.analyze(user,sid,mid)
        assert result['backend']=='gliner' and judge.calls==[]
        assert result['prediction']['entities'][0]['source_message']==mid
        assert stored(database,users[1]['id'],sid,mid) is None
        database.execute('INSERT INTO context_exclusions VALUES(?,?)',(mid,'withdrawn'))
        assert stored(database,user,sid,mid) is None
    finally:await analyzer.close()


async def test_rerun_is_new_owned_execution_and_rejects_active_work(database,users):
    user=users[0]['id'];other=users[1]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','Research restaurants')
    service=Service(database,SimpleNamespace(model=None,research_model=None,browsers=SimpleNamespace()))
    service._submit=AsyncMock(return_value={'run_id':'new-run'})
    try:
        with pytest.raises(LookupError):await service.rerun(other,sid,mid)
        service._submit.assert_not_awaited()
        await service.rerun(user,sid,mid)
        assert service._submit.call_args.kwargs==dict(attachment_ids=[],analysis_mode='llm',rerun_of=mid)
        assert database.one('SELECT content FROM messages WHERE id=?',(mid,))['content']=='Research restaurants'
        database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES(?,?,?,'running',0)",('busy',user,sid))
        with pytest.raises(ValueError,match='active task'):await service.rerun(user,sid,mid)
        assert service._submit.await_count==1
    finally:await service.analyzer.close()


def test_routing_adapters_do_not_override_forced_llm_or_entity_scope():
    analysis={'backend':'gliner','accepted':True,'prediction':prediction(7).model_dump()}
    assert context_proposal(analysis,{'id':7})['scope']=='topic'
    analysis['requested_mode']='llm'
    assert context_proposal(analysis,{'id':7}) is None
    assert research_proposal(analysis,{}) is None
    analysis['requested_mode']='auto'
    analysis['prediction']['entities']=[dict(type='restaurant',text='Semma',source_message=7,start=0,end=5,confidence=.99,condition='stated')]
    assert context_proposal(analysis,{'id':7}) is None
    analysis['backend']='llm'
    assert research_proposal(analysis,{}) is None


@pytest.mark.parametrize('backend',['gliner','laya','hybrid'])
@pytest.mark.parametrize('topic',['Dining','Travel'])
def test_standalone_topic_availability_reuses_analysis_without_resolving_it_again(backend,topic):
    p=prediction(7).model_dump();p.update(topics=[topic],intents=['recommend','check_availability'])
    analysis={'backend':backend,'requested_mode':'laya' if backend=='laya' else 'auto','accepted':True,'prediction':p}
    assert context_proposal(analysis,{'id':7})['topic']==topic
    p['entities']=[dict(type='hotel' if topic=='Travel' else 'restaurant',text='Named Place',
        source_message=7,start=0,end=11,confidence=.99,condition='stated')]
    assert context_proposal(analysis,{'id':7}) is None
    p['entities']=[];p['dialogue_act']='follow_up'
    assert context_proposal(analysis,{'id':7}) is None


async def test_context_resolver_forced_llm_ignores_local_proposal(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Research restaurants')
    decision=ContextDecision(context_ref=None,topic='Dining',scope='topic',scope_kind='topic',label='Dining',
        intent='Research restaurants',attributes=[],memory_needs=['restaurant cuisine dining preferences'],
        source_message_ids=[mid],standalone=True,confidence=.97,reason='Current prompt establishes Dining.')
    invoke=AsyncMock(return_value=decision)
    router=SimpleNamespace(with_structured_output=lambda *args,**kwargs:SimpleNamespace(ainvoke=invoke))
    resolver=ActiveContextResolver(database,router)
    result=await resolver.resolve(user,sid,mid,turn_analysis={'backend':'gliner','accepted':True,
        'prediction':prediction(mid).model_dump()},analysis_mode='llm')
    invoke.assert_awaited_once()
    assert result['method']=='llm'


def phoenix(mid):
    p=prediction(mid,topics=['Dining','General'],intents=['recommend'],complexity='medium',memory_required=True,
        confidence=dict(zip(HEADS,[.542,.964,.862,.624,.274,.955,.707,.99])),
        entities=[dict(type='city',text='phoenix',source_message=mid,start=30,end=37,confidence=.999,condition='stated')])
    raw={key:{'label':getattr(p,key),'confidence':p.confidence[key]} for key in HEADS}
    raw.update(topics=[{'label':'Dining','confidence':.958},{'label':'General','confidence':.542}],
        intents=[{'label':'recommend','confidence':.964}],memory_required={'label':'yes','confidence':.624},
        memory_scopes=[{'label':'none','confidence':.274}],subagents=[{'label':'dining','confidence':.955}])
    return p,raw


async def test_phoenix_repairs_only_uncertain_fields_and_keeps_scores(database,users):
    user=users[0]['id'];sid=database.new_session(user);text='show me some dining venues in phoenix'
    mid=database.message(user,sid,'user',text);p,raw=phoenix(mid)
    # The repair model would prefer low complexity, a different intent, and
    # another city if it were allowed to reclassify the entire prompt.
    judge=Judge(prediction(mid,intents=['research'],complexity='low',entities=[]))
    analyzer=TurnAnalyzer(database,judge);analyzer.model=object();analyzer._extract=lambda *args:(p,raw)
    try:
        result=await analyzer.analyze(user,sid,mid);final=result['prediction']
        assert result['backend']=='hybrid' and result['accepted']
        assert set(result['llm_requested_fields'])=={'memory_required','memory_scopes','dialogue_act'}
        assert final['topics']==['Dining'] and final['intents']==['recommend'] and final['complexity']=='medium'
        assert final['confidence']['topics']==.958 and final['confidence']['intents']==.964
        assert final['entities'][0]['text']=='phoenix' and final['entities'][0]['confidence']==.999
        assert result['field_sources']['topics']['backend']=='gliner'
        assert result['field_sources']['memory_required']['backend']=='llm'
        assert result['entity_sources'][0]['backend']=='gliner'
        assert context_proposal(result,{'id':mid})['topic']=='Dining'
        assert research_proposal(result,{'current_user_message':{'id':mid,'content':text}})['specialist_research'][0]['domain']=='dining'
    finally:await analyzer.close()


@pytest.mark.parametrize('topic',['Dining','Travel','Shopping','Benefits','Astronomy'])
def test_field_selection_is_topic_independent(topic):
    p=prediction(7,topics=[topic,'General']);p=p.model_copy(update={'confidence':{head:.96 for head in HEADS}})
    raw={'topics':[{'label':topic,'confidence':.97},{'label':'General','confidence':.53}]}
    result=select(p,raw,'Please research options',.85)
    assert result['base']['topics']==[topic] and 'topics' not in result['pending']
    assert result['field_sources']['topics']['confidence']==.97
    if topic=='Astronomy':assert 'entities' in result['pending']


@pytest.mark.parametrize('backend',['gliner','laya'])
def test_uncertain_list_labels_cannot_remove_retained_topic(backend):
    p=prediction(7,topics=['Dining','Travel'])
    s=select(p,{'topics':[{'label':'Dining','confidence':.98},{'label':'Travel','confidence':.61}]},'Find options',.85,backend=backend)
    if backend=='laya':
        with pytest.raises(ValueError,match='retained label'):
            merge(s,{'topics':{'value':[],'confidence':.95}},lambda e:e)
    else:
        assert s['list_repair_semantics']=='additions'
        assert merge(s,{'topics':{'value':[],'confidence':.95}},lambda e:e)['base']['topics']==['Dining']
    repaired=merge(s,{'topics':{'value':['Dining'],'confidence':.95}},lambda e:e)
    assert repaired['base']['topics']==['Dining']
    assert repaired['field_sources']['topics']['retained_values']==['Dining']


def test_repair_schema_rejects_overwriting_locked_fields():
    schema=patch_schema(['memory_required'])
    with pytest.raises(ValidationError):schema.model_validate({'memory_required':{'value':False,'confidence':.9},
        'intents':{'value':['cancel_booking'],'confidence':1.0}})


@pytest.mark.parametrize('head',['topics','intents'])
def test_complete_label_schema_rejects_empty_delta(head):
    with pytest.raises(ValidationError):
        patch_schema([head]).model_validate({head:{'value':[],'confidence':0}})


@pytest.mark.parametrize('topic',['Dining','Travel','Spending','Benefits','Gardening'])
@pytest.mark.parametrize('confidence',[0,.61,.96])
def test_complete_coverage_confidence_is_preserved_without_a_floor(topic,confidence):
    p=prediction(7,topics=[topic])
    s=select(p,{'topics':[{'label':topic,'confidence':.9958}],
        '_coverage_review_heads':['topics']},'Find options',.85,backend='laya')
    assert s['pending']['topics']=='multilabel_coverage_requires_review'
    values={key:[] if key=='entities' else {'value':s['base'][key],'confidence':.96}
        for key in s['pending']}
    values['topics']={'value':[topic],'confidence':confidence}
    patch=patch_schema(s['pending']).model_validate(values)
    repaired=merge(s,patch.model_dump(),lambda e:e)
    assert repaired['base']['topics']==[topic]
    assert repaired['base']['confidence']['topics']==confidence
    assert repaired['field_sources']['topics']['value_scores']=={topic:.9958}
    assert repaired['field_sources']['topics']['confidence_scope']=='complete_set_v1'


def test_saved_legacy_delta_repair_remains_readable():
    p=prediction(7,topics=['Travel'])
    s=select(p,{'topics':[{'label':'Travel','confidence':.9958}],
        '_coverage_review_heads':['topics']},'Find options',.85,backend='laya')
    s.pop('list_repair_semantics')
    values={key:[] if key=='entities' else {'value':s['base'][key],'confidence':.96}
        for key in s['pending']}
    values['topics']={'value':[],'confidence':.96}
    patch=patch_schema(s['pending'],list_semantics='additions').model_validate(values)
    repaired=merge(s,patch.model_dump(),lambda e:e)
    assert repaired['base']['topics']==['Travel']
    assert repaired['field_sources']['topics']['confidence_scope']=='additions'


def test_entity_repair_cannot_overwrite_confident_span():
    p=prediction(7,entities=[dict(type='city',text='Boston',source_message=7,start=0,end=6,confidence=.99),
        dict(type='party_size',text='2',source_message=7,start=7,end=8,confidence=.6)])
    s=select(p,{},'Boston 2',.85)
    replacement={'type':'restaurant','text':'Boston','source_message':7,'start':0,'end':6,'confidence':.99,'condition':'stated'}
    party={'type':'party_size','text':'2','source_message':7,'start':7,'end':8,'confidence':.93,'condition':'stated'}
    repaired=merge(s,{'entities':[replacement,party]},lambda e:e)
    assert [(e['type'],e['text']) for e in repaired['base']['entities']]==[('city','Boston'),('party_size','2')]
    assert [e['backend'] for e in repaired['entity_sources']]==['gliner','llm']


def test_negation_repairs_only_entity_condition():
    p=prediction(7,entities=[dict(type='cuisine',text='Italian',source_message=7,start=3,end=10,confidence=.99)])
    s=select(p,{},'no Italian',.85)
    assert set(s['pending'])=={'entity_conditions'}
    patch={'entity_conditions':[dict(type='cuisine',source_message=7,start=3,end=10,condition='excluded',confidence=.97)]}
    repaired=merge(s,patch,lambda e:e)
    assert repaired['base']['entities'][0]['confidence']==.99
    assert repaired['base']['entities'][0]['condition']=='excluded'
    assert repaired['entity_sources'][0]['backend']=='gliner'
    assert repaired['entity_sources'][0]['condition_backend']=='llm'


async def test_failed_partial_repair_keeps_confident_fields(database,users):
    user=users[0]['id'];sid=database.new_session(user);text='show me some dining venues in phoenix'
    mid=database.message(user,sid,'user',text);p,raw=phoenix(mid)
    failing=SimpleNamespace(with_structured_output=lambda *a,**kw:SimpleNamespace(ainvoke=AsyncMock(side_effect=RuntimeError('provider failure'))))
    analyzer=TurnAnalyzer(database,failing);analyzer.model=object();analyzer._extract=lambda *args:(p,raw)
    try:
        result=await analyzer.analyze(user,sid,mid)
        assert result['status']=='partial' and not result['accepted']
        assert result['prediction']['topics']==['Dining'] and result['prediction']['entities'][0]['text']=='phoenix'
        assert result['prediction']['memory_required'] is None
        assert set(result['unresolved_fields'])=={'memory_required','memory_scopes','dialogue_act'}
        assert context_proposal(result,{'id':mid}) is None
    finally:await analyzer.close()
