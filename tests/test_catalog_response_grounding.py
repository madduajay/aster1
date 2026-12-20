"""Failed/partial catalog lookups cannot resurrect old or invented records."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from personal_agent.response_parts import select_additions,additional_prose,empty_catalog_results
from availability.presentation import compose_response
from personal_agent.agent import ResearchDecision
from dining_test_helpers import agent_service,submit_agent

OLD='https://aster.localhost:55468/api/catalog/records/old-memory-record'
ACTUAL='https://aster.localhost:55468/api/catalog/records/actual-record'


def group(status='needs_input',records=()):
    return {'data_mode':'local_demo','provenance':'local_catalog',
        'results':[{'domain':'dining','status':'error' if status!='completed' else 'researched','research_only':True}],
        'research':[{'status':status,'candidates':list(records),'sources':[{'url':ACTUAL}] if records else []}],
        'response_sections':[{'kind':'domain_research','domain':'dining','title':'Dining research',
            'status':'error' if status!='completed' else 'completed','items':list(records),
            'sources':[{'url':ACTUAL}] if records else [],'message':'Choose a supported city.' if not records else ''}]}


@pytest.mark.parametrize('status',['needs_input','error','completed'])
async def test_no_returned_records_skips_selector_and_rejects_old_memory_or_invented_list(status):
    groups=[group(status)];answer=f'Here are restaurants:\n\n- [Memory Restaurant]({OLD}) — $37.\n- Invented Restaurant — great food.'
    model=SimpleNamespace(with_structured_output=AsyncMock(side_effect=AssertionError('No selection LLM needed')))
    text,meta=await select_additions(model,answer,'Show restaurants',groups)
    assert empty_catalog_results(groups) and text=='' and not meta['llm_used']
    assert additional_prose(answer,groups)==''
    final=compose_response(answer,'',groups,selected=True)
    assert 'Memory Restaurant' not in final and 'Invented Restaurant' not in final and '$37' not in final
    assert 'Choose a supported city' in final
    model.with_structured_output.assert_not_called()


async def test_partial_success_retains_actual_records_but_rejects_selector_attempt_to_add_stale_record():
    record={'id':'actual-record','name':'Actual Restaurant','description':'Actual returned description.',
        'source_urls':[ACTUAL],'data_mode':'local_demo'}
    groups=[group('completed',[record]),group('error')]
    answer=f'Also try [Memory Restaurant]({OLD}).'
    selector=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value={'parts':[{'block':0,'quote':answer}]})))
    text,meta=await select_additions(selector,answer,'Show restaurants and explain',groups)
    assert not text
    final=compose_response(answer,'',groups,selected=True)
    assert 'Actual Restaurant' in final and ACTUAL in final and 'Memory Restaurant' not in final


def test_failed_section_cannot_publish_leftover_records_or_body():
    record={'id':'old-memory-record','name':'Memory Restaurant','source_urls':[OLD],'data_mode':'local_demo'}
    failed=group('error',[record])
    failed['research'][0]['sources']=[{'url':OLD}]
    failed['response_sections'][0].update(sources=[{'url':OLD}],body='Memory Restaurant is recommended.')
    final=compose_response('Memory Restaurant is recommended.','',[failed],selected=True)
    assert empty_catalog_results([failed]) and 'Memory Restaurant' not in final


@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_native_deepagent_escalation_cannot_answer_failed_lookup_with_historical_restaurants(database,users,user_index):
    answer=f'Here are 3 local options:\n\n- [Memory Restaurant]({OLD}) — vegetarian, about $37.'
    query={'domain':'dining','criteria':{'location':'Atlantis AZ'},'research_only':True}
    service=agent_service(database,[AIMessage(content='',tool_calls=[{'name':'delegate_dining',
        'args':{'queries':[query]},'id':'failed-lookup','type':'tool_call'}]),AIMessage(content=answer)])
    decision=ResearchDecision(requires_research=False,availability_domains=['dining'],dining_availability=True)
    service.engine.research_model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(return_value=decision)))
    service.engine.composition_model=SimpleNamespace(with_structured_output=AsyncMock(side_effect=AssertionError('No selection inference')))
    async def failed(user,run,*args,**kwargs):
        result=group('needs_input');database.event(run,'availability_result',result);return result
    service.availability.delegate=failed
    try:
        user=users[user_index]['id'];sid=database.new_session(user)
        result=await submit_agent(service,user,sid,'Show restaurants in Atlantis AZ')
        assert 'Memory Restaurant' not in result['reply'] and '$37' not in result['reply']
        assert 'Choose a supported city' in result['reply']
        service.engine.composition_model.with_structured_output.assert_not_called()
    finally:await service.close();await service.engine.client.close()
