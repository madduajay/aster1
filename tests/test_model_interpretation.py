"""Model-path boundaries: no prompt parser can supply classifications/entities."""
from unittest.mock import Mock,AsyncMock
import pytest
from personal_agent.nlu import TurnAnalyzer,HEADS
from personal_agent.nlu_schema import prepare
from personal_agent.nlu_policy import apply
from personal_agent.model_tasks import contract
from personal_agent.task_parameters import parameters_for
from test_turn_analysis import Judge,prediction

TEXT='Show 3 five-star hotels in New York with a swimming pool for 2 people and 1 room, check in 2099-12-21 and check out 2099-12-30.'


def extracted(mid):
    pairs=[('quantity','3'),('star_rating','five-star'),('city','New York'),('amenity','swimming pool'),
        ('adults','2 people'),('rooms','1 room'),('check_in','2099-12-21'),('check_out','2099-12-30')]
    return [dict(type=kind,text=value,source_message=mid,start=TEXT.index(value),end=TEXT.index(value)+len(value),confidence=.99,condition='stated') for kind,value in pairs]


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_modes_use_requested_model_for_entities_and_classification(database,users,monkeypatch,mode,user_index):
    user=users[user_index]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',TEXT)
    prepare(database,user,sid,mid,mode)
    p=prediction(mid,topics=['Travel'],action='travel_search_rooms',entities=extracted(mid))
    p=type(p).model_validate(apply(p))
    a=TurnAnalyzer(database,Judge(p));a.model=object()
    a._extract=Mock(return_value=(p,{'_route_authority':'execution_gate','_derived_fields':{k:'task_context_policy' for k in ('memory_required','memory_scopes','subagents')}}))
    local_laya=p.model_copy(update={'entities':[]})
    a.laya.extract=AsyncMock(return_value=(local_laya,{'_route_authority':'execution_gate','_derived_fields':{k:'task_context_policy' for k in ('memory_required','memory_scopes','subagents')}},{}))
    try:
        result=await a.analyze(user,sid,mid)
        assert result['accepted']
        assert {e['backend'] for e in result['entity_sources']}==({'gliner'} if mode=='auto' else {'llm'})
        if mode=='auto':a._extract.assert_called_once();a.laya.extract.assert_not_awaited();assert not a.llm.calls
        elif mode=='laya':a._extract.assert_not_called();a.laya.extract.assert_awaited_once();assert result['llm_requested_fields']==['entities']
        else:a._extract.assert_not_called();a.laya.extract.assert_not_awaited();assert set(result['llm_requested_fields'])=={'topics','intents','complexity','dialogue_act','action','entities'}
        context={'turn_analysis':result,'current_user_message':database.one('SELECT * FROM messages WHERE id=?',(mid,)),
            'active_context':{'context_id':'C1','source_message_ids':[mid]},'execution_architecture':'deepagent_system1_v2'}
        params,_,unknown,_=parameters_for(database,user,sid,context,'hotels')
        assert not unknown
        assert {k:params[k] for k in ('destination','stars','limit','guests','rooms','check_in','check_out','amenities')}=={
            'destination':'New York','stars':5,'limit':3,'guests':2,'rooms':1,
            'check_in':'2099-12-21','check_out':'2099-12-30','amenities':['swimming_pool']}
    finally:await a.close()


async def test_missing_entities_are_not_filled_by_old_parser(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user',TEXT)
    p=prediction(mid,topics=['Travel'],action='travel_search_rooms',entities=[]).model_dump()
    context={'turn_analysis':{'prediction':p},'current_user_message':database.one('SELECT * FROM messages WHERE id=?',(mid,)),
        'active_context':{'context_id':'C1'},'execution_architecture':'deepagent_system1_v2'}
    params,_,_,_=parameters_for(database,user,sid,context,'hotels')
    assert not params


def test_registry_binding_does_not_reinterpret_model_request():
    p=prediction(1,action='travel_search_hotels',topics=['Travel']).model_dump()
    assert contract({'prediction':p,'backend':'gliner'},1)['action']=='travel_search_hotels'
    p.update(action='planning_or_reasoning',intents=['compare'],complexity='high')
    assert contract({'prediction':p,'backend':'llm'},1) is None
