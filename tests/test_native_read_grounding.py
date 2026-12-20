"""Native tool selection requires real data without replaying completed reads."""
import pytest
from langchain_core.messages import AIMessage,HumanMessage,ToolMessage

from availability.capabilities import CAPABILITIES
from personal_agent.native_harness import pending_read_tool


def context(action):
    return {'current_user_message':{'id':7},'turn_analysis':{'accepted':True,
        'tool_task':{'action':action,'bounded':True,'action_status':'resolved'}}}


@pytest.mark.parametrize('action',list(CAPABILITIES))
def test_read_requirement_uses_registry_for_every_capability(action):
    value=pending_read_tool(context(action),[HumanMessage(id='aster-user-7',content='Requested task')])
    assert bool(value)==(not CAPABILITIES[action].mutation)
    if value:assert value=={'native_tool':action,'action':action}


@pytest.mark.parametrize('status',['completed','needs_input','unavailable','error'])
def test_attempted_read_is_not_forced_again(status):
    import json
    messages=[HumanMessage(id='aster-user-7',content='Requested task'),
        AIMessage(content='',tool_calls=[{'name':'travel_search_rooms','args':{},'id':'actual'}]),
        ToolMessage(content=json.dumps({'status':status}),tool_call_id='actual')]
    assert pending_read_tool(context('travel_search_rooms'),messages) is None


def test_old_text_and_previous_tool_calls_cannot_satisfy_a_new_lookup():
    messages=[HumanMessage(id='aster-user-3',content='Previous lookup'),
        AIMessage(content='',tool_calls=[{'name':'travel_search_rooms','args':{},'id':'old'}]),
        ToolMessage(content='{"status":"completed"}',tool_call_id='old'),
        HumanMessage(id='aster-user-7',content='New lookup'),AIMessage(content='I remember three hotels.')]
    assert pending_read_tool(context('travel_search_rooms'),messages)
    ctx=context('travel_search_rooms');ctx['completed_evidence_plan']={'mode':'existing_records_only'}
    assert pending_read_tool(ctx,messages) is None


def test_live_spending_also_requires_its_registered_native_read():
    ctx={'current_user_message':{'id':7},'spending_task':{'required':True},
        'turn_analysis':{'accepted':True,'prediction':{'intents':['spending_aggregation']}}}
    message=HumanMessage(id='aster-user-7',content='Show my spending by category last month')
    assert pending_read_tool(ctx,[message])=={'native_tool':'aggregate_spending','action':'aggregate_spending'}
    calls=[AIMessage(content='',tool_calls=[{'name':'aggregate_spending','args':{'period':'last_month'},'id':'ledger'}]),
        ToolMessage(content='{}',tool_call_id='ledger')]
    assert pending_read_tool(ctx,[message,*calls]) is None


def test_inventory_options_keep_their_own_citations():
    from availability.presentation import grouped_options
    options=[{'name':name,'source_urls':['https://example.com/'+key],
        'check_in':'2099-12-21','check_out':'2099-12-30','room_type':'King'}
        for name,key in [('Hotel Alpha','alpha'),('Hotel Beta','beta')]]
    result={'domain':'hotels','criteria':{'destination':'New York'},'status':'completed','available':True,
        'options':options,'sources':[{'url':o['source_urls'][0],'title':o['name']} for o in options]}
    answer=grouped_options([result])
    assert '[Hotel Alpha](https://example.com/alpha)' in answer
    assert '[Hotel Beta](https://example.com/beta)' in answer
    assert '[Hotel Beta](https://example.com/alpha)' not in answer


@pytest.mark.parametrize('topic,secondary',[('Travel','Lifestyle'),('Dining','Lifestyle'),('Computing','Shopping')])
def test_closed_native_result_reference_ignores_incidental_classification_topics(topic,secondary):
    from personal_agent.completed_work import checkpoint_context_reference
    ctx={'current_user_message':{'id':7,'content':'Using only the options you just listed, compare them. Do not search again.'},
        'turn_analysis':{'accepted':False,'prediction':{'topics':[topic,secondary],'intents':['compare'],'entities':[]}},
        'harness_turns':[{'source_message_id':3,'resolved_context':{'context_id':'owned-context','topic':topic},
            'resolved_task':{'domain':'custom'},'tool_calls':[{'tool':'read_options','call_id':'actual',
                'parameters':{},'finished_at':1,'status':'returned','result':{'status':'completed','records':[{'id':'one','name':'First option'}]}}]}]}
    assert checkpoint_context_reference(ctx)=={'context_id':'owned-context','source_message_id':3,'call_id':'actual'}
    ctx['turn_analysis']['prediction']['entities']=[{'type':'other_entity','text':'New subject','source_message':7}]
    assert checkpoint_context_reference(ctx) is None


@pytest.mark.parametrize('change',[{'accepted':False},{'tool_task':{'bounded':False}},
    {'tool_task':{'action_status':'uncertain'}}])
def test_uncertain_requests_keep_normal_model_planning(change):
    ctx=context('travel_search_rooms')
    for key,value in change.items():
        if key=='tool_task':ctx['turn_analysis'][key].update(value)
        else:ctx['turn_analysis'][key]=value
    assert pending_read_tool(ctx,[HumanMessage(id='aster-user-7',content='Uncertain task')]) is None
