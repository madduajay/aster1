"""Location qualifiers are shared by interpretation and actual catalog lookups."""

import pytest
from langchain_core.messages import AIMessage

from availability.catalog_cities import cities
from availability.locations import canonical_location,region_lookup,resolve
from availability.local_catalog import LocalCatalog
from availability.local_tools import LocalTools
from model_analysis_helpers import model_prediction,install_analysis
from personal_agent.thread_ids import main_thread_id
from dining_test_helpers import agent_service
from test_agent import wait_service

PROMPT='show me some restaurants in phoenix az'


def test_every_catalog_city_accepts_its_country_and_all_us_cities_accept_both_state_forms():
    rows=cities()
    for row in rows:
        qualified=row['name']+', '+row['country']
        matches=resolve(qualified,rows,partial=False)
        assert row['name'] in {m['name'] for m in matches},qualified
        if len(matches)==1:assert canonical_location(qualified)==row['name'],qualified
        if row['country']=='United States':
            code,name=region_lookup()[(row['name'],row['country'])]
            for region in (code,name):
                qualified=row['name']+', '+region+', USA'
                assert canonical_location(qualified)==row['name'],qualified


@pytest.mark.parametrize('raw,canonical',[
 ('phoenix az','Phoenix'),('Phoenix, Arizona, U.S.A.','Phoenix'),('SEATTLE WA','Seattle'),
 ('New York, NY','New York'),('Washington D.C.','Washington'),('Portland ME','Portland Maine'),
 ('Portland Oregon','Portland'),('Toronto, ON, Canada','Toronto'),('Vancouver BC','Vancouver'),
 ('Sydney NSW','Sydney'),('Paris, France','Paris'),('Tokyo JP','Tokyo'),('London UK','London'),
 ('São Paulo, Brazil','Sao Paulo'),('San José Costa Rica','San Jose Costa Rica')])
def test_qualified_location_spans_preserve_offsets_and_resolve_without_llm(raw,canonical):
    text='show me some restaurants in '+raw
    p=model_prediction(1,text,action='dining_search_venues',topics=['Dining'],entities=[('city',raw)])
    from personal_agent.model_tasks import contract
    task=contract({'prediction':p.model_dump(),'backend':'gliner'},1)
    assert task['bounded'] and task['unresolved']==[]
    entity=task['entities'][0]
    assert text[entity['start']:entity['end']]==entity['text']
    assert canonical_location(entity['text'])==canonical


@pytest.mark.parametrize('raw',['Phoenix TX','Phoenix ZZ','London Canada','Paris Germany','Seattle Arizona','Atlantis AZ'])
def test_unknown_and_conflicting_qualifiers_are_never_discarded(raw):
    assert canonical_location(raw) is None
    assert resolve(raw,cities())==[]


def test_shared_airport_and_short_city_names_remain_ambiguous():
    assert len(resolve('DFW',cities()))>1
    assert canonical_location('DFW') is None
    assert len(resolve('Portland',cities()))==2
    assert canonical_location('Portland') is None


@pytest.fixture
def broker(tmp_path):
    subset=[r for r in cities() if r['name'] in {'Phoenix','Paris','Seattle','London'}]
    return LocalTools(tmp_path,catalog=LocalCatalog(tmp_path/'catalog.sqlite',city_rows=subset))


def test_actual_provider_normalizes_city_state_and_rejects_conflicting_country(broker):
    for raw in ('Phoenix AZ','Phoenix, AZ','Phoenix Arizona USA'):
        result=broker.catalog.call('dining_search_venues',{'location':raw,'limit':3},'any-user')
        assert result['status']=='completed' and len(result['records'])==3
        assert all(r['city']=='Phoenix' for r in result['records'])
    result=broker.catalog.call('dining_search_venues',{'location':'Phoenix TX'},'any-user')
    assert result['status']=='needs_input' and result['records']==[]
    assert broker.catalog.resolve_city('Phoenix AZ','Canada')==[]
    for tool in ('catalog_search_cities','travel_search_destinations'):
        result=broker.catalog.call(tool,{'location':'Phoenix, AZ','country':'USA'},'any-user')
        assert [r['name'] for r in result['records']]==['Phoenix']
    result=broker.catalog.call('dining_list_neighborhoods',{'location':'Phoenix, Arizona'},'any-user')
    assert result['records'] and all(r['city']=='Phoenix' for r in result['records'])
    assert broker.catalog.call('dining_list_neighborhoods',{'location':'Phoenix TX'},'any-user')['status']=='needs_input'


@pytest.mark.parametrize('mode',['auto','laya','llm'])
@pytest.mark.parametrize('user_index',[0,5,-1])
async def test_real_deepagent_graph_uses_canonical_location_and_only_current_tool_records(database,users,broker,monkeypatch,mode,user_index):
    user=users[user_index]['id'];sid=database.new_session(user)
    responses=[AIMessage(content='Must not invoke the reasoning model')]
    if mode=='llm':responses=[AIMessage(content='',tool_calls=[{'name':'dining_search_venues','args':{'location':'Phoenix','limit':5},'id':'native-lookup','type':'tool_call'}]),AIMessage(content='Lookup complete.')]
    service=agent_service(database,responses)
    analyzer,judge=await install_analysis(service,database,user,sid,lambda mid,text:model_prediction(
        mid,text,action='dining_search_venues',topics=['Dining'],entities=[('city','phoenix az')]))
    seen=[]
    async def call(runtime,uid,name,args,approval=None):
        seen.append((uid,name,args));return await broker.call(name,args,uid,approval)
    monkeypatch.setattr('availability.discovery.call_unified',call)
    try:
        result=await service.submit(user,sid,PROMPT,analysis_mode=mode);await wait_service(service,result['run_id'])
        assert database.one('SELECT status FROM runs WHERE id=?',(result['run_id'],))['status']=='completed'
        assert len(service.engine.model.seen)==(2 if mode=='llm' else 0) and len(judge.calls)==int(mode!='auto')
        assert len(seen)==1 and seen[0][0]==user and seen[0][1]=='dining_search_venues'
        assert seen[0][2]['location']=='Phoenix' and 'country' not in seen[0][2]
        state=await service.engine.graph(user,result['run_id'],{'session_id':sid}).aget_state({'configurable':{'thread_id':main_thread_id(user,sid)}})
        from personal_agent.harness_turns import materialize
        record=materialize(list(state.values['aster_turns'].values()),state.values['messages'])[-1]
        records=record['tool_calls'][0]['result']['records']
        reply=database.rows("SELECT content FROM messages WHERE session_id=? AND role='assistant' ORDER BY id",(sid,))[-1]['content']
        assert records and all(r['city']=='Phoenix' and r['name'] in reply and r['source_urls'][0] in reply for r in records)
        assert not database.one("SELECT id FROM events WHERE run_id=? AND kind='availability_pending'",(result['run_id'],))
    finally:await service.close();await service.engine.client.close()
