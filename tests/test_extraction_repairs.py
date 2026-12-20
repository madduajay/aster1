"""Regression coverage for scoped negation, blank repairs and final rendering."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from availability.analysis_policy import mode_context
from availability.contracts import Task
from availability.extraction import context,select,task_entities
from availability.presentation import compose_response,incomplete_research,requested_sections
from availability.research_output import validated_output
from personal_agent.local_entities import labels


def entity(text,value,kind):
    start=text.index(value)
    return {'type':kind,'text':value,'start':start,'end':start+len(value),'confidence':.99}


@pytest.mark.parametrize('domain,kind,value,text',[
    ('dining','city','Phoenix','Research restaurants in Phoenix. Do not check availability or invent dates.'),
    ('hotels','check_in','June 10','Find hotels checking in June 10. Do not book anything.'),
    ('flights','origin','JFK','Find flights from JFK. Never purchase a ticket.'),
])
async def test_control_negation_does_not_demote_confident_task_facts(monkeypatch,domain,kind,value,text):
    token=mode_context.set('auto')
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,'entities':[entity(text,value,kind)]}))
    try:
        patch={k:[] for k in labels(domain,'task') if k!=kind}
        client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=SimpleNamespace(output_text=json.dumps(patch)))))
        task=Task(request_id='scoped-negation',user_id='u',session_id='s',source_message_id=1,
            prompt=text,queries=[{'domain':domain,'criteria':{},'research_only':True}])
        row=await task_entities(client,task,domain)
        assert row['field_sources'][kind]['backend']=='gliner'
        assert row['entities'][0]['text']==value and row['entities'][0]['backend']=='gliner'
        assert kind not in client.responses.create.call_args.kwargs['text']['format']['schema']['properties']
    finally:mode_context.reset(token)


async def test_actual_negation_stays_uncertain_but_unrelated_fact_is_retained(monkeypatch):
    text='Avoid Phoenix, choose Kyoto. Do not check inventory.';token=mode_context.set('auto')
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,
        'entities':[entity(text,'Phoenix','city'),entity(text,'Kyoto','city'),entity(text,'inventory','other_parameter')]}))
    try:
        row=await select(text,'hotels','task')
        assert [e['text'] for e in row['locked_entities']]==['Kyoto']
        assert [e['text'] for e in row['uncertain_entities']]==['Phoenix']
    finally:mode_context.reset(token)


@pytest.mark.parametrize('reason',['blank','incomplete','malformed'])
@pytest.mark.parametrize('mode',['auto','llm'])
async def test_blank_or_incomplete_field_repair_retries_without_reextracting_locked_fields(monkeypatch,reason,mode):
    text='Find venues in Phoenix. Do not reserve.';token=mode_context.set(mode);state={'extractions':[]};trace=context.set(state)
    local=AsyncMock(return_value={'used':True,'entities':[entity(text,'Phoenix','city')]})
    monkeypatch.setattr('availability.extraction.local_entities',local)
    pending=[k for k in labels('dining','task') if mode=='llm' or k!='city'];patch={k:[] for k in pending}
    if mode=='llm':patch['city']=[{k:v for k,v in entity(text,'Phoenix','city').items() if k!='type'}]
    bad=SimpleNamespace(output_text='' if reason!='malformed' else '{bad',status='incomplete' if reason=='incomplete' else 'completed',incomplete_details=SimpleNamespace(reason='max_output_tokens'))
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(side_effect=[bad,SimpleNamespace(output_text=json.dumps(patch),status='completed')])))
    task=Task(request_id='retry-repair',user_id='u',session_id='s',source_message_id=1,prompt=text,
        analysis_mode=mode,queries=[{'domain':'dining','criteria':{},'research_only':True}])
    try:
        row=await task_entities(client,task,'dining')
        assert row['status']=='completed' and not row.get('error')
        assert [r['status'] for r in row['llm_attempts']]==['failed','completed']
        assert local.await_count==(1 if mode=='auto' else 0)
        assert row['entities'][0]['backend']==('gliner' if mode=='auto' else 'llm')
        assert [c.kwargs['max_output_tokens'] for c in client.responses.create.call_args_list]==[4096,8192]
        assert client.responses.create.call_args_list[0].kwargs['text']==client.responses.create.call_args_list[1].kwargs['text']
    finally:mode_context.reset(token);context.reset(trace)


@pytest.mark.parametrize('domain',['dining','hotels','flights'])
def test_success_and_partial_output_cannot_resurrect_rejected_candidates(domain):
    good='Accepted Venue';bad='Rejected Venue';url='https://venue.example/details'
    evidence={'status':'completed','answer':f'- {good}\n- {bad}',
        'sources':[{'url':url}],'candidates':[{'name':good,'description':'A verified option.','source_urls':[url]}],
        'candidate_validation':{'rejected':[{'name':bad,'reason':'No returned citation'}]}}
    clean=validated_output(evidence)
    assert bad not in clean['answer'] and good in clean['answer']
    section={'kind':'domain_research','domain':domain,'title':'Recommendations',
        'body':evidence['answer'],'items':clean['candidates'],'sources':clean['sources']}
    groups=[{'results':[{'domain':domain,'status':'error'}],'research':[evidence],'response_sections':[section]}]
    result=compose_response('- '+bad+' is another option.\n\nMuseum details are retained.','',groups)
    assert good in result and bad not in result and 'Museum details are retained.' in result
    assert bad not in incomplete_research(groups,'')
    assert result.count(good)==1


def test_empty_validated_set_does_not_render_raw_recommendations():
    section={'kind':'domain_research','title':'Restaurants','body':'Rejected Venue is a great pick.',
        'items':[],'sources':[{'url':'https://source.example/'}]}
    assert requested_sections([{'response_sections':[section]}],'')==''


async def test_citation_hostname_is_not_retained_as_a_confident_venue(monkeypatch):
    text='Nook Kitchen is a restaurant. [nookkitchen.com](https://nookkitchen.com/)';token=mode_context.set('auto')
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,
        'entities':[entity(text,'Nook Kitchen','restaurant'),entity(text,'nookkitchen','restaurant')]}))
    try:
        row=await select(text,'dining','candidates')
        assert [e['text'] for e in row['locked_entities']]==['Nook Kitchen']
        assert row['discarded_entities'][0]['reason']=='citation_metadata_not_a_candidate_name'
    finally:mode_context.reset(token)


@pytest.mark.parametrize('domain',['dining','hotels','flights'])
def test_returned_citation_cannot_be_borrowed_from_another_candidate(domain):
    from availability.research import Candidates,validate_candidates
    answer='- Venue Alpha has quiet dining. [Source](https://alpha.example/)\n- Venue Beta serves regional food. [Source](https://beta.example/)'
    row={'name':'Venue Alpha','evidence_quote':'Venue Alpha has quiet dining.',
        'source_urls':['https://beta.example/'],'stars':None,'connections':[],'route_verified':True,'description':''}
    rejected=[]
    result=validate_candidates(domain,Candidates(candidates=[row]),answer,
        [{'url':'https://alpha.example/'},{'url':'https://beta.example/'}],{},diagnostics=rejected)
    assert not result and rejected[0]['reason']=='Candidate entry does not cite its selected source'


def test_misaligned_retained_name_is_not_repaired_with_another_candidates_quote():
    from availability.research import Candidates,validate_candidates
    answer='Venue Alpha is in the city.\nVenue Beta has regional food.'
    row={'name':'Venue Alpha','evidence_quote':'Venue Beta has regional food.',
        'source_urls':['https://source.example/'],'stars':None,'connections':[],'route_verified':False,'description':''}
    rejected=[]
    assert not validate_candidates('dining',Candidates(candidates=[row]),answer,[{'url':'https://source.example/'}],{},diagnostics=rejected)
    assert rejected[0]['reason']=='No exact evidence quote for this candidate'
