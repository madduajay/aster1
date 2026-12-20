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
            if 'action' in schema.heads:return {'action':{'label':'travel_search_rooms','confidence':.95}}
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
    finally:a.laya.close();a.executor.shutdown(wait=False)
