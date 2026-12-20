"""Preference delivery must affect research, not merely exist in the model context."""
import json,time
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from personal_agent.agent import Engine,ResearchDecision
from personal_agent.service import Service
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.interaction_history import InteractionHistory
from personal_agent.knowledge.selection import EvidenceSelection,EvidenceSelector
from personal_agent.recommendations import preference_brief,research_payload,normalize_route
from conftest import StubBrowsers
from test_agent import ScriptedModel,wait_service


def memory_context():
    def n(id,text,key,**extra):return dict(id=id,text=text,memory_key=key,kind='preference',session_id=None,scope='durable',**extra)
    return {'current_user_message':{'content':'Show me restaurants in New York'},'active_context':{'topic':'Dining'},'shared_memory':{
      'notes':[n('food','Indian and Thai cuisines; vegetarian-friendly menus','preference.dining.cuisine'),
               n('hotel','I prefer beachfront hotels','preference.travel.hotels'),
               n('old','I once booked a French restaurant','history.dining.feedback')|{'session_id':'old','scope':'historical_conversation'}],
      'graph':[{'id':'g','subject':'User','relationship':'prefers','object':'Indian','note_ids':['food']}],
      'profile':'Private identity. Dining preferences favor Indian cuisine.'}}


def test_brief_uses_relevant_durable_evidence_and_minimizes_external_payload():
    context=memory_context();context['current_user_message']['content']='French restaurants tonight, please.'
    brief=preference_brief(context,'dining');assert [n['id'] for n in brief['preferences']]==['food']
    assert brief['relationships'][0]['object']=='Indian'
    payload=research_payload(brief)
    assert payload['current_request']=='French restaurants tonight, please.'
    assert 'override' in payload['precedence']
    assert 'Private identity' not in json.dumps(payload) and 'food' not in json.dumps(payload)
    assert 'beachfront' not in json.dumps(payload) and 'once booked' not in json.dumps(payload)


def test_semantic_dining_route_cannot_become_travel_or_browser_inspection():
    bad=ResearchDecision(requires_research=True,recommendation_domain='dining',research_surface='web',
        travel_intent='explore',browser_navigation=True,browser_research=True)
    fixed=normalize_route(bad,memory_context())
    assert fixed.travel_intent=='none' and not fixed.browser_navigation and not fixed.browser_research
    website=normalize_route(bad.model_copy(update={'research_surface':'website'}),memory_context())
    assert website.browser_navigation and website.browser_research
    trip=normalize_route(bad.model_copy(update={'travel_availability':True,'trip_itinerary':True}),memory_context())
    assert trip.travel_intent=='explore'


def test_cuisine_override_preserves_independent_dietary_facets_and_rejects_unquoted_claims():
    context=memory_context();context['current_user_message']['content']='French restaurants instead'
    plan=[{'note_id':'food','quote':'Indian and Thai cuisines','disposition':'overridden','current_request_quote':'French','reason':'Current cuisine choice'},
          {'note_id':'food','quote':'vegetarian-friendly menus','disposition':'apply','reason':'Independent dietary preference'},
          {'note_id':'foreign','quote':'Unknown preference','disposition':'apply','reason':'Invalid citation'},
          {'note_id':'food','quote':'vegetarian-friendly menus','disposition':'overridden','current_request_quote':'I eat meat','reason':'Invented override'}]
    brief=preference_brief(context,'dining',plan)
    assert [(c['quote'],c['disposition']) for c in brief['criterion_plan']]==[('Indian and Thai cuisines','overridden'),('vegetarian-friendly menus','apply')]
    assert len(brief['rejected_plan_references'])==2


async def test_harness_routes_preferences_to_dining_research_without_main_search(database,users,tmp_path,monkeypatch):
    uid=users[0]['id'];sid=database.new_session(uid)
    mid=database.message(uid,sid,'user','I prefer Indian and Thai cuisine and quiet restaurants')
    database.put_fact(uid,'I prefer Indian and Thai cuisine and quiet restaurants',mid,'preference.dining.cuisine',evidence='I prefer Indian and Thai cuisine and quiet restaurants')
    url='https://restaurant.example/semma'
    response=SimpleNamespace(output_text='Semma offers Indian cuisine in New York.',output=[SimpleNamespace(type='message',content=[SimpleNamespace(annotations=[SimpleNamespace(type='url_citation',url=url,title='Semma')])])])
    create=AsyncMock(return_value=response)
    router=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=ResearchDecision(
        requires_research=True,recommendation_domain='dining',research_surface='web',travel_intent='explore',browser_navigation=True,browser_research=True))))
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'delegate_dining','args':{'queries':[
        {'domain':'dining','criteria':{'location':'New York','meal':'dinner'}}]},'id':'dining','type':'tool_call'}]),
        AIMessage(content='[Semma](https://restaurant.example/semma) — Indian food matching your cuisine preference.')])
    from model_analysis_helpers import model_prediction
    model.analysis_factory=lambda current:model_prediction(current['id'],current['content'],
        action='planning_or_reasoning',topics=['Dining'],intents=['recommend'],complexity='high')
    engine=Engine(database,StubBrowsers(),InMemorySaver(),'sk-test',model=model,research_model=router,client=SimpleNamespace(responses=SimpleNamespace(create=create)))
    service=Service(database,engine)
    # This story tests preference delivery after successful broad routing.
    # Unresolved routing now intentionally abstains from long-term retrieval.
    from test_active_context import Router,topic_decision
    service.memory_gateway.kernel.active_context.model=Router(topic_decision)
    research=AsyncMock(return_value={'status':'completed','answer':'[Semma]('+url+') offers Indian cuisine in New York.',
        'sources':[{'url':url,'title':'Semma'}],'candidates':[{'name':'Semma'}]})
    monkeypatch.setattr('availability.research.search',research)
    from availability.subagent import Agent
    from availability.contracts import Task
    async def api(role,path,user,body):
        assert role=='dining'
        specialist=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'web_search',
            'args':{'query_index':0},'id':'research','type':'tool_call'}]),AIMessage(content='Done')])
        return await Agent(role,tmp_path,specialist,InMemorySaver(),research_client=object()).query(Task.model_validate(body))
    service.availability.api=api
    try:
        run=(await service.submit(uid,sid,'Show me great restaurants in New York for dinner'))['run_id'];await wait_service(service,run)
        assert database.one('SELECT status FROM runs WHERE id=?',(run,))['status']=='completed'
        create.assert_not_called();research.assert_awaited_once()
        brief=research.call_args.kwargs['preference_context']
        assert 'Indian and Thai cuisine' in json.dumps(research_payload(brief))
        audit=json.loads(service.availability.store.one('SELECT execution FROM subagent_calls')['execution'])
        assert audit['memory_trace']['research_uses'][0]['note_ids']
        assert not database.rows('SELECT * FROM travel_plans')
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='browser_research_skill'",(run,))
        assert 'web_search' not in model.offered
        assert 'Semma' in database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id",(sid,))[-1]['content']
    finally:await service.close()


async def test_selected_cuisine_retains_supported_graph_after_large_history_selection(database,users):
    uid=users[0]['id'];kernel=KnowledgeService(database);history=InteractionHistory(kernel)
    history.seed(uid,'2026-12-12');history.project(uid)
    def select(messages,**kwargs):
        payload=json.loads(messages[-1].content)
        n=next(n for n in payload['notes'] if 'Indian and Thai cuisines' in n['text'])
        # Edge omission during the bounded note selection is allowed. The final
        # composer still retrieves the selected note's own validated links.
        return EvidenceSelection(note_refs=[n['ref']],edge_refs=[],include_profile=False)
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(side_effect=select)))
    kernel.selector=EvidenceSelector(model,kernel.context);kernel.retrieval.selector=kernel.selector
    result=await kernel.acall('retrieve',uid,('Dining breakfast cuisine dietary dining dinner food lunch restaurant restaurants takeout',database.new_session(uid)),{'current_request':'Show me great restaurants in New York for dinner'})
    assert result['selection']['mode']=='llm' and len(result['notes'])==1
    assert {'Indian','Thai'}<=set(e['object'] for e in result['graph'])
    assert all(set(e['note_ids']).issubset(result['dependency_note_ids']) for e in result['graph'])
    assert result['notes'][0]['memory_key']=='preference.dining.cuisine'
    assert kernel.context.tokens(result)<=4000


async def test_specialist_research_receives_preferences_without_changing_provider_criteria(monkeypatch):
    from availability.research import search
    url='https://restaurant.example/indian';requests=[]
    async def create(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(output_text=json.dumps({'candidates':[{'name':'Semma','description':'Semma serves Indian cuisine. [Source]('+url+')','source_urls':[url]}]}),output=[SimpleNamespace(type='message',content=[SimpleNamespace(annotations=[SimpleNamespace(type='url_citation',url=url,title='Semma')])])])
    async def extract(*args,**kwargs):return [{'name':'Semma','source_urls':[url],'evidence_quote':'Semma serves Indian cuisine.','stars':None,'connections':[],'route_verified':False}]
    monkeypatch.setattr('availability.research.extract',extract)
    c={'location':'New York','date':'2027-01-01','party_size':2}
    result=await search(SimpleNamespace(responses=SimpleNamespace(create=create)),'dining',c,preference_context=preference_brief(memory_context(),'dining'))
    assert result['candidates'][0]['name']=='Semma'
    assert 'Indian and Thai' in requests[0]['input']
    assert c=={'location':'New York','date':'2027-01-01','party_size':2}
