"""A proven task executes research and inventory without planning-model hops."""
import copy
import json
from unittest.mock import AsyncMock

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from availability.contracts import Task
from availability.subagent import Agent
from personal_agent.recommendations import research_payload
from test_agent import ScriptedModel


CRITERIA={
    'dining':{'location':'Phoenix','date':'2099-12-21','party_size':2},
    'hotels':{'destination':'New York','check_in':'2099-12-21','check_out':'2099-12-30','guests':2,'rooms':1,'stars':5},
    'flights':{'origin':'Phoenix','destination':'New York','departure_date':'2099-12-21','passengers':2,'cabin':'business'},
}


def task_for(domain,mode='auto'):
    fields=CRITERIA[domain]
    return Task(request_id='prescribed-'+domain,user_id='any-user',session_id='any-session',source_message_id=1,
        analysis_mode=mode,prompt='Find options using the supplied current requirements.',
        queries=[{'domain':domain,'criteria':fields}],task_brief={'method':'conversation_model',
            'field_evidence':[{'query_index':0,'field':k,'source_message_ids':[1]} for k in fields],
            'unknown_fields':[],'validation_errors':[]},
        memory={'status':'hit','payload':{'profile':'Past travel profile.','notes':[
            {'id':'n1','kind':'preference','text':'Quiet settings preferred.',
                'memory_key':'preference.'+('dining' if domain=='dining' else 'travel')+'.setting'}],
            'graph':[{'subject':'user','predicate':'likes','object':'quiet','note_ids':['n1']}]},
            'contexts':[{'context_id':'C1','version':3}],
            'uncovered_events':[{'conversation_id':'other-chat','turn':4,'text':'Recent preference evidence.'}]})


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('domain',['dining','hotels','flights'])
async def test_specialist_uses_native_model_tool_loop_with_memory_intact(tmp_path,monkeypatch,mode,domain):
    seen=[];order=[];url='https://example.com/option';name='Supported Option'
    async def search(client,kind,criteria,*args,**kwargs):
        order.append('research');seen.append(research_payload(kwargs['preference_context']))
        return {'status':'completed','sources':[{'url':url}],
            'candidates':[{'name':name,'stars':5 if kind=='hotels' else None,'connections':[],
                'route_verified':kind=='flights','evidence_quote':name+' is a supported option.',
                'description':name+' is a supported option.','source_urls':[url]}]}
    async def company(security,kind,tool,args):
        order.append('inventory')
        assert kind==domain and all(args['criteria'][k]==v for k,v in CRITERIA[domain].items())
        return {'query_id':args['query_id'],'domain':kind,'criteria':args['criteria'],'status':'completed',
            'available':True,'options':[{'name':name}],'provenance':'Company '+kind}
    monkeypatch.setattr('availability.research.search',search)
    monkeypatch.setattr('availability.subagent.call_company',company)
    from langchain_core.messages import AIMessage
    responses=[AIMessage(content='',tool_calls=[{'name':'web_search','args':{'query_index':0},'id':'research','type':'tool_call'}]),AIMessage(content='',tool_calls=[{'name':'search_'+domain,'args':{'query_index':0},'id':'inventory','type':'tool_call'}])]
    model=ScriptedModel(responses=responses)
    task=task_for(domain,mode);before=copy.deepcopy(task.model_dump())
    import availability.subagent as module
    factory=module.create_deep_agent;graphs=[]
    def capture(**kwargs):
        graph=factory(**kwargs);graphs.append(graph);return graph
    monkeypatch.setattr(module,'create_deep_agent',capture)
    agent=Agent('dining' if domain=='dining' else 'travel',tmp_path,model,InMemorySaver(),research_client=object())
    response=await agent.query(task)
    assert len(model.seen)==2
    assert response['memory_trace']['model_calls_attempted']==2
    assert 'orchestration' not in response['memory_trace']
    state=await graphs[0].aget_state({'configurable':{'thread_id':response['memory_trace']['checkpoint_thread_id']}})
    assert state and any(m.type=='tool' for m in state.values['messages'])
    assert order==['research','inventory'] and response['results'][0]['status']=='completed'
    assert response['results'][0]['candidate_results'][0]['sources']==[{'url':url}]
    assert seen[0]['saved_preferences']==['Quiet settings preferred.']
    supplied=json.loads(next(m.content for m in model.seen[0] if m.type=='human'))
    assert supplied['memory']['contexts']==task.memory['contexts']
    assert supplied['memory']['uncovered_events']==task.memory['uncovered_events']
    assert supplied['memory']['payload']['profile']=='Past travel profile.'
    assert 'Past travel profile.' not in json.dumps(seen[0])
    assert task.model_dump()==before


async def test_missing_memory_keeps_planning_fallback(tmp_path,monkeypatch):
    task=task_for('hotels');task.memory['status']='refresh_required'
    from langchain_core.messages import AIMessage
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'search_hotels',
        'args':{'query_index':0},'id':'inventory','type':'tool_call'}])])
    monkeypatch.setattr('availability.research.search',AsyncMock(return_value={'status':'error','sources':[],'candidates':[]}))
    response=await Agent('travel',tmp_path,model,InMemorySaver(),research_client=object()).query(task)
    assert model.seen and 'orchestration' not in response['memory_trace']


async def test_production_specialist_uses_local_mcp_and_never_web_research(tmp_path,monkeypatch):
    from availability.discovery import MCPDiscovery
    from availability.local_catalog import LocalCatalog
    from availability.catalog_cities import cities
    from availability.local_tools import LocalTools
    catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[c for c in cities() if c['name']=='New York'])
    broker=LocalTools(tmp_path,catalog=catalog)
    calls=[]
    async def call(runtime,user,name,args):
        calls.append(name);return await broker.call(name,args,user)
    monkeypatch.setattr('availability.discovery.call_unified',call)
    from langchain_core.messages import AIMessage
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'discover_options','args':{'query_index':0},'id':'discovery'}]),AIMessage(content='',tool_calls=[{'name':'search_hotels','args':{'query_index':0},'id':'inventory'}])])
    agent=Agent('travel',tmp_path,model,InMemorySaver(),research_client=MCPDiscovery(tmp_path))
    result=await agent.query(task_for('hotels'))
    assert model.seen and result['memory_trace']['model_calls_attempted']==2
    assert calls[0]=='travel_search_hotels' and set(calls)<= {'travel_search_hotels','travel_search_rooms'}
    assert result['data_mode']=='local_demo' and result['web_search'] is False
    assert result['results'][0]['options']


@pytest.mark.parametrize('fresh,other_owner',[(False,False),(True,False),(False,True)])
async def test_specialist_reuses_only_scoped_discovery_evidence(tmp_path,monkeypatch,fresh,other_owner):
    from availability.discovery import MCPDiscovery
    from availability.local_catalog import LocalCatalog
    from availability.local_tools import LocalTools
    from availability.catalog_cities import cities
    catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=[c for c in cities() if c['name']=='New York'])
    broker=LocalTools(tmp_path,catalog=catalog);calls=[]
    async def call(runtime,user,name,args,*extra):
        calls.append(name);return await broker.call(name,args,user)
    monkeypatch.setattr('availability.discovery.call_unified',call)
    task=task_for('hotels').model_copy(update={'source_message_id':2})
    saved=await broker.call('travel_search_rooms',CRITERIA['hotels'],task.user_id)
    q=task.queries[0].model_copy(update={'research_only':not fresh})
    task=task.model_copy(update={'queries':[q],'completed_work':[{'query_index':0,
        'user_id':'another-user' if other_owner else task.user_id,'session_id':task.session_id,'source_message_id':1,
        'call_id':'original-call','tool':'travel_search_rooms','parameters':CRITERIA['hotels'],
        'result':saved,'executed_at':1.0}]})
    from langchain_core.messages import AIMessage
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{'name':'discover_options','args':{'query_index':0},'id':'discovery'}]),AIMessage(content='',tool_calls=[{'name':'search_hotels','args':{'query_index':0},'id':'inventory'}])])
    result=await Agent('travel',tmp_path,model,InMemorySaver(),research_client=MCPDiscovery(tmp_path)).query(task)
    if fresh or other_owner:
        assert calls and not result['memory_trace'].get('reused_results')
        if fresh:assert 'travel_search_rooms' in calls
    else:
        assert not calls and result['memory_trace']['reused_results'][0]['call_id']=='original-call'
        assert result['response_sections'][0]['items'][0]['id']==saved['records'][0]['id']
        assert result['response_sections'][0]['items'][0]['source_urls']
