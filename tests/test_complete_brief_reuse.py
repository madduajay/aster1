"""Completeness/provenance gates precede GLiNER and LLM specialist parsing."""
import copy,json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from availability.analysis_policy import mode_context
from availability.contracts import Task
from availability.execution import Recorder,current
from availability.extraction import context,task_entities
from personal_agent.local_entities import labels


def task_for(domains=('dining',),mode='auto'):
    queries=[{'domain':d,'criteria':{'location' if d=='dining' else 'destination':'Phoenix'},'research_only':True} for d in domains]
    evidence=[{'query_index':i,'field':next(iter(q['criteria'])),'source_message_ids':[1]} for i,q in enumerate(queries)]
    return Task(request_id='complete-brief',user_id='owner',session_id='chat',source_message_id=1,
        prompt='Find options in Phoenix.',analysis_mode=mode,queries=queries,
        task_brief={'method':'conversation_model','field_evidence':evidence,'unknown_fields':[],'validation_errors':[]})


@pytest.fixture
def state():
    audit={'extractions':[]};token=context.set(audit);recorder=Recorder();trace=current.set(recorder)
    try:yield audit,recorder
    finally:current.reset(trace);context.reset(token)


@pytest.mark.parametrize('mode',['auto','llm'])
@pytest.mark.parametrize('domains',[('dining',),('hotels',),('flights',),('hotels','flights')])
async def test_complete_brief_skips_both_extractors_and_saves_an_honest_audit(mode,domains,monkeypatch,state):
    task=task_for(domains,mode);before=task.model_dump();token=mode_context.set(mode)
    local=AsyncMock(side_effect=AssertionError('Validated brief must skip GLiNER'))
    monkeypatch.setattr('availability.extraction.local_entities',local)
    create=AsyncMock(side_effect=AssertionError('Validated brief must skip LLM parsing'))
    try:row=await task_entities(NS(responses=NS(create=create)),task,domains[0])
    finally:mode_context.reset(token)
    local.assert_not_awaited();create.assert_not_awaited()
    assert row['extraction_skipped'] and row['skip_reason']=='complete_validated_task_brief'
    assert row['gliner_used'] is False and row['llm_used'] is False
    assert row['timings_ms']=={'gliner':0,'llm':0}
    assert len(row['reused_query_fields'])==len(domains) and task.model_dump()==before
    audit,recorder=state
    assert audit['extractions']==[row]
    assert [s['kind'] for s in recorder.snapshot()['steps']]==['task_query_reuse']


@pytest.mark.parametrize('problem',['unknown','validation_error','missing_provenance','legacy','unspecified_completeness','missing_required_field','invalid_parameter','second_query_gap'])
@pytest.mark.parametrize('mode',['auto','llm'])
async def test_missing_or_uncertain_brief_keeps_extraction_fallback(problem,mode,monkeypatch,state):
    task=task_for(('hotels','flights') if problem=='second_query_gap' else ('dining',),mode)
    if problem=='unknown':task.task_brief['unknown_fields']=[{'query_index':0,'fields':['date']}]
    elif problem=='validation_error':task.task_brief['validation_errors']=[{'query_index':0,'fields':['location']}]
    elif problem=='missing_provenance':task.task_brief['field_evidence']=[]
    elif problem=='legacy':task.task_brief['method']='legacy'
    elif problem=='unspecified_completeness':task.task_brief.pop('unknown_fields')
    elif problem=='missing_required_field':task.queries[0].research_only=False
    elif problem=='invalid_parameter':
        task.queries[0].criteria['party_size']=-1
        task.task_brief['field_evidence'].append({'query_index':0,'field':'party_size','source_message_ids':[1]})
    elif problem=='second_query_gap':task.task_brief['field_evidence'].pop()
    before=copy.deepcopy(task.model_dump());domain=task.queries[0].domain
    local=AsyncMock(return_value={'used':True,'entities':[]})
    monkeypatch.setattr('availability.extraction.local_entities',local)
    create=AsyncMock(return_value=NS(output_text=json.dumps({kind:[] for kind in labels(domain,'task')})))
    token=mode_context.set(mode)
    try:row=await task_entities(NS(responses=NS(create=create)),task,domain)
    finally:mode_context.reset(token)
    assert not row.get('extraction_skipped')
    assert local.await_count==(1 if mode=='auto' else 0)
    create.assert_awaited_once()
    assert row['status']=='completed' and task.model_dump()==before


async def test_saved_preference_provenance_is_also_reusable(monkeypatch,state):
    task=task_for();task.queries[0].criteria['party_size']=2
    task.task_brief['field_evidence'].append({'query_index':0,'field':'party_size',
        'source_kind':'saved_preference','memory_key':'preference.dining.reservations'})
    local=AsyncMock(side_effect=AssertionError('Do not reparse an established preference'))
    monkeypatch.setattr('availability.extraction.local_entities',local)
    row=await task_entities(None,task,'dining')
    assert row['extraction_skipped'] and row['reused_query_fields'][1]['value']==2
    local.assert_not_awaited()


@pytest.mark.parametrize('domain,values',[
    ('dining',{'venue':'Garden Table','location':'Phoenix','date':'2099-12-01','party_size':2,'preferred_time':'19:00'}),
    ('hotels',{'hotel':'Harbor Hotel','destination':'Dublin','check_in':'2099-12-01','check_out':'2099-12-04','guests':2,'rooms':1}),
    ('flights',{'origin':'PHX','destination':'LHR','departure_date':'2099-12-01','passengers':2,'cabin':'business'}),
])
async def test_complete_inventory_brief_also_skips_both_extractors(domain,values,monkeypatch,state):
    task=task_for((domain,));task.queries[0].criteria=values;task.queries[0].research_only=False
    task.task_brief['field_evidence']=[{'query_index':0,'field':key,'source_message_ids':[1]} for key in values]
    local=AsyncMock(side_effect=AssertionError('Complete inventory brief must be reused'))
    monkeypatch.setattr('availability.extraction.local_entities',local)
    row=await task_entities(None,task,domain)
    assert row['extraction_skipped'] and len(row['reused_query_fields'])==len(values)
    assert task.queries[0].criteria==values
    local.assert_not_awaited()
