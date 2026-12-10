import json
from aster_eval.calibrate_judges import corrected_proposal
from aster_eval.evaluators.judge_grounding import execution_facts,GEVAL_ANCHORS,ANCHORS
from aster_eval.evaluators.trajectory_judges import trajectory_evidence


def test_rejected_fields_are_not_saved_and_days_are_distinct_from_nights():
    facts=execution_facts(corrected_proposal())
    first,last=facts['draft_update_attempts']
    assert first['accepted'] is False and first['saved_confirmed']=={}
    assert first['proposed_confirmed'][-1]['field']=='duration_days'
    assert last['accepted'] and set(last['saved_confirmed'])=={'start_date','end_date'}
    assert facts['date_spans'][0]['elapsed_hotel_nights']==5
    assert facts['date_spans'][0]['inclusive_calendar_days']==6


def test_framework_score_scales_are_not_mixed():
    assert '0.9–1.0' in ANCHORS['context_relevance']
    assert '9–10' in GEVAL_ANCHORS['context_relevance']
    assert '0.9–1.0' not in GEVAL_ANCHORS['context_relevance']


def test_tool_result_over_twenty_thousand_reaches_explicit_excerpt_path():
    record=corrected_proposal()
    record.tools[0]['result']=json.dumps({'status':'completed','inventory':'x'*21000})
    evidence,reason=trajectory_evidence(record)
    assert reason is None
    content=json.loads(evidence['outputs'][2]['content'])
    assert content['result_excerpt_truncated'] is True
    assert len(evidence['outputs'][2]['content'])<=18000
    assert len(evidence['outputs'])==8
