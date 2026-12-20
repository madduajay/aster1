"""Website reading must fill per-item gaps even without URL hints."""
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from personal_agent.agent import Engine,ResearchDecision
from personal_agent.browser_tasks import BrowserTasks
from personal_agent.memory import Memory
from personal_agent.service import Service
from personal_agent.website_research import needs_continuation
from conftest import SummaryModel
from test_agent import ScriptedModel,wait_service
from test_browser_first import Host,call,seed_preview
from test_browser_tasks import boundary,prepare


@pytest.mark.parametrize('existing_preview',[False,True])
@pytest.mark.parametrize('routed_read',[False,True])
async def test_missing_per_item_details_force_continuation_without_url_hints(database,users,tmp_path,existing_preview,routed_read):
    uid=users[0]['id'];host=Host();calls=[]
    class Reader(BrowserTasks):
        async def delegate(self,user,run,call_id,task,domains,inspect_only=False):
            calls.append(task)
            assert inspect_only and domains==['example.com']
            if len(calls)==1:
                result={'status':'unverified','verification':{'success':False,'reason':'Only card names were read.'},
                    'browser_followup':{'links':[],'missing_information':['Annual fees and benefits for Amber and Jade']}}
            else:
                result={'status':'verified','verification':{'success':True,'reason':'Both cards have observed detail evidence.',
                    'evidence':['Amber has no annual fee and earns two points.','Jade has a $95 annual fee and lounge access.']},
                    'observed_text':'Amber: no annual fee, two points. Jade: $95 annual fee, lounge access.'}
            database.execute("INSERT INTO browser_use_tasks(id,user_id,run_id,call_id,objective,domains,inspect_only,status,created,result) VALUES(?,?,?,?,?,?,1,'completed',?,?)",
                ('read-'+str(len(calls)),user,run,call_id,task,json.dumps(domains),time.time(),json.dumps(result)))
            return result
    manager=Reader(database,host,'sk-test',None)
    sid=seed_preview(database,uid)[0] if existing_preview else database.new_session(uid)
    responses=[call('browser_task',{'task':'Read https://example.com/benefits and summarize benefits by card',
                'official_domains':['example.com'],'inspect_only':not routed_read},'hub'),
        call('browser_task',{'task':'Read card details','official_domains':['example.com'],'inspect_only':True},'details'),
        AIMessage(content='Amber: no annual fee, two points. Jade: $95 annual fee, lounge access.')]
    model=ScriptedModel(responses=responses)
    search=AsyncMock(side_effect=AssertionError('Website details supply the answer'))
    router=SimpleNamespace(with_structured_output=lambda schema,*a,**k:SimpleNamespace(ainvoke=AsyncMock(
        return_value=ResearchDecision(requires_research=False,browser_navigation=True,browser_research=True)
        if schema is ResearchDecision else SimpleNamespace(relevant=True)))) if routed_read else None
    async with AsyncSqliteSaver.from_conn_string(str(tmp_path/'graph.sqlite')) as saver:
        engine=Engine(database,host,saver,'sk-test',model=model,browser_tasks=manager,research_model=router,
            client=SimpleNamespace(responses=SimpleNamespace(create=search)))
        service=Service(database,engine);service.memory=Memory(database,SummaryModel())
        rid=(await service.submit(uid,sid,'Open https://example.com/benefits and summarize benefits by card'))['run_id']
        await wait_service(service,rid)
        assert len(calls)==2
        assert model.choices[1] is None # native planning; read-only and continuation gates remain in the tool
        assert 'Annual fees and benefits for Amber and Jade' in calls[1]
        assert 'find_controls' in calls[0]  # Runtime loaded the actual skill.
        assert len(database.rows("SELECT id FROM events WHERE run_id=? AND kind='browser_context_attempt'",(rid,)))==2
        answer=database.one("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id DESC LIMIT 1",(sid,))['content']
        assert 'Amber' in answer and 'Jade' in answer and 'couldn’t confirm' not in answer
        search.assert_not_awaited()


@pytest.mark.parametrize('status',['unknown','blocked','rejected','interrupted','cancelled','verified'])
def test_skill_never_continues_failed_or_completed_actions(status):
    assert not needs_continuation({'status':status,'browser_followup':{'missing_information':['Benefit details']}},1)


def test_skill_continuation_is_bounded_and_respects_transaction_and_recovery_boundary():
    result={'status':'unverified','browser_followup':{'missing_information':['Benefit details']}}
    assert needs_continuation(result,1)
    assert not needs_continuation(result,2)
    assert not needs_continuation({**result,'research_continuation_allowed':False},1)


@pytest.mark.parametrize('has_evidence',[False,True])
def test_incomplete_read_reports_specific_gap_and_only_retains_grounded_partial(boundary,has_evidence):
    manager,user=boundary
    result={'status':'unverified','verification':{'success':False,'reason':'Jade benefit details were not retrieved.',
        'evidence':['Amber earns two points.'] if has_evidence else []}}
    manager.db.execute("UPDATE browser_use_tasks SET inspect_only=1,result=? WHERE id='browser-task'",(json.dumps(result),))
    service=Service(manager.db,SimpleNamespace(browsers=manager.browsers,model=SummaryModel()))
    answer=service.browser_outcome(user,'browser-run','Amber earns two points.')
    assert 'Jade benefit details were not retrieved' in answer
    assert ('Amber earns two points' in answer)==has_evidence
    assert 'couldn’t confirm that the website completed' not in answer


async def test_uncertain_submission_is_not_presented_as_partial_research(boundary):
    manager,user=boundary
    row=await prepare(manager)
    manager.db.execute("UPDATE browser_use_actions SET status='unknown' WHERE id=?",(row['id'],))
    result={'status':'unknown','verification':{'reason':'Submission outcome unknown','evidence':['Page text']}}
    manager.db.execute("UPDATE browser_use_tasks SET inspect_only=1,result=? WHERE id='browser-task'",(json.dumps(result),))
    service=Service(manager.db,SimpleNamespace(browsers=manager.browsers,model=SummaryModel()))
    assert 'couldn’t confirm' in service.browser_outcome(user,'browser-run','Unsupported success')
