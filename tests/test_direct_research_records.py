"""The research call creates records; independent source/evidence checks stay local."""
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
from availability.research import search
from availability.research_records import validated
from availability.extraction import context

URL='https://venues.example/one'
def record(name='Garden Table',description='Serves regional cuisine.',url=URL,**extra):
    quote=name+' is in Phoenix.'
    return dict(name=name,description=quote+' '+description+' [Source]('+url+')',source_urls=[url],**extra)

def response(records,urls=(URL,),**extra):
    return NS(status='completed',output_text=json.dumps({'candidates':records}),output=[
        NS(type='web_search_call',action=NS(sources=[{'url':u} for u in urls]))],**extra)


@pytest.mark.parametrize('domain,criteria,extra',[
    ('dining',{'location':'Phoenix'},{}),
    ('hotels',{'destination':'Phoenix','stars':4},{'stars':4}),
    ('flights',{'origin':'PHX','destination':'LHR'},{'connections':[],'route_verified':True}),
])
async def test_one_research_call_returns_records_without_any_extractor(monkeypatch,domain,criteria,extra):
    name='British Airways' if domain=='flights' else 'Garden Table'
    row=record(name,**extra)
    if domain=='hotels':row=record(name,'A 4-star hotel.',**extra)
    create=AsyncMock(return_value=response([row]));never=AsyncMock(side_effect=AssertionError('Redundant extractor called'))
    monkeypatch.setattr('availability.research.extract',never)
    monkeypatch.setattr('availability.extraction.local_entities',never)
    state={'extractions':[]};token=context.set(state)
    try:result=await search(NS(responses=NS(create=create)),domain,criteria)
    finally:context.reset(token)
    assert [c['name'] for c in result['candidates']]==[name]
    assert create.await_count==1 and never.await_count==0
    assert create.call_args.kwargs['text']['format']['strict']
    assert result['record_generation']['post_research_extraction_calls']==0
    assert state['extractions'][0]['stage']=='research_records'
    assert not state['extractions'][0]['gliner_used']


@pytest.mark.parametrize('mutation',[
    lambda r:r.update(source_urls=['https://invented.example/place']),
    lambda r:r.update(description='Unsupported details.'),
    lambda r:r.update(description='Only Another Restaurant is in Phoenix. [Source]('+URL+')'),
])
async def test_invalid_records_do_not_reappear_in_the_answer(mutation):
    good=record();bad=record('Other Venue');mutation(bad)
    create=AsyncMock(return_value=response([good,bad]));result=await search(NS(responses=NS(create=create)),'dining',{'location':'Phoenix'})
    assert [c['name'] for c in result['candidates']]==['Garden Table']
    assert 'Other Venue' not in result['answer'] and create.await_count==1
    assert result['candidate_validation']['rejected']


async def test_json_urls_alone_are_not_search_citations():
    result=await search(NS(responses=NS(create=AsyncMock(return_value=response([record()],urls=[])))),'dining',{'location':'Phoenix'})
    assert not result['candidates'] and not result['answer']


async def test_cited_plain_urls_can_end_a_sentence_without_losing_the_record():
    second='https://venues.example/location?p=123'
    row=record();row['source_urls'].append(second)
    row['description']='Garden Table is in Phoenix. Sources: '+URL+' and '+second+'.'
    create=AsyncMock(return_value=response([row],urls=(URL,second)))
    result=await search(NS(responses=NS(create=create)),'dining',{'location':'Phoenix'})
    assert len(result['candidates'])==1
    assert result['candidates'][0]['source_urls']==[URL,second]


@pytest.mark.parametrize('relationship,accepted',[
    ('Garden Table is outside Harbor Hotel in its neighborhood.',True),
    ('Garden Table is outside Different Hotel.',False),
    ('Garden Table is inside Harbor Hotel.',False),
    ('Garden Table is far from Harbor Hotel.',False),
])
async def test_direct_dining_keeps_exact_hotel_proximity_checks(relationship,accepted):
    row=record(description=relationship,placement='nearby')
    rejected=[];result=validated([row],'dining',{'_hotel_anchor':{'name':'Harbor Hotel'},'_placement':'nearby'},[{'url':URL}],rejected)
    assert bool(result)==accepted
    assert bool(rejected)!=accepted


@pytest.mark.parametrize('bad',[NS(status='incomplete',output_text='{}',output=[]),NS(status='completed',output_text='',output=[]),
    NS(status='completed',output_text='{"candidates":[{"name":"Partial"}]}',output=[])])
async def test_invalid_structure_gets_one_research_retry_not_extraction(bad):
    create=AsyncMock(side_effect=[bad,response([record()])])
    result=await search(NS(responses=NS(create=create)),'dining',{'location':'Phoenix'})
    assert len(result['candidates'])==1 and create.await_count==2
    assert all(c.kwargs.get('tools') for c in create.call_args_list)
    assert result['record_generation']['research_calls']==2


async def test_repeated_malformed_output_is_not_an_empty_success():
    create=AsyncMock(return_value=NS(output_text='',output=[]))
    with pytest.raises(ValueError,match='bounded retry'):await search(NS(responses=NS(create=create)),'dining',{'location':'Phoenix'})
    assert create.await_count==2


async def test_uncited_extra_urls_are_dropped_without_discarding_cited_venue():
    extra='https://venues.example/extra';row=record();row['source_urls'].append(extra)
    create=AsyncMock(return_value=response([row],urls=(URL,extra)))
    result=await search(NS(responses=NS(create=create)),'dining',{'location':'Phoenix'})
    assert [r['name'] for r in result['candidates']]==['Garden Table']
    assert result['candidates'][0]['source_urls']==[URL]
    assert [s['url'] for s in result['sources']]==[URL]


@pytest.mark.parametrize('status,detail,accepted',[
    ('confirmed','Garden Table features a heated indoor swimming pool.',True),
    ('confirmed','Garden Table has an indoor pool; cancellation is not confirmed.',True),
    ('unknown','Garden Table pool status is unknown.',False),
    ('absent','Garden Table does not have a swimming pool.',False),
    ('confirmed','Garden Table does not have a swimming pool.',False),
    ('confirmed','Garden Table has an indoor pool. The pool is temporarily closed.',False),
    ('confirmed','Garden Table offers access to a nearby public swimming pool.',False),
    ('confirmed','Garden Table is five-star.',False),
])
async def test_required_pool_needs_affirmative_exact_evidence(monkeypatch,status,detail,accepted):
    monkeypatch.setattr('availability.hotel_requirements.read_source',AsyncMock(return_value={'title':'Garden Table','text':detail}))
    row=record(description=detail,stars=5,pool_status=status,pool_evidence=detail)
    create=AsyncMock(return_value=response([row]))
    result=await search(NS(responses=NS(create=create)),'hotels',{'destination':'Phoenix','stars':5,'_research_goal':'Hotels with a swimming pool'})
    assert bool(result['candidates'])==accepted
    assert bool(result['candidate_validation']['rejected'])!=accepted
    create.assert_awaited_once()
    assert 'pool_status' in create.call_args.kwargs['text']['format']['schema']['$defs']['ResearchRecord']['properties']


async def test_pool_quote_cannot_be_invented_outside_the_cited_entry(monkeypatch):
    monkeypatch.setattr('availability.hotel_requirements.read_source',AsyncMock(return_value={'title':'Garden Table','text':'Garden Table is five-star.'}))
    row=record(description='Garden Table is five-star.',stars=5,pool_status='confirmed',pool_evidence='Garden Table has a pool.')
    result=await search(NS(responses=NS(create=AsyncMock(return_value=response([row])))),'hotels',{'destination':'Phoenix','_required_amenities':['swimming_pool']})
    assert not result['candidates'] and not result['answer']


def test_scoped_pool_requirement_survives_a_shorter_research_goal():
    from availability.hotel_requirements import pool_required
    assert pool_required({'_research_goal':'Hotels in New York'},{'current_request':'Find hotels with swimming pool'})
    assert not pool_required({'_research_goal':'Find hotels without a pool'})
    assert not pool_required({'_research_goal':'Find hotels; pool is not required'})


@pytest.mark.parametrize('page,accepted',[
    ({'title':'Garden Table','text':'Amenities: 75-foot indoor lap pool.'},True),
    ({'title':'Garden Table','text':'Fitness center and spa; no pool.'},False),
    ({'title':'Other Hotel','text':'Other Hotel has a 75-foot indoor lap pool.'},False),
    ({'title':'Hotels','text':'Garden Table has a 75-foot indoor lap pool.'},True),
])
async def test_pool_source_quote_is_checked_against_the_actual_named_property(monkeypatch,page,accepted):
    from availability.hotel_requirements import verify_sources
    row=record(description='Garden Table has a 75 foot indoor lap pool.',stars=5,
        pool_status='confirmed',pool_evidence='75 foot indoor lap pool')
    monkeypatch.setattr('availability.hotel_requirements.read_source',AsyncMock(return_value=page))
    rejected=[];result=await verify_sources([row],rejected)
    assert bool(result)==accepted
    assert bool(rejected)!=accepted


async def test_unreadable_pool_source_fails_closed_without_a_model_retry(monkeypatch):
    from availability.hotel_requirements import verify_sources
    monkeypatch.setattr('availability.hotel_requirements.read_source',AsyncMock(side_effect=TimeoutError))
    rejected=[]
    assert not await verify_sources([record(pool_evidence='An indoor swimming pool')],rejected)
    assert rejected


async def test_a_property_page_cannot_claim_its_nearby_spas_pool(monkeypatch):
    from availability.hotel_requirements import read_source,source_support
    html=b'<title>Garden Table</title><h2>On-Site Outlets</h2><p>Fitness Center</p><h2>Nearby Things To Do</h2><p>Another spa has an indoor swimming pool.</p>'
    monkeypatch.setattr('availability.media.fetch',AsyncMock(return_value=(html,URL)))
    page=await read_source(URL)
    assert not source_support({'name':'Garden Table','pool_evidence':'an indoor swimming pool'},page)
