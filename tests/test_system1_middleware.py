"""Real DeepAgent graph, direct checkpoints and source-backed continuation."""
import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from dining_test_helpers import agent_service,submit_agent
from personal_agent.system1_inspection import inspect_turn
from personal_agent.thread_ids import main_thread_id,checkpoint_thread_id,legacy_main_thread_id
from test_turn_analysis import prediction
from test_system1_gatekeeper import new_run


HOTEL='Show 5 star hotels in New York for 2 people and 1 room, check in 2099-12-21 and checkout 2099-12-30'
FOLLOWUP='Compare the first three hotels already listed. Rank them and recommend one using the existing records. Do not search again or recheck availability.'


def analyzer(db,mode):
    async def analyze(user,session,mid):
        text=db.one('SELECT content FROM messages WHERE id=?',(mid,))['content'];entities=[]
        for kind,value in [('city','New York'),('check_in','2099-12-21'),('check_out','2099-12-30')]:
            if value in text:
                at=text.index(value);entities.append({'type':kind,'text':value,'source_message':mid,
                    'start':at,'end':at+len(value),'confidence':.99})
        p=prediction(mid,entities=entities).model_copy(update={'topics':['Travel'],
            'intents':['compare'] if 'Compare' in text else ['research'],
            'complexity':'high' if 'Compare' in text else 'low','subagents':['travel']})
        return {'accepted':True,'backend':{'auto':'gliner','laya':'laya','llm':'llm'}[mode],
            'requested_mode':mode,'prediction':p.model_dump()}
    return analyze


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5])
async def test_direct_and_reasoning_share_real_graph_thread_and_do_not_replay(database,users,monkeypatch,mode,user_index):
    user=users[user_index]['id'];sid=database.new_session(user)
    service=agent_service(database,[AIMessage(content='1. Hotel Alpha — best fit, total $2,835. 2. Hotel Beta — $3,033. 3. Hotel Gamma — $3,231. I recommend Hotel Alpha. Dining access is not established by the saved records.')])
    service.memory.save_declared_name=service.memory_gateway.legacy.save_declared_name
    service.analyzer.analyze=AsyncMock(side_effect=analyzer(database,mode))
    records=[{'id':str(i),'name':'Hotel '+name,'total_price':2835+198*i,
        'source_urls':['https://example.com/hotel-'+str(i)]} for i,name in enumerate(['Alpha','Beta','Gamma'])]
    caller=AsyncMock(return_value={'status':'completed','records':records,'sources':[
        {'url':r['source_urls'][0],'title':r['name']} for r in records]})
    monkeypatch.setattr('availability.discovery.call_unified',caller)
    service.availability.delegate=AsyncMock(side_effect=AssertionError('Existing-record comparison must not rediscover'))
    cfg={'configurable':{'thread_id':main_thread_id(user,sid)}}
    try:
        first=await submit_agent(service,user,sid,HOTEL)
        assert not service.engine.model.seen
        assert not database.one("SELECT name FROM sqlite_master WHERE type='table' AND name='system1_turns'")
        firstmid=json.loads(database.one("SELECT payload FROM events WHERE run_id=? AND kind='harness_turn_audit'",(first['run_id'],))['payload'])['source_message_id']
        assert inspect_turn(database,user,sid,firstmid)['main_status']=='middleware_completed_without_model'
        state=await service.graphs[first['run_id']].aget_state(cfg) if first['run_id'] in service.graphs else await service.engine.graph(user,first['run_id'],{'session_id':sid}).aget_state(cfg)
        assert state.values['aster_turn']['status']=='handled_by_system1'
        assert any(m.type=='tool' and 'Hotel Alpha' in m.content for m in state.values['messages'])
        second=await submit_agent(service,user,sid,FOLLOWUP)
        assert 'I recommend Hotel Alpha' in second['reply']
        assert len(service.engine.model.seen)==1
        caller.assert_awaited_once();service.availability.delegate.assert_not_awaited()
        threads=[json.loads(r['payload'])['thread_id'] for r in database.rows("SELECT payload FROM events WHERE kind='main_checkpoint_thread'")]
        assert threads==[main_thread_id(user,sid)]*2
        current=json.loads(database.one("SELECT payload FROM events WHERE run_id=? AND kind='harness_turn_audit'",(second['run_id'],))['payload'])['source_message_id']
        audit=inspect_turn(database,user,sid,current)
        assert audit['main_status']=='submitted_to_model'
        assert audit['reuse']['used_by_this_prompt'][0]['reuse_kind']=='existing_record_synthesis'
        assert audit['reuse']['used_by_this_prompt'][0]['referenced_record_ids']==['0','1','2']
        raw=database.rows("SELECT source_id,COUNT(*) n FROM memory_l0 WHERE user_id=? AND session_id=? AND kind='message' GROUP BY source_id",(user,sid))
        assert len(raw)==4 and all(r['n']==1 for r in raw)
    finally:await service.close();await service.engine.client.close()


def test_thread_ids_isolate_owners_conversations_and_keep_legacy_resume(database,users):
    user,other=(u['id'] for u in users[:2]);sid=database.new_session(user)
    old=new_run(database,user,sid)
    assert checkpoint_thread_id(database,user,sid,old,resume=True)==legacy_main_thread_id(user,sid,old)
    assert checkpoint_thread_id(database,user,sid,old)==legacy_main_thread_id(user,sid,old)
    new=new_run(database,user,sid)
    assert checkpoint_thread_id(database,user,sid,new)==main_thread_id(user,sid)
    assert checkpoint_thread_id(database,user,sid,new,resume=True)==main_thread_id(user,sid)
    assert main_thread_id(user,sid)!=main_thread_id(other,sid)
    assert main_thread_id(user,sid)!=main_thread_id(user,database.new_session(user))
    with pytest.raises(LookupError):checkpoint_thread_id(database,other,sid,new)


async def test_native_transport_error_retains_result_and_escalates_without_replay(database,users,monkeypatch):
    user=users[0]['id'];sid=database.new_session(user)
    service=agent_service(database,[AIMessage(content='The lookup could not be completed; no availability is confirmed.')])
    service.analyzer.analyze=AsyncMock(side_effect=analyzer(database,'auto'))
    caller=AsyncMock(side_effect=ConnectionError('private transport details'))
    monkeypatch.setattr('availability.discovery.call_unified',caller)
    try:
        result=await submit_agent(service,user,sid,HOTEL)
        assert 'not be completed' in result['reply']
        assert len(service.engine.model.seen)==1;caller.assert_awaited_once()
        graph=service.engine.graph(user,result['run_id'],{'session_id':sid})
        state=await graph.aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
        assert state.values['aster_turn']['status']=='requires_model'
        record=list(state.values['aster_records'].values())[-1]
        assert record['decision']['route']=='system2' and record['tool_calls'][0]['status']=='uncertain'
        assert 'private transport details' not in json.dumps(state.values['aster_context'])
    finally:await service.close();await service.engine.client.close()
