"""Completed lookups skip redundant narration without erasing requested work."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from personal_agent.agent import ResearchDecision
from personal_agent.response_completion import complete_lookup
from personal_agent.response_parts import select_additions
from dining_test_helpers import agent_service,submit_agent


@pytest.mark.parametrize('groups,expected,ready',[
    ([{'results':[{'domain':'hotels','status':'completed'}]}],{'hotels'},True),
    ([{'results':[{'domain':'hotels','status':'completed'}]}],{'hotels','dining'},False),
    ([{'results':[{'domain':'hotels','status':'needs_input','missing_fields':['rooms']}]}],{'hotels'},False),
    ([{'results':[{'domain':'hotels','status':'error'}]}],{'hotels'},False),
    ([{'results':[{'domain':'hotels','status':'completed'}],'response_sections':[{'status':'error'}]}],{'hotels'},False),
    ([],{'hotels'},False),
])
def test_completion_requires_every_requested_domain_and_no_gaps(groups,expected,ready):
    assert complete_lookup(groups,expected)==ready


async def test_an_empty_narrative_never_runs_a_selection_model():
    model=SimpleNamespace(with_structured_output=AsyncMock(side_effect=AssertionError('Redundant selector')))
    body,meta=await select_additions(model,'  ','Show hotels',[])
    assert body=='' and meta['llm_used'] is False
    model.with_structured_output.assert_not_called()


@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_proven_lookup_saves_draft_without_another_main_model_call(database,users,user_index,monkeypatch):
    text='Show 5 star hotels in Dublin, check in 2099-12-21 and checkout 2099-12-30 for 2 people and 1 room.'
    query={'domain':'hotels','criteria':{'destination':'Dublin','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5}}
    service=agent_service(database,[AIMessage(content='',tool_calls=[{'name':'delegate_travel',
        'args':{'queries':[query]},'id':'travel','type':'tool_call'}]),AIMessage(content='REDUNDANT MODEL')])
    decision=ResearchDecision(requires_research=False,availability_domains=['hotels'],travel_availability=True,
        travel_intent='check_availability',structured_response_sufficient=True)
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    async def delegate(user,run,*args,**kwargs):
        from availability.task_brief import build,wire
        from availability.contracts import Query
        sid=database.one('SELECT session_id FROM runs WHERE id=?',(run,))['session_id']
        current=database.rows("SELECT * FROM messages WHERE session_id=? AND role='user' ORDER BY id DESC",(sid,))[0]
        brief=await build(database,user,sid,current,[query],'travel')
        database.event(run,'delegation_task_brief',{'role':'travel','brief':wire(brief,[Query(**query)]),'queries':[query],'failure':None})
        result={'results':[{**query,'status':'completed','available':True,'options':[{'name':'Harbor Hotel',
            'check_in':'2099-12-21','check_out':'2099-12-30','stars':5,'room_type':'Suite'}]}]}
        database.event(run,'availability_result',result);return result
    service.availability.delegate=delegate
    # Supply the accepted model task explicitly; production no longer infers
    # one with the removed parser after a tool has completed.
    from personal_agent import config
    from personal_agent.model_tasks import contract
    from test_turn_analysis import prediction
    monkeypatch.setattr(config,'SYSTEM1_ENABLED',False)
    async def analyze(user,session,mid):
        value={'accepted':True,'backend':'gliner','requested_mode':'auto',
            'prediction':prediction(mid,topics=['Travel'],action='travel_search_rooms').model_dump()}
        value['tool_task']=contract(value,mid)
        return value
    service.analyzer.analyze=AsyncMock(side_effect=analyze)
    try:
        uid=users[user_index]['id'];sid=database.new_session(uid)
        result=await submit_agent(service,uid,sid,text)
        assert 'Harbor Hotel' in result['reply'] and 'REDUNDANT' not in result['reply']
        assert len(service.engine.model.seen)==1
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='lookup_draft_reuse'",(result['run_id'],))
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_draft_error'",(result['run_id'],))
        from personal_agent.travel_planning import TravelPlans
        confirmed=TravelPlans(database).load(uid,sid)['confirmed']
        assert confirmed['start_date']['value']=='2099-12-21' and confirmed['rooms']['value']==1
    finally:await service.close();await service.engine.client.close()


@pytest.mark.parametrize('user_index',[0,5,-1])
@pytest.mark.parametrize('semantic_flag',[True,False])
async def test_complete_lookup_keeps_plan_validation_and_skips_both_final_models(database,users,user_index,semantic_flag,monkeypatch):
    text='Show five-star hotels in Dublin for 2 guests in one room December 21–30, 2099.'
    query={'domain':'hotels','criteria':{'destination':'Dublin','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5}}
    patch={'confirmed':[{'field':k,'value':v,'source_message_id':-1,'evidence':text} for k,v in
        [('destination','Dublin'),('start_date','2099-12-21'),('end_date','2099-12-30'),('travelers',2)]]}
    service=agent_service(database,[AIMessage(content='',tool_calls=[{'name':'delegate_travel','args':{'queries':[query]},'id':'travel','type':'tool_call'}]),
        AIMessage(content='',tool_calls=[{'name':'update_travel_plan','args':{'update':patch},'id':'plan','type':'tool_call'}]),
        AIMessage(content='UNNECESSARY FINAL MODEL')])
    selector=AsyncMock(side_effect=AssertionError('Redundant selection model'))
    service.engine.composition_model=SimpleNamespace(with_structured_output=selector)
    decision=ResearchDecision(requires_research=False,availability_domains=['hotels'],travel_availability=True,
        travel_intent='check_availability',structured_response_sufficient=semantic_flag)
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    async def delegate(user,run,*args,**kwargs):
        result={'results':[{**query,'status':'completed','available':True,'options':[{'name':'Harbor Hotel','check_in':'2099-12-21','check_out':'2099-12-30','stars':5,'room_type':'Suite'}]}]}
        database.event(run,'availability_result',result);return result
    service.availability.delegate=delegate
    # Supply the accepted model task explicitly; production no longer infers
    # one with the removed parser after a tool has completed.
    from personal_agent import config
    from personal_agent.model_tasks import contract
    from test_turn_analysis import prediction
    monkeypatch.setattr(config,'SYSTEM1_ENABLED',False)
    async def analyze(user,session,mid):
        value={'accepted':True,'backend':'gliner','requested_mode':'auto',
            'prediction':prediction(mid,topics=['Travel'],action='travel_search_rooms').model_dump()}
        value['tool_task']=contract(value,mid)
        return value
    service.analyzer.analyze=AsyncMock(side_effect=analyze)
    try:
        uid=users[user_index]['id'];sid=database.new_session(uid)
        result=await submit_agent(service,uid,sid,text)
        assert 'Harbor Hotel' in result['reply'] and 'UNNECESSARY' not in result['reply']
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_draft_updated'",(result['run_id'],))
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='travel_draft_error'",(result['run_id'],))
        assert database.one("SELECT id FROM events WHERE run_id=? AND kind='canonical_response_ready'",(result['run_id'],))
        assert len(service.engine.model.seen)==2
        selector.assert_not_called()
        meta=json.loads(database.one("SELECT payload FROM events WHERE run_id=? AND kind='response_composition'",(result['run_id'],))['payload'])
        assert meta['method'] in {'canonical_only','source_validated_narrative'} and not meta['llm_used']
    finally:await service.close();await service.engine.client.close()


def test_completion_proof_cannot_cross_a_prompt_or_response_reset(database,users):
    from personal_agent.response_completion import completion_event
    from test_session_memory_inspection import seed
    user=users[0]['id'];sid,mid,run=seed(database,user)
    database.event(run,'canonical_response_ready',{'source_message_id':mid})
    assert completion_event(database,run,mid)
    assert not completion_event(database,run,mid+1)
    database.event(run,'response_reset',{})
    assert not completion_event(database,run,mid)


async def test_requested_explanation_keeps_the_full_response_path(database,users,monkeypatch):
    text='Compare Dublin hotels for 2 guests in one room December 21–30, 2099, and explain which is quieter.'
    narrative='The quieter hotel is Harbor Hotel because its cited courtyard setting avoids street noise.'
    query={'domain':'hotels','criteria':{'destination':'Dublin','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1}}
    service=agent_service(database,[AIMessage(content='',tool_calls=[{'name':'delegate_travel','args':{'queries':[query]},'id':'travel','type':'tool_call'}]),AIMessage(content=narrative)])
    selector=AsyncMock(return_value={'parts':[{'block':0,'quote':narrative}]})
    service.engine.composition_model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=selector))
    decision=ResearchDecision(requires_research=False,availability_domains=['hotels'],travel_availability=True,structured_response_sufficient=False)
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    async def delegate(user,run,*args,**kwargs):
        result={'results':[{**query,'status':'completed','available':True,'options':[{'name':'Harbor Hotel','check_in':'2099-12-21','check_out':'2099-12-30','stars':5,'room_type':'Suite'}]}]}
        database.event(run,'availability_result',result);return result
    service.availability.delegate=delegate
    # Supply the accepted model task explicitly; production no longer infers
    # one with the removed parser after a tool has completed.
    from personal_agent import config
    from personal_agent.model_tasks import contract
    from test_turn_analysis import prediction
    monkeypatch.setattr(config,'SYSTEM1_ENABLED',False)
    async def analyze(user,session,mid):
        value={'accepted':True,'backend':'gliner','requested_mode':'auto',
            'prediction':prediction(mid,topics=['Travel'],action='travel_search_rooms').model_dump()}
        value['tool_task']=contract(value,mid)
        return value
    service.analyzer.analyze=AsyncMock(side_effect=analyze)
    try:
        from test_agent import wait_service
        uid=users[0]['id'];sid=database.new_session(uid);result=await service.submit(uid,sid,text)
        await wait_service(service,result['run_id'])
        assert database.one('SELECT status FROM runs WHERE id=?',(result['run_id'],))['status']=='completed',database.rows("SELECT kind,payload FROM events WHERE run_id=? AND kind IN ('error','limit','tool_routing_gap')",(result['run_id'],))
        result['reply']=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id",(sid,))[-1]['content']
        assert narrative in result['reply']
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='canonical_response_ready'",(result['run_id'],))
        selector.assert_not_called()
    finally:await service.close();await service.engine.client.close()
