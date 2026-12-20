"""Real extraction orchestration with deterministic local/LLM providers."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from availability.analysis_policy import mode_context
from availability.contracts import Task
from availability.extraction import context,task_entities
from availability.research import extract
from availability.security import Security
from availability.store import Store
from personal_agent import config
from personal_agent.app import create_app
from personal_agent.local_entities import extract as local_extract
from personal_agent.local_entities import labels


def entity(text,value,kind,score=.97):
    start=text.index(value)
    return {'type':kind,'text':value,'start':start,'end':start+len(value),'confidence':score}


def client_for(output):
    return SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(
        return_value=SimpleNamespace(output_text=json.dumps(output)))))


@pytest.fixture
def extraction_state():
    state={'extractions':[]};token=context.set(state);mode=mode_context.set('auto')
    try:yield state
    finally:context.reset(token);mode_context.reset(mode)


@pytest.mark.parametrize('domain,kind,name',[('dining','restaurant','Garden Table'),('hotels','hotel','Harbor Hotel')])
async def test_confident_candidate_name_is_fixed_and_remaining_fields_are_repaired(domain,kind,name,monkeypatch,extraction_state):
    answer=name+' is in Dublin.';url='https://venues.example/details'
    local=AsyncMock(return_value={'used':True,'model':'gliner','entities':[entity(answer,name,kind)]})
    monkeypatch.setattr('availability.extraction.local_entities',local)
    fields={'evidence_quote':answer,'source_urls':[url],'stars':None,'connections':[],
        'route_verified':False,'description':'In Dublin.'}
    client=client_for({'candidates':[],'resolved_names':[{'local_index':0,'eligible':True,'exclusion_reason':'',**fields}]})
    result=await extract(client,domain,answer,[{'url':url}],{'location':'Dublin'})
    assert result[0]['name']==name
    args=client.responses.create.call_args.kwargs;schema=args['text']['format']['schema']
    assert 'name' not in schema['properties']['resolved_names']['items']['properties']
    assert json.loads(args['input'])['locked_names'][0]['text']==name
    audit=extraction_state['extractions'][0]
    assert audit['backend']=='hybrid' and audit['gliner_used']
    assert audit['field_sources'][name]['name']['backend']=='gliner'
    assert audit['field_sources'][name]['source_urls']['backend']=='llm'


async def test_uncertain_name_goes_to_llm_and_bad_citation_is_still_rejected(monkeypatch,extraction_state):
    answer='Garden Table is in Dublin.'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={
        'used':True,'entities':[entity(answer,'Garden Table','restaurant',.4)]}))
    client=client_for({'candidates':[{'name':'Garden Table','evidence_quote':answer,
        'source_urls':['https://invented.example/'],'stars':None,'connections':[],
        'route_verified':False,'description':''}]})
    result=await extract(client,'dining',answer,[{'url':'https://real.example/'}],{'location':'Dublin'})
    assert not result
    audit=extraction_state['extractions'][0]
    assert not audit['retained_names'] and audit['uncertain_entities'][0]['confidence']==.4
    assert audit['field_sources']['Garden Table']['name']['backend']=='llm'


@pytest.mark.parametrize('domain',['dining','hotels','flights'])
async def test_llm_only_never_calls_the_local_extractor(domain,monkeypatch,extraction_state):
    local=AsyncMock(side_effect=AssertionError('GLiNER must not be called'))
    monkeypatch.setattr('availability.extraction.local_entities',local)
    token=mode_context.set('llm')
    try:
        await extract(client_for({'candidates':[]}),domain,'No confirmed candidates.',[],{'location':'Dublin'})
        task=Task(request_id='forced-llm',user_id='u',session_id='s',source_message_id=1,
            prompt='Please research Dublin.',queries=[{'domain':domain,'criteria':{},'research_only':True}])
        await task_entities(client_for({k:[] for k in labels(domain,'task')}),task,domain)
    finally:mode_context.reset(token)
    local.assert_not_awaited()
    assert all(not r['gliner_used'] and r['fallback_reason']=='forced_llm' for r in extraction_state['extractions'])


@pytest.mark.parametrize('domain',['dining','hotels'])
async def test_task_repair_only_requests_uncertain_types_and_preserves_confident_city(domain,monkeypatch,extraction_state):
    text='Find options in Phoenix tomorrow for 4 people.'
    local=[entity(text,'Phoenix','city'),entity(text,'tomorrow','date',.4)]
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={'used':True,'entities':local}))
    task=Task(request_id='task-extraction',user_id='u',session_id='s',source_message_id=1,
        prompt=text,queries=[{'domain':domain,'criteria':{},'research_only':True}])
    patch={kind:[] for kind in labels(domain,'task') if kind!='city'}
    patch['date']=[{k:v for k,v in entity(text,'tomorrow','date',.91).items() if k!='type'}]
    client=client_for(patch);result=await task_entities(client,task,domain)
    schema=client.responses.create.call_args.kwargs['text']['format']['schema']
    assert 'city' not in schema['properties'] and 'date' in schema['properties']
    assert next(e for e in result['entities'] if e['type']=='city')['backend']=='gliner'
    assert next(e for e in result['entities'] if e['type']=='date')['backend']=='llm'
    assert result['field_sources']['city']['backend']=='gliner'
    assert result['field_sources']['date']['backend']=='llm'
    assert not task.queries[0].criteria  # Supplemental spans cannot invent booking parameters.


async def test_failed_repair_retains_local_fields_without_claiming_missing_fields_resolved(monkeypatch,extraction_state):
    text='Find dining in Phoenix.'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={
        'used':True,'entities':[entity(text,'Phoenix','city')]}))
    task=Task(request_id='task-fallback',user_id='u',session_id='s',source_message_id=1,
        prompt=text,queries=[{'domain':'dining','criteria':{},'research_only':True}])
    client=client_for({});result=await task_entities(client,task,'dining')
    assert result['entities'][0]['text']=='Phoenix' and result['error']
    assert result['field_sources']['date']['status']=='additions_pending'


async def test_high_scores_still_require_semantic_review_for_diet_and_negation(monkeypatch,extraction_state):
    from availability.extraction import select
    text='Find vegetarian restaurants, not in Phoenix.'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={
        'used':True,'entities':[entity(text,'vegetarian','cuisine'),entity(text,'Phoenix','city')]}))
    result=await select(text,'dining','task')
    assert not result['locked_entities'] and len(result['uncertain_entities'])==2


async def test_gliner_cannot_bypass_hotel_proximity_validation(monkeypatch,extraction_state):
    answer='Garden Table is near Different Hotel.';url='https://venues.example/details'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={
        'used':True,'entities':[entity(answer,'Garden Table','restaurant')]}))
    client=client_for({'candidates':[],'resolved_names':[{'local_index':0,'eligible':True,'exclusion_reason':'',
        'evidence_quote':answer,'source_urls':[url],'stars':None,'connections':[],
        'route_verified':False,'description':'','placement':'nearby','proximity_evidence':answer}]})
    result=await extract(client,'dining',answer,[{'url':url}],{'_hotel_anchor':{'name':'Harbor Hotel'},'_placement':'nearby'})
    assert not result
    assert not extraction_state['extractions'][0]['entities'][0]['accepted']


async def test_missing_index_cannot_silently_discard_a_retained_name(monkeypatch,extraction_state):
    answer='Garden Table is in Dublin.'
    monkeypatch.setattr('availability.extraction.local_entities',AsyncMock(return_value={
        'used':True,'entities':[entity(answer,'Garden Table','restaurant')]}))
    with pytest.raises(ValueError,match='bounded retry'):
        await extract(client_for({'candidates':[],'resolved_names':[]}),
            'dining',answer,[{'url':'https://venues.example/'}],{'location':'Dublin'})


def test_duplicate_addition_cannot_overwrite_the_retained_name_fields():
    from availability.extraction import merge_candidates
    row={'domain':'dining','retained_names':[{'text':'Garden Table','confidence':.99}],
        'locked_entities':[]}
    merged=merge_candidates(row,{'resolved_names':[{'local_index':0,'eligible':True,'exclusion_reason':'',
        'description':'Supported description'}],'candidates':[{'name':'Garden Table','description':'Duplicate content'}]})
    assert merged['candidates']==[{'name':'Garden Table','description':'Supported description'}]
    assert row['field_sources']['Garden Table']['name']['backend']=='gliner'
    assert row['discarded_duplicate_additions']==['Garden Table']


async def test_unavailable_local_model_falls_back_and_busy_worker_is_not_queued(monkeypatch):
    analyzer=SimpleNamespace(model=None,revision=None)
    result=await local_extract(analyzer,'Phoenix','dining','task')
    assert not result['used'] and result['reason']=='model_unavailable'
    running=asyncio.get_running_loop().create_future()
    analyzer.model=object();analyzer.inflight=running
    result=await local_extract(analyzer,'Phoenix','dining','task')
    assert result['reason']=='local_model_busy' and not result['used']
    running.cancel()


def test_internal_extraction_requires_owned_auto_task_and_scoped_domain(database,users,monkeypatch):
    uid,other=users[0]['id'],users[1]['id'];store=Store(config.RUNTIME/'availability.sqlite')
    task=Task(request_id='endpoint-task',user_id=uid,session_id=database.new_session(uid),source_message_id=1,
        prompt='Find dining in Phoenix.',analysis_mode='auto',queries=[{'domain':'dining','criteria':{},'research_only':True}])
    store.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?,?)',
        (task.request_id,uid,task.session_id,'dining',task.model_dump_json(),'{}',0))
    infer=AsyncMock(return_value={'used':True,'entities':[]})
    monkeypatch.setattr('personal_agent.local_entities.extract',infer)
    service=SimpleNamespace(analyzer=object())
    body={'request_id':task.request_id,'role':'dining','domain':'dining','stage':'task','text':task.prompt}
    headers=Security(config.RUNTIME).headers(uid)
    with TestClient(create_app(database,service),base_url=config.ORIGIN) as client:
        assert client.post('/api/internal/nlu/entities',json=body).status_code==403
        assert client.post('/api/internal/nlu/entities',json=body,headers=Security(config.RUNTIME).headers(other)).status_code==403
        assert client.post('/api/internal/nlu/entities',json={**body,'domain':'hotels'},headers=headers).status_code==403
        assert client.post('/api/internal/nlu/entities',json={**body,'text':'Different text'},headers=headers).status_code==403
        assert client.post('/api/internal/nlu/entities',json=body,headers=headers).status_code==200
        store.execute('UPDATE tasks SET envelope=? WHERE id=?',
            (task.model_copy(update={'analysis_mode':'llm'}).model_dump_json(),task.request_id))
        assert client.post('/api/internal/nlu/entities',json=body,headers=headers).status_code==403
    assert infer.await_count==1


@pytest.mark.parametrize('mode',['auto','llm'])
@pytest.mark.parametrize('domain,role,kind,name',[('dining','dining','restaurant','Garden Table'),('hotels','travel','hotel','Harbor Hotel')])
@pytest.mark.parametrize('complete_brief',[False,True])
async def test_complete_specialist_execution_saves_actual_extraction_sources(tmp_path,monkeypatch,mode,domain,role,kind,name,complete_brief):
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver
    from availability.subagent import Agent
    from test_agent import ScriptedModel
    answer=name+' is in Phoenix.';url='https://venues.example/details'
    async def local(text,domain,stage):
        return {'used':True,'entities':[entity(text,'Phoenix','city') if stage=='task' else entity(text,name,kind)]}
    local=AsyncMock(side_effect=local)
    monkeypatch.setattr('availability.extraction.local_entities',local)
    async def provider(**kwargs):
        if kwargs.get('tools'):
            row={'name':name,'description':answer+' In Phoenix. [Source]('+url+')','source_urls':[url]}
            if domain=='hotels':row['stars']=None
            return SimpleNamespace(output_text=json.dumps({'candidates':[row]}),output=[SimpleNamespace(type='message',content=[
                SimpleNamespace(annotations=[SimpleNamespace(type='url_citation',url=url,title=name)])])])
        spec=kwargs['text']['format']
        if spec['name']=='specialist_task_entities':
            return SimpleNamespace(output_text=json.dumps({k:[] for k in spec['schema']['properties']}))
        candidate={'name':name,'evidence_quote':answer,'source_urls':[url],'stars':None,
            'connections':[],'route_verified':False,'description':'In Phoenix.'}
        data={'candidates':[candidate]}
        if mode=='auto':
            data={'candidates':[],'resolved_names':[{
                **{k:v for k,v in candidate.items() if k!='name'},'local_index':0,'eligible':True,'exclusion_reason':''}]}
        return SimpleNamespace(output_text=json.dumps(data))
    client=SimpleNamespace(responses=SimpleNamespace(create=AsyncMock(side_effect=provider)))
    task=Task(request_id='extraction-integration',user_id='fixture',session_id='chat',source_message_id=1,
        analysis_mode=mode,prompt='Find suitable options in Phoenix.',
        queries=[{'domain':domain,'criteria':{'location':'Phoenix'} if domain=='dining' else {'destination':'Phoenix'},'research_only':True}])
    if complete_brief:
        task.task_brief={'method':'conversation_model','unknown_fields':[],'validation_errors':[],
            'field_evidence':[{'query_index':0,'field':'location' if domain=='dining' else 'destination','source_message_ids':[1]}]}
    model=ScriptedModel(responses=[AIMessage(content='',tool_calls=[{
        'name':'web_search','args':{'query_index':0},'id':'research','type':'tool_call'}]),AIMessage(content='Done')])
    agent=Agent(role,tmp_path,model,InMemorySaver(),research_client=client)
    result=await agent.query(task)
    assert result['results'][0]['status']=='researched'
    assert [e['stage'] for e in result['extraction_analysis']]==['task','research_records']
    assert result['analysis_policy']['gliner_used']==(mode=='auto' and not complete_brief)
    assert result['memory_trace']['extraction_analysis']==result['extraction_analysis']
    saved=json.loads(agent.store.one('SELECT result FROM tasks')['result'])
    assert saved['extraction_analysis'][1]['field_sources'][name]['name']['backend']=='research_llm'
    assert local.await_count==(1 if mode=='auto' and not complete_brief else 0)
    assert bool(saved['extraction_analysis'][0].get('extraction_skipped'))==complete_brief
    assert saved['extraction_analysis'][1]['post_research_extraction_calls']==0
