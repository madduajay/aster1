import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

from availability.presentation import compose_response
from personal_agent.response_parts import select_additions


DRAFT='''Here are hotel options — all checked as available.

| Hotel | Why it stands out | Price |
|---|---|---|
| **Old First Hotel** | Romantic location | $3150 |
| **Actual First Hotel** | Central location | $3150 |

**Best first recommendation:** **Old First Hotel**
- Availability checked: confirmed available

**Great dining around Old First Hotel**
- Old Restaurant — near Old First Hotel.
- Old Lobby — on-property option.

If you want, I can next rank these by **most romantic**, **best location**, or **best dining access**.

**Museum area**

The gallery district answers your separate sightseeing question.'''


def groups():
    return [{'results':[{'domain':'hotels','criteria':{},'status':'completed','available':True,
        'options':[{'name':'Actual First Hotel'},{'name':'Old First Hotel'}]}],
        'response_sections':[{'kind':'hotel_dining','title':'Dining around Actual First Hotel',
        'anchor':{'name':'Actual First Hotel'},'sources':[{'url':'https://restaurant.example'}],
        'items':[{'name':'New Restaurant','placement':'nearby','source_urls':['https://restaurant.example'],
            'description':'Verified off-property venue.'}]}]}]


def test_one_canonical_hotel_list_and_one_matching_dining_anchor_without_mid_answer_upsell():
    table='| Hotel | Stay | Room |\n| --- | --- | --- |\n| Actual First Hotel | Stay | Room |\n| Old First Hotel | Stay | Room |'
    result=compose_response(DRAFT,table,groups())
    assert result.count('| Hotel |')==1
    assert result.count('Dining around Actual First Hotel')==1
    assert 'Old Restaurant' not in result and 'Old Lobby' not in result
    assert 'Best first recommendation' not in result and 'If you want' not in result
    assert 'gallery district' in result
    assert result.index('Actual First Hotel')<result.index('Old First Hotel')


async def test_semantic_selection_copies_only_requested_extra_parts():
    from personal_agent.response_parts import blocks
    draft=blocks(DRAFT);quote='The gallery district answers your separate sightseeing question.'
    selector=SimpleNamespace(ainvoke=AsyncMock(return_value={'parts':[{'block':draft.index(quote),'quote':quote}]}))
    model=SimpleNamespace(with_structured_output=lambda *a,**k:selector)
    extra,meta=await select_additions(model,DRAFT,'Hotels, nearby dining and a museum area.',groups())
    assert quote in extra and 'Old Restaurant' not in extra and '| Hotel |' not in extra
    assert meta['method']=='structural_fallback' and meta['llm_used'] is False
    selector.ainvoke.assert_not_awaited()
    assert groups()[0]['response_sections'][0]['anchor']['name']=='Actual First Hotel'


async def test_selector_cannot_invent_content_and_fallback_still_has_one_list():
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(
        return_value={'parts':[{'block':0,'quote':'Invented extra advice'}]})))
    extra,meta=await select_additions(model,DRAFT,'Hotels, dining and museums.',groups())
    result=compose_response(extra,'| Hotel | Stay | Room |',groups())
    assert meta['method']=='structural_fallback' and 'Invented' not in result
    assert result.count('| Hotel |')==1 and 'Old Restaurant' not in result
    assert 'gallery district' in result


async def test_explicitly_requested_comparison_survives_selection_without_a_second_inventory_list():
    analysis='- Actual First Hotel is quieter than Old First Hotel, which has better nightlife access.'
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(
        return_value={'parts':[{'block':0,'quote':analysis}]})))
    extra,meta=await select_additions(model,analysis,'Compare the atmosphere of the hotel choices.',groups())
    result=compose_response(extra,'| Hotel | Stay | Room |',groups(),selected=meta['method']=='selected_excerpts')
    assert analysis in result and result.count('| Hotel |')==1


async def test_selector_acceptance_cannot_restore_duplicate_tables_or_a_different_dining_anchor():
    from personal_agent.response_parts import blocks
    draft=blocks(DRAFT)
    model=SimpleNamespace(with_structured_output=lambda *a,**k:SimpleNamespace(ainvoke=AsyncMock(
        return_value={'parts':[{'block':i,'quote':text} for i,text in enumerate(draft)]})))
    extra,meta=await select_additions(model,DRAFT,'Hotels with dining around the first hotel.',groups())
    result=compose_response(extra,'| Hotel | Stay | Room |\n| Actual First Hotel | Stay | Room |',groups(),selected=True)
    assert meta['method']=='structural_fallback' and meta['llm_used'] is False
    assert result.count('| Hotel |')==1 and 'Old Restaurant' not in result and 'Old Lobby' not in result
    assert 'If you want' not in result and 'Best first recommendation' not in result
    assert 'gallery district' in result


def test_failed_hotel_check_does_not_allow_a_draft_shortlist_to_create_a_second_dining_list():
    draft='''Here’s a strong shortlist for your stay. I’d put Old First Hotel first.

| Hotel | Why it fits | Source |
|---|---|---|
| Old First Hotel | Great location | Source |

**Great dining around Old First Hotel**
- Old Restaurant — available tonight.
- Old Lobby — on-property option.'''
    data=[{'results':[{'domain':'hotels','status':'needs_input','criteria':{},'missing_fields':['check_out']}],
        'response_sections':[{'kind':'hotel_dining','title':'Dining around the first hotel','status':'error',
            'items':[],'sources':[],'message':'No first hotel was established.'}]}]
    result=compose_response(draft,'Please provide check-out date.',data,selected=True)
    assert '| Hotel |' not in result and 'Old First Hotel' not in result and 'Old Restaurant' not in result
    assert result.count('Dining around the first hotel')==1
