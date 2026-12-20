"""Optional model work cannot replace the requested inventory lookup."""
import json
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from availability.contracts import Task
from availability.subagent import Agent
from availability.presentation import incomplete_research
from test_agent import ScriptedModel


class CapturedModel(ScriptedModel):
    offerings:list=Field(default_factory=list)
    def bind_tools(self,tools,**kwargs):
        self.offerings.append([t.name for t in tools])
        return super().bind_tools(tools,**kwargs)


@pytest.mark.parametrize('attempt_memory_write',[False,True])
async def test_research_is_followed_by_required_inventory_even_if_model_stops_or_proposes_note(tmp_path,monkeypatch,attempt_memory_write):
    source='https://hotel.example/recommendation';calls=[]
    async def research(*args,**kwargs):
        return {'status':'completed','answer':'Harbor Hotel is a five-star option.',
            'sources':[{'url':source,'title':'Harbor Hotel'}],
            'candidates':[{'name':'Harbor Hotel','stars':5,'source_urls':[source],
                'evidence_quote':'Harbor Hotel is a five-star option.','connections':[],'route_verified':False}]}
    async def company(security,domain,tool,args):
        calls.append(args)
        return {'query_id':args['query_id'],'domain':domain,'criteria':args['criteria'],'status':'completed',
            'available':True,'options':[{'name':args['criteria']['hotel']}],'provenance':'Company hotels','revision':0}
    monkeypatch.setattr('availability.research.search',research)
    monkeypatch.setattr('availability.subagent.call_company',company)
    messages=[AIMessage(content='',tool_calls=[{'name':'web_search','args':{'query_index':0},'id':'web','type':'tool_call'}])]
    if attempt_memory_write:
        messages.append(AIMessage(content='',tool_calls=[{'name':'propose_memory_note',
            'args':{'note':{'kind':'preference','text':'A temporary hotel request','scope':'session'}},'id':'optional-note','type':'tool_call'}]))
    messages.append(AIMessage(content='',tool_calls=[{'name':'search_hotels','args':{'query_index':0},'id':'inventory','type':'tool_call'}]))
    messages.append(AIMessage(content='Research is complete.'))
    model=CapturedModel(responses=messages)
    agent=Agent('travel',tmp_path,model,InMemorySaver(),research_client=object())
    agent.shared_memory.call=AsyncMock(side_effect=AssertionError('No optional memory write is authorized in this path'))
    task=Task(request_id='required-inventory-check',user_id='fixture-user',session_id='fixture-session',source_message_id=1,
        prompt='Find five-star hotels.',queries=[{'domain':'hotels','research':True,'criteria':{
            'destination':'New York','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5}}])
    result=await agent.query(task)
    assert result['results'][0]['status']=='completed' and result['results'][0]['available']
    assert [c['criteria']['hotel'] for c in calls]==['Harbor Hotel']
    assert all('propose_memory_note' not in offered for offered in model.offerings)
    agent.shared_memory.call.assert_not_called()


def test_inventory_failure_does_not_discard_sourced_recommendations_and_dining():
    answer='Harbor Hotel is a sourced hotel candidate. Dining nearby includes Garden Table.'
    groups=[{'results':[{'status':'error'}],'research':[{'status':'completed','answer':answer,
        'sources':[{'url':'https://hotel.example'},{'url':'https://dining.example'}],
        'candidates':[{'name':'Harbor Hotel','source_urls':['https://hotel.example']},
            {'name':'Garden Table','source_urls':['https://dining.example']}]}]}]
    rendered=incomplete_research(groups,'Availability could not be checked.')
    assert 'Harbor Hotel' in rendered and 'Garden Table' in rendered
    assert incomplete_research(groups,'Harbor Hotel is worth considering.')==''
    groups[0]['results'][0]['status']='completed'
    assert incomplete_research(groups,'')==''


async def test_final_chat_preserves_hotel_and_dining_research_when_rooms_are_unknown(database,users):
    from types import SimpleNamespace
    from personal_agent.agent import ResearchDecision
    from dining_test_helpers import agent_service,submit_agent
    query={'domain':'hotels','criteria':{'destination':'New York','check_in':'2099-12-21',
        'check_out':'2099-12-30','guests':2,'stars':5}}
    service=agent_service(database,[AIMessage(content='',tool_calls=[{'name':'delegate_travel',
        'args':{'queries':[query]},'id':'hotels','type':'tool_call'}]),
        AIMessage(content='Availability could not be checked.')])
    decision=ResearchDecision(requires_research=False,travel_availability=True,
        travel_intent='check_availability',recommendation_domain='travel')
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:
        SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    async def delegate(user,run,*args,**kwargs):
        result={'results':[{**query,'status':'needs_input','missing_fields':['rooms']}],
            'research':[{'status':'completed','answer':
                'Harbor Hotel is a hotel candidate. Nearby dining includes Garden Table.',
                'sources':[{'url':'https://hotel.example','title':'Harbor Hotel'}],
                'candidates':[{'name':'Harbor Hotel','source_urls':['https://hotel.example']}]}],
            'response_sections':[{'kind':'hotel_dining','title':'Dining around Harbor Hotel',
                'anchor':{'name':'Harbor Hotel'},'sources':[{'url':'https://dining.example'}],
                'items':[{'name':'Garden Table','placement':'nearby','description':'Restaurant near Harbor Hotel.',
                    'source_urls':['https://dining.example']}]}]}
        database.event(run,'availability_result',result)
        return result
    service.availability.delegate=delegate
    try:
        uid=users[0]['id']
        result=await submit_agent(service,uid,database.new_session(uid),
            'Find five-star New York hotels for two guests December 21–30, 2099, and dining near the first hotel.')
        assert 'Harbor Hotel' in result['reply'] and 'Garden Table' in result['reply']
        assert 'availability not confirmed' in result['reply']
        assert 'rooms' in result['reply'].lower()
    finally:
        await service.close()
        await service.engine.client.close()
