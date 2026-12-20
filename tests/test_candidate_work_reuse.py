"""Skip proven extraction work, repair only gaps, and retain validation."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from availability.analysis_policy import mode_context
from availability.contracts import Task
from availability.extraction import context,task_entities
from availability.research import extract
from personal_agent.local_entities import labels


def entity(text,value,kind,score=.99):
    start=text.index(value)
    return {'type':kind,'text':value,'start':start,'end':start+len(value),'confidence':score}


@pytest.fixture
def audit():
    state={'extractions':[]};token=context.set(state);mode=mode_context.set('auto')
    try:yield state
    finally:context.reset(token);mode_context.reset(mode)


def client(value):
    return SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=SimpleNamespace(output_text=json.dumps(value)))))


@pytest.mark.parametrize('domain,kind,name,text',[
    ('dining','restaurant','Venue Alpha','Regional cooking with vegetarian options.'),
    ('hotels','hotel','Hotel Alpha','A four-star hotel with beach access.'),
])
async def test_confident_cited_entries_need_no_candidate_llm(domain,kind,name,text,monkeypatch,audit):
    answer=f'- **{name}** — {text} [Source](https://alpha.example/details)'
    local=AsyncMock(return_value={'used':True,'entities':[entity(answer,name,kind)]})
    monkeypatch.setattr('availability.extraction.local_entities',local)
    api=client({});api.responses.create.side_effect=AssertionError('Resolved evidence must not be regenerated')
    result=await extract(api,domain,answer,[{'url':'https://alpha.example/details'}],{'stars':4} if domain=='hotels' else {})
    assert [r['name'] for r in result]==[name]
    api.responses.create.assert_not_awaited();local.assert_awaited_once()
    row=audit['extractions'][0]
    assert row['backend']=='gliner+evidence' and row['timings_ms']['llm']==0
    assert row['work_reuse']['candidate_llm_calls_avoided']==1
    assert row['field_sources'][name]['name']['backend']=='gliner'
    assert row['field_sources'][name]['source_urls']['backend']=='evidence'


async def test_only_the_uncovered_candidate_goes_to_llm(monkeypatch,audit):
    a='- **Venue Alpha** — Regional food. [Source](https://alpha.example/)'
    b='- **Venue Beta** — Seasonal dining. [Source](https://beta.example/)';answer=a+'\n\n'+b
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,
        'entities':[entity(answer,'Venue Alpha','restaurant'),entity(answer,'Venue Beta','restaurant',.5)]}))
    api=client({'candidates':[{'name':'Venue Beta','evidence_quote':b,'source_urls':['https://beta.example/'],
        'description':'Seasonal dining.','stars':None,'connections':[],'route_verified':False}]})
    result=await extract(api,'dining',answer,[{'url':'https://alpha.example/'},{'url':'https://beta.example/'}],{})
    assert [r['name'] for r in result]==['Venue Alpha','Venue Beta']
    sent=json.loads(api.responses.create.call_args.kwargs['input'])
    assert sent['uncovered_entries']==[b] and sent['sources']==[{'url':'https://beta.example/'}]
    assert 'https://alpha.example/' not in api.responses.create.call_args.kwargs['input']
    assert set(api.responses.create.call_args.kwargs['text']['format']['schema']['properties'])=={'candidates'}
    row=audit['extractions'][0]
    assert row['work_reuse']['records_not_sent_to_llm']==1 and row['work_reuse']['candidate_llm_calls_avoided']==0
    assert row['field_sources']['Venue Alpha']['source_urls']['backend']=='evidence'


async def test_only_ambiguous_star_field_is_repaired(monkeypatch,audit):
    answer='- **Hotel Alpha** — A four-star property; an older guide listed five-star. [Source](https://alpha.example/)'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,
        'entities':[entity(answer,'Hotel Alpha','hotel')]}))
    api=client({'repairs':{'record_0':{'stars':4}}})
    result=await extract(api,'hotels',answer,[{'url':'https://alpha.example/'}],{'stars':4})
    assert result[0]['stars']==4
    schema=api.responses.create.call_args.kwargs['text']['format']['schema']
    assert set(schema['properties'])=={'repairs'}
    assert set(schema['properties']['repairs']['properties']['record_0']['properties'])=={'stars'}
    row=audit['extractions'][0]
    assert row['field_sources']['Hotel Alpha']['stars']['backend']=='llm'
    assert row['field_sources']['Hotel Alpha']['source_urls']['backend']=='evidence'


async def test_negative_entry_still_needs_eligibility_review(monkeypatch,audit):
    answer='- **Venue Alpha** — Not recommended; location is unverified. [Source](https://alpha.example/)'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,
        'entities':[entity(answer,'Venue Alpha','restaurant')]}))
    api=client({'repairs':{'record_0':{'eligible':False}}})
    assert not await extract(api,'dining',answer,[{'url':'https://alpha.example/'}],{})
    assert audit['extractions'][0]['llm_requested_fields']==['record_0.eligible']


async def test_no_cross_candidate_citations_are_constructed_locally(monkeypatch,audit):
    answer='- **Venue Alpha** — Source unavailable.\n\n- **Venue Beta** — Regional food. [Source](https://beta.example/)'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,
        'entities':[entity(answer,'Venue Alpha','restaurant'),entity(answer,'Venue Beta','restaurant')]}))
    result=await extract(client({}),'dining',answer,[{'url':'https://beta.example/'}],{})
    assert [r['name'] for r in result]==['Venue Beta']


@pytest.mark.parametrize('mode',['auto','llm'])
async def test_cited_main_query_is_reused_in_both_modes_and_not_credited_to_gliner(mode,monkeypatch,audit):
    text='Find dining in Phoenix. Do not reserve.';token=mode_context.set(mode)
    local=AsyncMock(return_value={'used':True,'entities':[entity(text,'Phoenix','city')]})
    monkeypatch.setattr('availability.extraction.local_entities',local)
    task=Task(request_id='known-query',user_id='u',session_id='s',source_message_id=1,prompt=text,analysis_mode=mode,
        queries=[{'domain':'dining','criteria':{'location':'Phoenix'},'research_only':True}],
        task_brief={'method':'conversation_model','field_evidence':[{'query_index':0,'field':'location','source_message_ids':[1]}],
            'unknown_fields':[],'validation_errors':[]})
    api=client({});row=await task_entities(api,task,'dining')
    api.responses.create.assert_not_awaited()
    local.assert_not_awaited()
    assert row['extraction_skipped'] and not row['gliner_used']
    assert row['backend']=='validated_query'
    assert row['reused_query_fields'][0]['value']=='Phoenix'
    assert row['work_reuse']['attribution']=='validated_main_query_reuse_not_gliner'
    assert row['work_reuse']['task_llm_calls_avoided']==1 and row['timings_ms']['llm']==0
    mode_context.reset(token)


async def test_llm_only_does_not_take_the_gliner_evidence_path(monkeypatch,audit):
    token=mode_context.set('llm')
    local=AsyncMock(side_effect=AssertionError('No GLiNER in LLM-only mode'))
    monkeypatch.setattr('availability.extraction.local_entities',local)
    answer='- **Venue Alpha** — Regional food. [Source](https://alpha.example/)'
    api=client({'candidates':[{'name':'Venue Alpha','evidence_quote':answer,'source_urls':['https://alpha.example/'],
        'description':'Regional food.','stars':None,'connections':[],'route_verified':False}]})
    try:
        assert len(await extract(api,'dining',answer,[{'url':'https://alpha.example/'}],{}))==1
        api.responses.create.assert_awaited_once();local.assert_not_awaited()
        assert audit['extractions'][0]['work_reuse']['candidate_llm_calls_avoided']==0
    finally:mode_context.reset(token)


async def test_flight_route_work_does_not_add_an_unused_gliner_pass(monkeypatch,audit):
    local=AsyncMock(side_effect=AssertionError('Flight semantics still need LLM; do not add unused NER'))
    monkeypatch.setattr('availability.extraction.local_entities',local)
    answer='- **Emirates** — Nonstop service from JFK to Dubai. [Source](https://airline.example/route)'
    api=client({'candidates':[{'name':'Emirates','evidence_quote':answer,'source_urls':['https://airline.example/route'],
        'description':'Nonstop route.','stars':None,'connections':[],'route_verified':True}]})
    assert len(await extract(api,'flights',answer,[{'url':'https://airline.example/route'}],{}))==1
    local.assert_not_awaited();api.responses.create.assert_awaited_once()
    assert audit['extractions'][0]['fallback_reason']=='route_semantics_require_llm'
