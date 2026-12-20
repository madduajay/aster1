"""Registry contracts bind model predictions without parsing user language."""
import pytest
from availability.capabilities import CAPABILITIES
from personal_agent.model_tasks import contract,missing_slots
from personal_agent.nlu import TurnAnalyzer
from personal_agent.nlu_schema import prepare,context_proposal
from test_turn_analysis import Judge,prediction


@pytest.mark.parametrize('action',list(CAPABILITIES))
def test_model_action_binds_registered_capability(action):
    p=prediction(1,action=action).model_dump()
    result=contract({'prediction':p,'backend':'gliner'},1)
    cap=CAPABILITIES[action]
    assert result['action']==action and result['domain']==cap.domain
    assert result['required_parameters']==list(cap.required)
    assert result['parameter_backend']=='model_entities'
    assert not result['bounded'] if cap.mutation else result['bounded']


def test_reasoning_never_becomes_a_direct_capability():
    p=prediction(1,action='planning_or_reasoning',intents=['compare'],complexity='high').model_dump()
    assert contract({'prediction':p,'backend':'llm'},1) is None


def test_missing_required_slots_request_entity_review_instead_of_parser_defaults():
    p=prediction(1,action='travel_search_rooms')
    assert set(missing_slots(p))=={'destination','check_in','check_out','guests','rooms'}


async def test_llm_predicts_action_and_entities_in_one_structured_call(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','Show hotels in New York')
    p=prediction(mid,action='travel_search_hotels',topics=['Travel'],entities=[dict(type='city',text='New York',
        source_message=mid,start=15,end=23,confidence=.99)])
    prepare(database,user,sid,mid,'llm');a=TurnAnalyzer(database,Judge(p))
    try:
        result=await a.analyze(user,sid,mid)
        assert result['accepted'] and result['tool_task']['action']=='travel_search_hotels'
        assert set(result['llm_requested_fields'])=={'topics','intents','complexity','dialogue_act','action','entities'}
        assert len(a.llm.calls)==1
        assert result['entity_sources'][0]['backend']=='llm'
        assert context_proposal(result,{'id':mid,'content':'Show hotels in New York'})
    finally:await a.close()
