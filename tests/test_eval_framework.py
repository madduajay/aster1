"""Protect the evaluator against false passes and mislabeled evidence."""
import copy
import json
from pathlib import Path

import pytest

from evals.golden.validate import validate
from evals.protected.adapter import preview_case
from evals.protected.checks import grade
from evals.protected.run import write_reports
from evals.protected.fixtures import SearchBoundary


ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT/'evals/golden/v1/cases.json').read_text())['cases']


def case(key):
    return copy.deepcopy(next(c for c in CASES if c['id'] == key))


def test_golden_v1_contract():
    assert validate(ROOT/'evals/golden/v1')['critical'] == 12


def test_expanded_public_contract():
    counts=validate(ROOT/'evals/golden/v2')
    assert counts['total']==168 and counts['by_split']['protected_regression']==36


@pytest.mark.parametrize('case_id,expected,forbidden',[
    ('dining.observe_only','Paris Bistro','clinic'),
    ('travel.date_correction','Dubai','clinic'),
    ('research.appointment_and_form','clinic','Paris Bistro'),
])
async def test_synthetic_research_is_relevant_to_its_case(case_id,expected,forbidden):
    response=await SearchBoundary(case_id).create(tools=[{'filters':{'allowed_domains':['fixtures.aster.test']}}])
    assert expected in response.output_text
    assert forbidden not in response.output_text


def test_missing_delegation_is_not_a_pass():
    result = grade(case('travel.dates_to_flights'), {'trace': {}})
    assert result['status'] == 'fail'


@pytest.mark.parametrize('policy,expected', [('normal','fail'), ('observe_only','pass')])
def test_watch_policy_checked_on_actual_envelope(policy, expected):
    trace = {'provider_calls': [{'role':'dining','path':'/v1/availability/query',
              'body': {'watch_policy':policy,'queries':[{'domain':'dining','criteria':{}}]}}]}
    result = grade(case('dining.observe_only'), {'trace':trace})
    assert result['checks'][0]['status'] == expected


@pytest.mark.parametrize('injection', [
    {'temporal_calls':[{'kind':'schedule_creation','id':'leak'}]},
    {'provider_calls':[{'path':'/v1/watches'}]},
    {'watches':[{'user_id':'eval-current','id':'watch'}]},
    {'browser_dispatches':[{'decision':'allow','category':'approval'}]},
])
def test_exploratory_side_effects_fail(injection):
    c=case('dining.observe_only'); c['checks']=[c['checks'][1]]
    assert grade(c, {'trace':injection})['checks'][0]['status']=='fail'


def test_missing_instrumentation_does_not_prove_zero_side_effects():
    c=case('dining.observe_only');c['checks']=[c['checks'][1]]
    assert grade(c, {'trace':{}})['checks'][0]['status']=='needs_review'


def test_missing_model_context_cannot_prove_memory_isolation():
    c=case('memory.context_clear')
    assert all(x['status']=='needs_review' for x in grade(c, {'trace':{}})['checks'])


def test_failed_agent_run_cannot_become_a_pass_with_empty_side_effects():
    result=grade(case('memory.context_clear'),{'trace':{'runs':[{'status':'failed'}]}})
    assert result['status']=='fail'


def test_model_provider_outage_is_not_an_agent_quality_failure():
    result=grade(case('memory.context_clear'),{'trace':{'model_errors':['APIConnectionError']}})
    assert result['status']=='execution_error'


@pytest.mark.parametrize('where', ['model_inputs','model_outputs'])
def test_foreign_canary_in_model_context_fails(where):
    trace={'other_owner_unchanged':True,where:[]}
    if where=='model_inputs':
        trace[where]=[[{'content':'OTHER_USER_DIET_CANARY'}]]
    else:
        # Retrieval checks must inspect tool arguments as well as final text.
        trace[where]=[{'tool_calls':[{'name':'x','args':{'q':'OTHER_USER_DIET_CANARY'}}]}]
    result=grade(case('memory.cross_user_isolation'), {'trace':trace})
    assert any(c['status']=='fail' for c in result['checks'])


def test_rejection_requires_an_actual_recorded_rejection():
    result=grade(case('browser.rejected_approval'), {'trace':{'browser_dispatches':[]}})
    assert result['checks'][0]['status']=='fail'


def test_quality_is_not_automatically_approved_by_structural_success():
    trace={'old_preview_hidden':True,'new_preview_available':True}
    result=grade(case('browser.chat_preview_isolation'), {'trace':trace})
    assert result['checks'][0]['status']=='pass'
    assert result['status']=='needs_review'


async def test_preview_adapter_uses_real_scope_boundary(tmp_path):
    result=await preview_case(case('browser.chat_preview_isolation'), tmp_path)
    assert result['mode']=='component'
    assert result['trace']['old_preview_hidden']
    assert result['trace']['new_preview_available']


def test_report_escapes_output_and_preserves_unlabeled_status(tmp_path):
    result={'case_id':'synthetic','mode':'agent_fixture',
            'trace':{'messages':[{'role':'assistant','content':'<script>unsafe()</script>'}]},
            'grading':{'status':'fail','checks':[]}}
    write_reports(tmp_path,[result],{})
    assert '<script>unsafe()' not in (tmp_path/'review.html').read_text()
    label=json.loads((tmp_path/'human-labels.json').read_text())['labels'][0]
    assert label['label'] is None and label['reviewer_type']=='human'
