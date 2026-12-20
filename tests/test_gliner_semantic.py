"""Model schema adaptation and mode-specific gates, without parser fallbacks."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest

from personal_agent import config
from personal_agent.nlu import TurnAnalyzer
from personal_agent.nlu_schema import prepare
from personal_agent.nlu_merge import select
from personal_agent.nlu_policy import confidence_threshold,apply
from personal_agent.system1 import Gatekeeper
from test_turn_analysis import Judge,prediction
from test_model_interpretation import TEXT,extracted
from test_system1_gatekeeper import new_run


@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_eighty_percent_gate_is_applied_to_analysis_and_native_tool_selection(database,users,monkeypatch,user_index):
    monkeypatch.setattr(config,'NLU_CONFIDENCE',.8)
    user=users[user_index]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',TEXT)
    prepare(database,user,sid,mid,'auto')
    p=prediction(mid,topics=['Travel'],action='travel_search_rooms',entities=extracted(mid),
        confidence={head:.81 for head in prediction(mid).confidence})
    raw={};p=type(p).model_validate(apply(p,raw))
    a=TurnAnalyzer(database,Judge(p));a.model=object()
    a._extract=Mock(return_value=(p,raw))
    try:
        result=await a.analyze(user,sid,mid)
        assert result['accepted'] and result['confidence_threshold']==.8
        assert not a.llm.calls
        context={'session_id':sid,'turn_analysis':result,
            'current_user_message':database.one('SELECT * FROM messages WHERE id=?',(mid,)),
            'active_context':{'context_id':'C1','source_message_ids':[mid]},'execution_architecture':'deepagent_system1_v2'}
        await Gatekeeper(SimpleNamespace(db=database)).plan(user,sid,new_run(database,user,sid),context)
        assert context['system1_gate']['route']=='direct_tool'
        assert context['system1_gate']['parameters']['limit']==3
        context['turn_analysis']={**result,'requested_mode':'laya'}
        await Gatekeeper(SimpleNamespace(db=database)).plan(user,sid,new_run(database,user,sid),context)
        assert context['system1_gate']['route']=='system2'
    finally:await a.close()


async def test_below_eighty_still_repairs_uncertain_field_without_reextracting_locked_entities(database,users,monkeypatch):
    monkeypatch.setattr(config,'NLU_CONFIDENCE',.8)
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',TEXT)
    prepare(database,user,sid,mid,'auto')
    p=prediction(mid,topics=['Travel'],action='travel_search_rooms',entities=extracted(mid))
    p=p.model_copy(update={'confidence':{**p.confidence,'complexity':.79}})
    raw={};p=type(p).model_validate(apply(p,raw))
    a=TurnAnalyzer(database,Judge(prediction(mid,topics=['Travel'],action='travel_search_rooms')));a.model=object()
    a._extract=Mock(return_value=(p,raw))
    try:
        result=await a.analyze(user,sid,mid)
        assert result['accepted'] and result['llm_requested_fields']==['complexity']
        assert len(a.llm.calls)==1
        assert {e['backend'] for e in result['entity_sources']}=={'gliner'}
    finally:await a.close()


def test_thresholds_remain_mode_specific(monkeypatch):
    monkeypatch.setattr(config,'NLU_CONFIDENCE',.8);monkeypatch.setattr(config,'LAYA_CONFIDENCE',.85)
    assert confidence_threshold('auto')==.8
    assert confidence_threshold('laya')==confidence_threshold('llm')==.85


@pytest.mark.parametrize('overlap',[False,True])
def test_conflicting_model_count_roles_cannot_be_locked_by_lower_threshold(overlap):
    p=prediction(1,entities=[
        dict(type='quantity',text='2',source_message=1,start=0,end=1,confidence=.81),
        dict(type='adults' if overlap else 'quantity',text='2 people' if overlap else '3',
            source_message=1,start=0 if overlap else 9,end=8 if overlap else 10,confidence=.99),
        dict(type='city',text='Oslo',source_message=1,start=12,end=16,confidence=.99)])
    s=select(p,{},'2 people 3  Oslo',.8)
    assert [e['type'] for e in s['locked_entities']]==['city']
    assert len(s['uncertain_entities'])==2 and 'entities' in s['pending']
    assert s['entity_conflicts']


def test_native_labels_map_to_canonical_fields_without_reading_user_text(database,fake_tensor_runtime):
    class Schema:
        def __init__(self):self.heads=[]
        def classification(self,name,*args,**kwargs):self.heads.append(name);return self
        def entities(self,*args,**kwargs):return self
        def structure(self,name):self.heads.append(name);return self
        def field(self,*args,**kwargs):return self
    text='Find two rooms for three guests';history='CURRENT REQUEST: '+text+'\nPRIOR CONTEXT: museums in Lisbon'
    class Model:
        def __init__(self):self.calls=[]
        def create_schema(self):return Schema()
        def extract(self,source,schema,**kwargs):
            self.calls.append((source,schema.heads))
            if 'complexity' in schema.heads:return {'topics':[{'label':'Travel','confidence':.91}],
                'intents':[{'label':'recommend','confidence':.92}],
                'complexity':{'label':'single_lookup','confidence':.93}}
            if 'dialogue_act' in schema.heads:return {'dialogue_act':{'label':'follow_up','confidence':.94}}
            if 'action' in schema.heads:return {'action':{'label':'dated hotel search','confidence':.95}}
            if 'request_parameters' in schema.heads:return {'request_parameters':[{'adults':[{'text':'three guests','start':19,'end':31,'confidence':.82}]}]}
            return {'entities':{'number of guests':[{'text':'three guests','start':19,'end':31,'confidence':.82}]}}
    a=TurnAnalyzer(database);a.model=Model()
    try:
        p,raw=a._extract(text,9,['Travel'],history)
        assert p.complexity=='low' and p.confidence['complexity']==.93
        assert p.entities[0].type=='adults' and p.entities[0].text=='three guests'
        assert p.entities[0].confidence==.82 and p.entities[0].source_message==9
        assert p.entities[0].start==19 and p.entities[0].end==31
        assert a.model.calls[0][0]==text
        assert a.model.calls[1]==(history,['dialogue_act'])
        assert raw['_model_complexity']['label']=='single_lookup'
        assert p.action=='travel_search_rooms' and p.confidence['action']==.95
        assert raw['_model_action']=={'label':'dated hotel search','confidence':.95}
    finally:a.laya.close();a.executor.shutdown(wait=False)


@pytest.mark.parametrize('quantity_score',[.79,.8,.97])
@pytest.mark.parametrize('conflict',[None,'structured','ner'])
def test_native_structured_roles_keep_scores_spans_and_conflicting_counts(database,fake_tensor_runtime,quantity_score,conflict):
    text='Find 3 five-star hotels, or 4 hotels, for 2 guests in Oslo.'
    def span(value,score):
        start=text.index(value)
        return dict(text=value,start=start,end=start+len(value),confidence=score)
    class Schema:
        def __init__(self):self.heads=[]
        def classification(self,name,*args,**kwargs):self.heads.append(name);return self
        def entities(self,*args,**kwargs):return self
        def structure(self,name):self.heads.append(name);return self
        def field(self,*args,**kwargs):return self
    class Model:
        def create_schema(self):return Schema()
        def extract(self,source,schema,**kwargs):
            assert source==text
            if 'complexity' in schema.heads:return {
                'topics':[{'label':'Travel','confidence':.99}],
                'intents':[{'label':'recommend','confidence':.99}],
                'complexity':{'label':'single_lookup','confidence':.99},
                'dialogue_act':{'label':'standalone_request','confidence':.99}}
            if 'action' in schema.heads:return {'action':{'label':'dated hotel search','confidence':.94}}
            if 'request_parameters' in schema.heads:return {'request_parameters':[{
                'quantity':[span('3',quantity_score)]+([span('4',.95)] if conflict=='structured' else []),
                'star_rating':[span('five-star',.91)],'adults':[span('2',.93)],'rooms':[]}]}
            return {'entities':{'city':[span('Oslo',.99)],'quantity':[span('3',.6)]+([span('4',.95)] if conflict=='ner' else []),
                'number of guests':[span('2 guests',.9)]}}
    a=TurnAnalyzer(database);a.model=Model()
    try:
        p,raw=a._extract(text,19,['Travel'])
        selection=select(p,raw,text,.8)
        quantity=next(e for e in p.entities if e.type=='quantity' and e.text=='3')
        assert quantity.confidence==quantity_score and quantity.source_message==19
        assert text[quantity.start:quantity.end]==quantity.text
        assert p.confidence['action']==.94 and p.action=='travel_search_rooms'
        assert (selection['pending'].get('entities') is not None)==(quantity_score<.8 or conflict is not None)
        if conflict:
            assert {e.text for e in p.entities if e.type=='quantity'}=={'3','4'}
            assert selection['entity_conflicts']
        assert raw['_parameter_ner_candidates']['quantity'][0]['confidence']==.6
    finally:a.laya.close();a.executor.shutdown(wait=False)


@pytest.mark.parametrize('role_score,ambiguous,covered',[(.79,False,False),(.8,False,True),(.99,False,True),(.99,True,False)])
def test_generic_date_deduplication_preserves_unmatched_and_ambiguous_evidence(database,fake_tensor_runtime,role_score,ambiguous,covered):
    text='Arrive May 12 and consider May 14.'
    def span(value,score):
        start=text.index(value)
        return dict(text=value,start=start,end=start+len(value),confidence=score)
    class Schema:
        def __init__(self):self.heads=[]
        def classification(self,name,*args,**kwargs):self.heads.append(name);return self
        def entities(self,*args,**kwargs):return self
        def structure(self,name):self.heads.append(name);return self
        def field(self,*args,**kwargs):return self
    class Model:
        def create_schema(self):return Schema()
        def extract(self,source,schema,**kwargs):
            if 'complexity' in schema.heads:return {
                'topics':[{'label':'Travel','confidence':.99}],
                'intents':[{'label':'recommend','confidence':.99}],
                'complexity':{'label':'single_lookup','confidence':.99},
                'dialogue_act':{'label':'standalone_request','confidence':.99}}
            if 'action' in schema.heads:return {'action':{'label':'dated hotel search','confidence':.94}}
            if 'request_parameters' in schema.heads:return {'request_parameters':[]}
            return {'entities':{'date':[span('May 12',.6),span('May 14',.7)],
                'check_in':[span('May 12',role_score)],'check_out':[span('May 12',.99)] if ambiguous else []}}
    a=TurnAnalyzer(database);a.model=Model()
    try:
        p,raw=a._extract(text,11,['Travel'])
        dates=[e.text for e in p.entities if e.type=='date']
        assert ('May 12' not in dates)==covered
        assert 'May 14' in dates
        assert next(e for e in p.entities if e.type=='check_in').confidence==role_score
        assert 'entities' in select(p,raw,text,.8)['pending']
    finally:a.laya.close();a.executor.shutdown(wait=False)
