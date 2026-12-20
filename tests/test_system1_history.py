"""Conversation evidence now lives in native DeepAgent checkpoints."""
import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage,HumanMessage,ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from dining_test_helpers import agent_service,submit_agent
from personal_agent.harness_turns import valid_records,reusable_result,commit_response,materialize
from personal_agent.thread_ids import main_thread_id
from test_system1_gatekeeper import context_for,new_run
from test_system1_middleware import analyzer
from model_analysis_helpers import model_prediction
from personal_agent.model_tasks import contract


def tool_result():
    return {'status':'completed','records':[{'id':'venue-1','name':'An Indian restaurant',
        'description':'x'*45001,'source_urls':['https://example.com/venue-1']}],
        'sources':[{'url':'https://example.com/venue-1','title':'Catalog venue'}]}


async def completed_turn(db,user,sid,monkeypatch,mode='auto'):
    service=agent_service(db,[AIMessage(content='Not used')])
    async def analyze(user,session,mid):
        text=db.one('SELECT content FROM messages WHERE id=?',(mid,))['content'];at=text.index('Phoenix')
        p=model_prediction(mid,text,action='dining_search_venues',topics=['Dining'],entities=[('city','Phoenix')])
        analysis={'accepted':True,'backend':'gliner','requested_mode':mode,'prediction':p.model_dump()}
        analysis['tool_task']=contract(analysis,mid)
        return analysis
    service.analyzer.analyze=AsyncMock(side_effect=analyze)
    caller=AsyncMock(return_value=tool_result());monkeypatch.setattr('availability.discovery.call_unified',caller)
    try:
        result=await submit_agent(service,user,sid,'Show dining venues in Phoenix')
        state=await service.engine.graph(user,result['run_id'],{'session_id':sid}).aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
        response=db.one("SELECT id FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(sid,))['id']
        from personal_agent.system1_middleware import checkpoint_records
        rows=checkpoint_records(state.values)
        context={**state.values['aster_context'],'harness_turns':rows,
            'current_user_message':db.one('SELECT * FROM messages WHERE id=?',(rows[-1]['source_message_id'],))}
        return context,result['run_id'],caller,response
    finally:await service.close();await service.engine.client.close()


@pytest.mark.parametrize('mode',['auto','laya','llm'])
async def test_checkpoint_survives_service_rebuild_without_journal(database,users,tmp_path,monkeypatch,mode):
    user=users[0]['id'];sid=database.new_session(user);path=str(tmp_path/'checkpoint.sqlite')
    caller=AsyncMock(return_value={'status':'completed','records':[{'id':'h1','name':'Hotel Alpha','stars':5,
        'room_type':'Suite','check_in':'2099-12-21','check_out':'2099-12-30','total_price':2835,'currency':'USD'}]})
    monkeypatch.setattr('availability.discovery.call_unified',caller)
    from test_system1_middleware import HOTEL,FOLLOWUP
    for index,text in enumerate([HOTEL,FOLLOWUP]):
        async with AsyncSqliteSaver.from_conn_string(path) as saver:
            service=agent_service(database,[AIMessage(content='Hotel Alpha is the recommended option from the saved records.')])
            if not index and mode=='llm':
                service.engine.model.responses=[AIMessage(content='',tool_calls=[{'name':'travel_search_rooms','args':{
                    'destination':'New York','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5},
                    'id':'native-hotels','type':'tool_call'}]),AIMessage(content='Lookup complete.')]
            service.engine.saver=saver;service.analyzer.analyze=AsyncMock(side_effect=analyzer(database,mode))
            try:
                await submit_agent(service,user,sid,text)
                if index:assert len(service.engine.model.seen)==1 and 'Hotel Alpha' in str(service.engine.model.seen)
                else:assert len(service.engine.model.seen)==(2 if mode=='llm' else 0)
            finally:await service.close();await service.engine.client.close()
    caller.assert_awaited_once()
    assert not database.one("SELECT name FROM sqlite_master WHERE name='system1_turns'")


async def test_reuse_is_owner_scoped_visible_exact_and_never_fresh_inventory(database,users,monkeypatch):
    user=users[0]['id'];sid=database.new_session(user)
    first,run,caller,response=await completed_turn(database,user,sid,monkeypatch)
    context=context_for(database,user,sid,'Compare those options',topic='Dining',intent='compare')
    context['harness_turns']=first['harness_turns']
    call=first['harness_turns'][0]['tool_calls'][0];args=call['parameters']
    assert reusable_result(database,user,sid,context,call['tool'],args)['records']==tool_result()['records']
    assert reusable_result(database,user,sid,context,call['tool'],{**args,'location':'Boston'}) is None
    assert reusable_result(database,user,sid,context,'dining_create_reservation',args) is None
    with pytest.raises(LookupError):valid_records(database,users[1]['id'],sid,context['harness_turns'],999999)
    assert valid_records(database,user,database.new_session(user),context['harness_turns'],999999)==[]
    context['current_user_message']['content']='Recheck the latest availability'
    assert reusable_result(database,user,sid,context,call['tool'],args) is None
    database.execute('UPDATE messages SET content=? WHERE id=?',('Changed source',first['current_user_message']['id']))
    assert valid_records(database,user,sid,context['harness_turns'],999999)==[]


async def test_unconfirmed_native_call_and_response_idempotency(database,users,monkeypatch):
    user=users[0]['id'];sid=database.new_session(user)
    first,run,caller,response=await completed_turn(database,user,sid,monkeypatch)
    row=first['harness_turns'][0];mid=row['source_message_id'];call=row['tool_calls'][0]
    native=AIMessage(content='',tool_calls=[{'name':'dining_search_venues','args':call['parameters'],'id':'aster-system1-'+str(mid),'type':'tool_call'}])
    records=materialize([row],[native])
    assert records[0]['tool_calls'][0]['status']=='started'
    context={**first,'harness_turns':records}
    assert reusable_result(database,user,sid,context,call['tool'],call['parameters'])['status']=='unconfirmed_prior_attempt'
    assert commit_response(database,user,sid,mid,run,'different answer')==(response,False)
    assert database.one("SELECT COUNT(*) n FROM messages WHERE session_id=? AND role='assistant'",(sid,))['n']==1


async def test_followup_during_direct_summary_is_not_lost(database,users,monkeypatch):
    from test_agent import wait_service
    from test_turn_analysis import prediction
    user=users[0]['id'];sid=database.new_session(user);service=agent_service(database,[AIMessage(content='Venue One is an existing result.')])
    async def analyze(user,session,mid):
        text=database.one('SELECT content FROM messages WHERE id=?',(mid,))['content'];entities=[]
        if 'Phoenix' in text:
            at=text.index('Phoenix');entities=[{'type':'city','text':'Phoenix','source_message':mid,'start':at,'end':at+7,'confidence':.99}]
        p=prediction(mid,action='dining_search_venues',entities=entities)
        if not entities:p=p.model_copy(update={'topics':['General'],'intents':['explain'],'complexity':'high'})
        analysis={'accepted':True,'backend':'gliner','requested_mode':'auto','prediction':p.model_dump()}
        analysis['tool_task']=contract(analysis,mid)
        return analysis
    service.analyzer.analyze=AsyncMock(side_effect=analyze)
    caller=AsyncMock(return_value={'status':'completed','records':[{'id':'v1','name':'Venue One'}]})
    monkeypatch.setattr('availability.discovery.call_unified',caller)
    digest=service.digest;injected=[]
    async def inject(user,session,run):
        if not injected:injected.append(await service.submit(user,session,'Explain the existing options'))
        await digest(user,session,run)
    service.digest=inject
    try:
        result=await service.submit(user,sid,'Show dining venues in Phoenix')
        while result['run_id'] in service.tasks:await wait_service(service,result['run_id'])
        assert database.one('SELECT status FROM runs WHERE id=?',(result['run_id'],))['status']=='completed'
        caller.assert_awaited_once()
        assert database.one("SELECT COUNT(*) n FROM messages WHERE session_id=? AND role='assistant'",(sid,))['n']==2
        assert injected[0]['merged']
    finally:await service.close();await service.engine.client.close()
