import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from availability.research import extract
from availability.hotel_dining import complete
from availability.contracts import Task


def candidate(name,quote,proximity='',placement='nearby',url='https://venues.example/menu'):
    return dict(name=name,evidence_quote=quote,proximity_evidence=proximity,placement=placement,
        source_urls=[url],stars=None,connections=[],route_verified=False,description='')


async def extracted(answer,rows,hotel='Harbor Hotel',placement='nearby',sources=None):
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=SimpleNamespace(output_text=json.dumps({'candidates':rows})))))
    diagnostics=[]
    result=await extract(client,'dining',answer,sources or [{'url':'https://venues.example/menu'}],
        {'_hotel_anchor':{'name':hotel},'_placement':placement},diagnostics=diagnostics)
    assert client.responses.create.await_count==1  # Local validation adds no inference.
    return result,diagnostics


@pytest.mark.parametrize('hotel',['Harbor Hotel','京都 Riverside Hotel','The Grand Lisbon'])
async def test_complete_entry_preserves_name_citation_and_separate_relationship_sentence(hotel):
    quote='1. Garden Table — 12 Market Street.'
    entry=quote+' It serves regional cooking. It is outside '+hotel+' in the surrounding neighborhood. [Menu](https://venues.example/menu)'
    row=candidate('Garden Table',quote,'It is outside '+hotel+' in the surrounding neighborhood.')
    rows,rejected=await extracted(entry,[row],hotel)
    assert len(rows)==1 and not rejected
    assert rows[0]['proximity_evidence']==entry
    assert rows[0]['supporting_evidence']==[entry]


async def test_multiline_and_multiparagraph_entry_does_not_need_one_matching_sentence():
    answer='1. Garden Table — 12 Market Street.\nSeasonal menus.\n\nIt is outside Harbor Hotel, near the main entrance. [Menu](https://venues.example/menu)'
    rows,_=await extracted(answer,[candidate('Garden Table','Garden Table','A malformed model excerpt')])
    assert len(rows)==1
    assert rows[0]['proximity_evidence']==answer
    assert 'malformed' not in rows[0]['proximity_evidence']


async def test_repeated_venue_name_does_not_split_its_own_supporting_paragraphs():
    answer=('Garden Table is outside Harbor Hotel.\n\n'
        'Garden Table serves seasonal regional dishes. [Menu](https://venues.example/menu)')
    rows,_=await extracted(answer,[candidate('Garden Table','Garden Table','Incomplete excerpt')])
    assert len(rows)==1 and rows[0]['proximity_evidence']==answer


async def test_named_hotel_intro_resolves_explicit_reference_within_the_restaurant_entry():
    intro='Dining around Harbor Hotel, at the waterfront. [Hotel](https://hotel.example/location)'
    entry='1. Garden Table — 12 Market Street. Its waterfront location is consistent with the hotel’s neighborhood anchor. [Menu](https://venues.example/menu)'
    rows,_=await extracted(intro+'\n\n'+entry,[candidate('Garden Table','Garden Table',intro)],sources=[
        {'url':'https://hotel.example/location'},{'url':'https://venues.example/menu'}])
    assert len(rows)==1
    assert rows[0]['supporting_evidence']==[intro,entry]


@pytest.mark.parametrize('entry',[
    'Garden Table is a popular restaurant in this city.',
    'Garden Table is near Different Hotel.',
    'Garden Table is near Different Hotel. Harbor Hotel is in another city.',
    'Garden Table is near Different Hotel; Harbor Hotel is in another city.',
    'Garden Table is not near Harbor Hotel.',
    'Garden Table is far from Harbor Hotel.',
    'Garden Table: proximity to Harbor Hotel is unknown.',
    'Garden Table is outside Harbor Hotel, but we could not verify its location.',
])
async def test_generic_city_wrong_hotel_and_unverified_proximity_remain_rejected(entry):
    intro='Dining around Harbor Hotel. [Hotel](https://hotel.example/location)'
    rows,rejected=await extracted(intro+'\n\n'+entry,[candidate('Garden Table','Garden Table',intro)])
    assert not rows and len(rejected)==1


async def test_cannot_borrow_another_restaurants_proximity_or_citation():
    answer=('1. Garden Table is a restaurant in this city. [Menu](https://venues.example/menu)\n'
        '2. Other Restaurant is outside Harbor Hotel. [Menu](https://other.example/menu)')
    rows,rejected=await extracted(answer,[candidate('Garden Table','Garden Table','Other Restaurant is outside Harbor Hotel.'),
        candidate('Other Restaurant','Other Restaurant','Other Restaurant is outside Harbor Hotel.',url='https://other.example/menu')],
        sources=[{'url':'https://venues.example/menu'},{'url':'https://other.example/menu'}])
    assert [r['name'] for r in rows]==['Other Restaurant']
    assert rejected[0]['name']=='Garden Table'


@pytest.mark.parametrize('url',['https://invented.example/menu','https://other.example/menu'])
async def test_returned_source_membership_and_candidate_specific_citation_are_required(url):
    answer='Garden Table is near Harbor Hotel. [Menu](https://venues.example/menu)'
    rows,rejected=await extracted(answer,[candidate('Garden Table',answer,answer,url=url)],sources=[
        {'url':'https://venues.example/menu'},{'url':'https://other.example/menu'}])
    assert not rows and rejected


@pytest.mark.parametrize('claimed,requested,sentence,accepted',[
    ('nearby','nearby','Garden Table is inside Harbor Hotel.',False),
    ('onsite','nearby','Garden Table is inside Harbor Hotel.',False),
    ('onsite','onsite','Garden Table is inside Harbor Hotel.',True),
    ('onsite','onsite','Garden Table is outside Harbor Hotel.',False),
    ('nearby','nearby','Garden Table is located in the harbor neighborhood near Harbor Hotel.',True),
    ('nearby','nearby','Garden Table is within the surrounding neighborhood of Harbor Hotel.',True),
    ('nearby','nearby','Garden Table is an off-property restaurant near Harbor Hotel.',True),
])
async def test_placement_must_be_supported_and_match_the_request(claimed,requested,sentence,accepted):
    rows,_=await extracted(sentence,[candidate('Garden Table',sentence,sentence,placement=claimed)],placement=requested)
    assert bool(rows)==accepted


async def test_ambiguous_combined_entry_does_not_transfer_support_between_venues():
    answer='Garden Table is in the city; Other Restaurant is near Harbor Hotel.'
    rows,_=await extracted(answer,[candidate('Garden Table','Garden Table',answer),candidate('Other Restaurant','Other Restaurant',answer)])
    assert not rows


@pytest.mark.parametrize('user,hotel',[('user-a','Harbor Hotel'),('user-b','Grand Kyoto')])
async def test_full_search_to_dining_section_preserves_repaired_evidence_for_any_owner(tmp_path,user,hotel):
    intro='Restaurants around '+hotel+'. [Hotel](https://hotel.example/location)'
    entries=[name+' is outside '+hotel+'. [Menu](https://venues.example/menu)' for name in ('Garden Table','Market Kitchen')]
    answer=intro+'\n\n'+'\n\n'.join(str(i+1)+'. '+entry for i,entry in enumerate(entries))
    rows=[candidate(name,name,intro) for name in ('Garden Table','Market Kitchen')]
    direct=[{**{k:v for k,v in row.items() if k not in {'stars','connections','route_verified','evidence_quote','proximity_evidence'}},
        'description':entry} for row,entry in zip(rows,entries)]
    web=SimpleNamespace(output_text=json.dumps({'candidates':direct}),output=[SimpleNamespace(type='message',content=[SimpleNamespace(annotations=[
        SimpleNamespace(type='url_citation',url=url,title='Source') for url in ('https://hotel.example/location','https://venues.example/menu')])])])
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(return_value=web)))
    task=Task(request_id='evidence-test',user_id=user,session_id='session',source_message_id=1,
        queries=[{'domain':'dining','criteria':{'location':'Harbor'},'research_only':True}],
        related_hotel={'request':{'placement':'nearby','source':{'message_id':1,'quote':'Dining near the hotel'}},'anchor':{'name':hotel,'destination':'Harbor'}})
    result={'results':[]}
    await complete(client,task,result)
    section=result['response_sections'][0]
    assert section['status']=='completed'
    assert [x['name'] for x in section['items']]==['Garden Table','Market Kitchen']
    assert section['candidate_validation']=={'policy':'hotel-venue-entry-v1','accepted':2,'rejected':[]}
    assert section['items'][0]['supporting_evidence']
    assert client.responses.create.await_count==1
