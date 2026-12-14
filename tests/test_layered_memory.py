import json
import struct
import time
from datetime import datetime,timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage

from personal_agent import config
from personal_agent.db import Database
from personal_agent.layered_memory import MemoryStore,NoteProposal,digest
from personal_agent.dreaming_agents import DreamingAgent,MemoryService,Grounding,ProfileSynthesis,ProfileGrounding
from test_agent import ScriptedModel


def fact(db,user,text='I prefer Marriott hotels',key='preference.hotel_brand'):
    sid=db.new_session(user);mid=db.message(user,sid,'user',text)
    fid,_=db.put_fact(user,text,mid,key,evidence=text)
    return sid,mid,fid


def complete_fixture_extraction(db,user):
    """Profile-only fixtures already supplied validated L1; establish D1 coverage."""
    store=MemoryStore(db);store.sync_facts(user)
    index=0
    while episodes:=store.episodes(user):
        job='fixture-extraction-'+user+'-'+str(index);index+=1
        store.snapshot(user,'D1',job,episode_ids=[e['id'] for e in episodes])
        for event in episodes:
            ids=[n['id'] for n in db.rows('SELECT id FROM memory_l1 WHERE user_id=? AND source_message=?',(user,event['source_id']))]
            store.review_episode(user,job,event['id'],ids,category='fixture',reason='Validated extraction provided by this profile fixture.')
        db.execute("UPDATE memory_dream_runs SET state='completed',completed=? WHERE id=?",(time.time(),job))


def note(mid,**extra):
    return {'text':'User prefers Marriott hotels','source_message':mid,'evidence':'I prefer Marriott hotels',
        'kind':'preference','memory_key':'preference.hotel_brand','durable':True,'confidence':0.99,
        'subject':'user','sensitivity':'ordinary',
        'durability_reason':'An explicit enduring hotel brand preference.',**extra}


def edge(note_ids):
    return {'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers',
        'object':{'entity_type':'HotelBrand','label':'Marriott'},'note_ids':note_ids,'confidence':0.99}


def test_outbox_captures_direct_inserts_and_redacts_secrets(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.execute("INSERT INTO messages(session_id,role,content,created) VALUES(?,'user','my password is do-not-copy',?)",(sid,time.time()))
    store=MemoryStore(database);store.drain();store.drain()
    rows=store.episodes(user)
    assert len(rows)==1 and rows[0]['source_id']==mid
    assert 'do-not-copy' not in rows[0]['payload'] and 'private detail omitted' in rows[0]['payload']


def test_migration_preserves_facts_and_does_not_reextract_historical_messages(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    database.execute('DELETE FROM memory_migrations');database.execute('DELETE FROM memory_outbox')
    MemoryStore.migrate(database)
    store=MemoryStore(Database(database.path))
    assert store.episodes(user)==[]
    assert store.notes(user)[0]['source_fact']==fid
    assert database.one('SELECT content FROM messages WHERE id=?',(mid,))['content']=='I prefer Marriott hotels'
    assert len(database.rows('SELECT * FROM ontology_versions'))==1


def test_layered_memory_is_shared_with_agents_but_isolated_by_user_and_session(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    store=MemoryStore(database)
    assert store.retrieve(user,'Marriott',sid)['notes'][0]['id']=='fact:'+str(fid)
    assert store.retrieve(users[1]['id'],'Marriott')['notes']==[]
    with pytest.raises(LookupError):store.retrieve(users[1]['id'],'Marriott',sid)
    store.snapshot(user,'D1','session-note')
    store.save_note(user,'session-note',note(mid,durable=False,kind='plan'))
    assert any(n['session_id']==sid for n in store.retrieve(user,'Marriott',sid)['notes'])
    assert all(n['session_id'] is None for n in store.retrieve(user,'Marriott',database.new_session(user))['notes'])


def test_notes_reject_foreign_sources_and_temporary_preferences(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','Find Marriott hotels for tonight')
    store=MemoryStore(database);store.snapshot(user,'D1','bad-note')
    with pytest.raises(ValueError):store.save_note(user,'bad-note',note(mid,evidence='Marriott hotels'))
    other=database.new_session(users[1]['id']);foreign=database.message(users[1]['id'],other,'user','I prefer Marriott hotels')
    with pytest.raises(ValueError):store.enqueue(user,sid,'dining',note(foreign))


def test_forgetting_removes_embeddings_graph_profile_and_cannot_resurrect(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    store=MemoryStore(database);store.snapshot(user,'D2','build-graph')
    nid='fact:'+str(fid)
    store.save_edge(user,'build-graph',edge([nid]))
    store.save_profile(user,'build-graph','Prefers Marriott hotels',[nid])
    database.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,?,?,?)',(nid,user,config.MEMORY_EMBEDDING_MODEL,2,digest('I prefer Marriott hotels'),struct.pack('<ff',1,0)))
    assert store.retrieve(user,'Marriott')['graph'] and store.retrieve(user)['profile']
    database.forget(user,str(fid))
    result=store.retrieve(user,'Marriott')
    assert result['notes']==[] and result['graph']==[] and result['profile']==''
    for table in ('memory_l1_embeddings','memory_l2_entities','memory_l2_edges'):
        assert not database.rows('SELECT * FROM '+table+' WHERE user_id=?',(user,))
    with pytest.raises(ValueError):store.save_profile(user,'build-graph','Prefers Marriott hotels',[nid])


def test_concurrent_correction_or_new_message_invalidates_dream_writes(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    store=MemoryStore(database);store.snapshot(user,'D2','stale')
    database.message(user,sid,'user','Actually I prefer Hilton hotels')
    with pytest.raises(ValueError):store.save_edge(user,'stale',edge(['fact:'+str(fid)]))


def test_ontology_accepts_versioned_additions_and_rejects_overwrites(database,users):
    user=users[0]['id'];_,_,first=fact(database,user)
    _,_,second=fact(database,user,'I prefer quiet airport lounges','preference.lounges')
    store=MemoryStore(database);store.snapshot(user,'D2','ontology-job')
    proposal={'entity_types':{'Lounge':'An airport lounge facility.'},
        'relationships':{'visits':{'subjects':['Person'],'objects':['Lounge']}},
        'properties':{'Lounge':{'opening_hours':'string'}},'note_ids':['fact:'+str(first),'fact:'+str(second)]}
    assert store.evolve(user,'ontology-job',proposal)['status']=='accepted'
    schema=store.ontology();assert schema['version']==2 and 'Lounge' in schema['entities']
    assert json.loads(database.one('SELECT schema_json FROM ontology_versions WHERE id=1')['schema_json'])['entities'].get('Lounge') is None
    with pytest.raises(ValueError):store.evolve(user,'ontology-job',{**proposal,'entity_types':{'Hotel':'Overwriting a built-in type.'}})
    with pytest.raises(ValueError):store.evolve(user,'ontology-job',{**proposal,'note_ids':['foreign','fact:'+str(first)]})


def test_exact_semantic_retrieval_is_user_filtered(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    _,_,other=fact(database,user,'My favorite color is blue','preference.color')
    store=MemoryStore(database);store.sync_facts(user)
    for identity,text,vector in [(fid,'I prefer Marriott hotels',[1,0]),(other,'My favorite color is blue',[0,1])]:
        database.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,?,?,?)',('fact:'+str(identity),user,config.MEMORY_EMBEDDING_MODEL,2,digest(text),struct.pack('<ff',*vector)))
    assert store.retrieve(user,'',limit=1,vector=[1,0])['notes'][0]['source_message']==mid
    assert store.retrieve(users[1]['id'],'',vector=[1,0])['notes']==[]


class DreamModel(ScriptedModel):
    def with_structured_output(self,*args,**kwargs):
        return SimpleNamespace(ainvoke=AsyncMock(return_value=Grounding(supported=True,reason='Supported by exact evidence')))


def call(name,args,ident):return AIMessage(content='',tool_calls=[{'name':name,'args':args,'id':ident,'type':'tool_call'}])


async def test_d1_is_a_restricted_checkpointed_tool_calling_agent_and_retries_are_idempotent(database,users,tmp_path):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer Marriott hotels')
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),call('propose_note',{'note':note(mid,source_episode=1)},'note'),
        call('propose_relationship',{'edge':edge(['fact:1'])},'edge'),call('read_memory_batch',{},'consolidation'),call('propose_profile',{'summary':'User prefers Marriott hotels','note_ids':['fact:1']},'profile'),call('finish_dream',{},'finish'),AIMessage(content='Done')])
    embedding=AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(index=0,embedding=[1.0]+[0.0]*511)]))
    agent=DreamingAgent(database,model,SimpleNamespace(embeddings=SimpleNamespace(create=embedding)))
    result=await agent.run(user,'D1','d1-test')
    assert result['status']=='completed'
    assert agent.store.retrieve(user,'Marriott')['graph'][0]['object']=='Marriott'
    assert database.one('SELECT note_id FROM memory_l1_embeddings WHERE user_id=?',(user,))
    assert (tmp_path/'d1-checkpoints.sqlite').exists()
    assert not {'browser_task','task','write_file','execute','web_search'}&set(model.offered)
    assert (await agent.run(user,'D1','d1-test'))['status']=='already_completed'
    # One note embedding plus a semantic query for the new context publication.
    assert embedding.await_count==2


async def test_d2_agent_curates_profile_and_uses_ontology_tools(database,users,tmp_path):
    user=users[0]['id'];_,_,fid=fact(database,user)
    complete_fixture_extraction(database,user)
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),call('propose_relationship',{'edge':edge(['fact:'+str(fid)])},'edge'),call('propose_profile',{'summary':'Prefers Marriott hotels','note_ids':['fact:'+str(fid)]},'profile'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    agent=DreamingAgent(database,model)
    assert (await agent.run(user,'D2','d2-test'))['status']=='completed'
    assert agent.store.retrieve(user)['profile']=='Prefers Marriott hotels'
    assert (tmp_path/'d2-checkpoints.sqlite').exists()


def test_dreaming_due_uses_idle_time_timezone_and_daily_run_identity(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    service=MemoryService(database,None)
    now=datetime(2027,1,2,9,0,tzinfo=timezone.utc).timestamp() # 2 AM Phoenix
    database.execute('UPDATE messages SET created=? WHERE id=?',(now-1801,mid))
    jobs=service.due(now)
    assert {j['stage'] for j in jobs}=={'D1'} # Deep dreaming follows completed light dreaming.
    database.execute('UPDATE messages SET created=? WHERE id=?',(now-30,mid))
    assert service.due(now)[0]['stage']=='D1' # Active chats no longer postpone learning.
    database.execute('UPDATE messages SET created=? WHERE id=?',(now-1801,mid))
    database.execute('UPDATE memory_user_settings SET enabled=0 WHERE user_id=?',(user,))
    assert service.due(now)==[]


def test_forget_all_does_not_reextract_previously_captured_notes(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer Marriott hotels')
    store=MemoryStore(database);store.snapshot(user,'D1','session-only')
    store.save_note(user,'session-only',note(mid,durable=False))
    database.forget(user,'all')
    assert store.notes(user,sid)==[] and store.episodes(user)==[]


def test_forgetting_layered_evidence_invalidates_dependent_responses_and_summaries(database,users):
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    store=MemoryStore(database);store.sync_facts(user)
    response=database.message(user,sid,'assistant','I recommend Marriott based on your preference.')
    store.record_response(user,response,['fact:'+str(fid)])
    database.execute("UPDATE sessions SET summary='Marriott preference',covered=? WHERE id=?",(response,sid))
    database.forget(user,str(fid))
    assert database.one('SELECT message_id FROM context_exclusions WHERE message_id=?',(response,))
    assert database.owned_session(user,sid)['summary']==''


def test_operational_events_create_only_scoped_notes_and_keep_trace_provenance(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','Check Marriott in Phoenix')
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('event-run',?,?,'completed',?)",(user,sid,time.time()))
    database.event('event-run','request_message',{'message_id':mid})
    event=database.event('event-run','availability_result',{'results':[{'domain':'hotels','criteria':{'hotel':'Marriott','destination':'Phoenix'},'status':'completed','available':True}]})
    store=MemoryStore(database);batch=store.snapshot(user,'D1','event-job')
    episode=next(e for e in batch['episodes'] if e['kind']=='event')
    nid=store.save_note(user,'event-job',note(mid,text='Marriott hotel availability was checked in Phoenix.',evidence='Marriott',
        source_episode=episode['id'],kind='event',durable=False,memory_key='event.hotel_check'))
    stored=database.one('SELECT * FROM memory_l1 WHERE id=?',(nid,))
    assert stored['source_event']==event and stored['session_id']==sid
    assert store.retrieve(user,'Marriott',sid)['notes']
    assert store.retrieve(user,'Marriott')['notes']==[]
    with pytest.raises(ValueError):store.save_note(user,'event-job',note(mid,source_episode=episode['id'],kind='event',durable=True))


async def test_d2_agent_can_evolve_ontology_and_use_the_new_type(database,users):
    user=users[0]['id'];_,_,first=fact(database,user)
    _,_,second=fact(database,user,'I prefer quiet airport lounges','preference.lounges')
    complete_fixture_extraction(database,user)
    ids=['fact:'+str(first),'fact:'+str(second)]
    change={'entity_types':{'Lounge':'An airport lounge facility.'},'relationships':{'prefers_lounge':{'subjects':['Person'],'objects':['Lounge']}},'note_ids':ids}
    assertion={'subject':{'entity_type':'Person','label':'User'},'relationship':'prefers_lounge',
        'object':{'entity_type':'Lounge','label':'airport lounges'},'note_ids':[ids[1]],'confidence':0.99}
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),call('propose_ontology',{'change':change},'ontology'),
        call('propose_relationship',{'edge':assertion},'graph'),call('propose_relationship',{'edge':edge([ids[0]])},'brand'),
        call('propose_profile',{'summary':'Prefers Marriott hotels and quiet airport lounges','note_ids':ids},'profile'),call('finish_dream',{},'finish'),AIMessage(content='Done')])
    agent=DreamingAgent(database,model)
    assert (await agent.run(user,'D2','evolving-d2'))['status']=='completed'
    assert model.choices[1]=='required'  # Ontology evolution must remain reachable before graph review.
    assert 'Lounge' in agent.store.ontology()['entities']
    assert agent.store.retrieve(user,'lounges')['graph'][0]['relationship']=='prefers_lounge'


def test_entity_inheritance_and_properties_follow_versioned_schema(database,users):
    user=users[0]['id'];_,_,first=fact(database,user,'I prefer Marriott hotels rated 4','preference.hotel_brand')
    _,_,second=fact(database,user,'I prefer boutique hotels','preference.hotel_style')
    ids=['fact:'+str(first),'fact:'+str(second)];store=MemoryStore(database);store.snapshot(user,'D2','hierarchy')
    store.evolve(user,'hierarchy',{'entity_types':{'BoutiqueHotel':'A small boutique hotel property.'},
        'parents':{'BoutiqueHotel':'Hotel'},'properties':{'Hotel':{'rating':'number'}},'note_ids':ids})
    assertion=edge([ids[0]])
    assertion['object']={'entity_type':'BoutiqueHotel','label':'Marriott','properties':{'rating':4}}
    assert store.save_edge(user,'hierarchy',assertion)
    assertion['object']['properties']['rating']='4'
    with pytest.raises(ValueError):store.save_edge(user,'hierarchy',assertion)


def test_exhausted_light_dream_preserves_daily_d1_dependency(database,users):
    user=users[0]['id'];_,mid,_=fact(database,user)
    service=MemoryService(database,None);now=time.time()
    job=service.due(now)[0];service.store.snapshot(user,'D1',job['job_id'])
    database.execute("UPDATE memory_dream_runs SET state='failed',attempts=3,completed=?",(now-1000,))
    assert not any(j['stage']=='D2' for j in service.due(now))


def test_manual_dream_runs_alone_even_when_automatic_dreaming_is_disabled(database,users):
    user=users[0]['id'];fact(database,user)
    service=MemoryService(database,None);service.due()
    database.execute('UPDATE memory_user_settings SET enabled=0 WHERE user_id=?',(user,))
    database.execute("INSERT INTO background_jobs(id,kind,user_id,payload,next_at,updated) VALUES('manual-dream','memory_manual_d2',?,'{}',0,0)",(user,))
    jobs=service.due()
    assert jobs[0]['user_id']==user and jobs[0]['stage']=='D1' # Explicit consolidation first catches up L0.


def test_tool_memory_reads_track_response_lineage(database,users):
    user=users[0]['id'];sid,_,fid=fact(database,user)
    store=MemoryStore(database)
    database.execute("INSERT INTO runs(id,user_id,session_id,status,created) VALUES('memory-read',?,?,'running',?)",(user,sid,time.time()))
    result=store.retrieve(user,'Marriott',sid)
    store.track_retrieval(user,sid,result,'memory-read')
    row=database.one("SELECT payload FROM events WHERE run_id='memory-read' AND kind='memory_retrieved'")
    assert json.loads(row['payload'])['note_ids']==['fact:'+str(fid)]
    store.track_retrieval(users[1]['id'],sid,result,'memory-read')
    assert len(database.rows("SELECT id FROM events WHERE kind='memory_retrieved'"))==1


def test_forgotten_candidate_notes_are_not_shown_to_dreaming(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','I prefer Marriott hotels')
    store=MemoryStore(database);store.enqueue(user,sid,'travel',note(mid))
    database.forget(user,'all');store.reconcile(user)
    assert not database.rows('SELECT * FROM memory_note_inbox WHERE user_id=?',(user,))


async def test_empty_review_cannot_finish_or_consume_sources(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    mid=database.message(user,sid,'user','Plan a Dubai trip for two people next month')
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),call('finish_dream',{},'finish'),AIMessage(content='Done')])
    agent=DreamingAgent(database,model)
    with pytest.raises(RuntimeError,match='did not finish'):await agent.run(user,'D1','unaccounted')
    assert agent.store.episodes(user)[0]['source_id']==mid
    assert database.one("SELECT state FROM memory_dream_runs WHERE id='unaccounted'")['state']=='failed'


async def test_review_tool_extracts_and_records_source_coverage(database,users):
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer Marriott hotels')
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),
        call('review_experiences',{'reviews':[{'episode_id':1,'notes':[note(mid)]}]},'review'),
        call('read_memory_batch',{},'incremental'),call('propose_relationship',{'edge':edge(['fact:1'])},'edge'),call('propose_profile',{'summary':'User prefers Marriott hotels','note_ids':['fact:1']},'profile'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    agent=DreamingAgent(database,model);await agent.run(user,'D1','accounted')
    review=database.one('SELECT * FROM memory_episode_reviews')
    assert review['outcome']=='extracted' and json.loads(review['note_ids'])
    assert agent.store.episodes(user)==[]


def test_historical_backfill_respects_user_exclusions_context_and_consent(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    consent=database.message(user,sid,'user','Old preference')
    excluded=database.message(user,sid,'user','Forgotten preference')
    cleared=database.message(user,sid,'user','Cleared preference')
    database.execute('UPDATE sessions SET context_floor=? WHERE id=?',(cleared,sid))
    sid=database.new_session(user);visible=database.message(user,sid,'user','Plan a trip to Dubai')
    database.execute('UPDATE users SET memory_opt_in_after=? WHERE id=?',(consent,user))
    database.execute("INSERT INTO context_exclusions VALUES(?,'Memory withdrawn')",(excluded,))
    store=MemoryStore(database);store.drain()
    database.execute("UPDATE memory_l0 SET eligible=0,payload=?",(json.dumps({'historical_reference':True,'role':'user'}),))
    assert store.prepare_backfill(user)==1
    assert [e['source_id'] for e in store.episodes(user)]==[visible]
    store.snapshot(user,'D1','old-empty-completion')
    database.execute("UPDATE memory_dream_runs SET state='completed',source_watermark=9999 WHERE id='old-empty-completion'")
    assert store.snapshot(user,'D1','repair-old-cursor')['episodes'][0]['source_id']==visible


def test_temporary_notes_do_not_hide_durable_profile_evidence(database,users):
    user=users[0]['id'];_,mid,fid=fact(database,user)
    store=MemoryStore(database);store.sync_facts(user)
    sid=database.new_session(user)
    for i in range(105):
        source=database.message(user,sid,'user','Plan dinner '+str(i))
        database.execute("INSERT INTO memory_l1 VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?,NULL)",
            ('plan:'+str(i),user,sid,'plan','Plan dinner '+str(i),'plan.dinner',source,'Plan dinner',None,1,time.time()+i,time.time()+i))
    assert all(n['session_id'] is not None for n in store.review_notes(user))
    assert store.durable_notes(user)[0]['id']=='fact:'+str(fid)


def test_backfill_batches_select_disjoint_owned_unreviewed_sources(database,users):
    user=users[0]['id'];sid=database.new_session(user)
    for i in range(24):database.message(user,sid,'user','Plan dinner '+str(i))
    store=MemoryStore(database);pending=store.episodes(user,limit=48)
    first=[e['id'] for e in pending[:12]];second=[e['id'] for e in pending[12:]]
    assert [e['id'] for e in store.snapshot(user,'D1','first',first)['episodes']]==first
    assert [e['id'] for e in store.snapshot(user,'D1','second',second)['episodes']]==second
    with pytest.raises(ValueError):store.snapshot(users[1]['id'],'D1','foreign',first)
    with pytest.raises(ValueError):store.snapshot(user,'D1','oversized',first+second)


def test_graph_batches_select_only_owned_active_unreviewed_notes(database,users):
    user=users[0]['id'];_,_,fid=fact(database,user)
    store=MemoryStore(database);nid='fact:'+str(fid)
    assert [n['id'] for n in store.snapshot(user,'D2','selected-graph',note_ids=[nid])['notes']]==[nid]
    with pytest.raises(ValueError):store.snapshot(users[1]['id'],'D2','foreign-graph',note_ids=[nid])
    store.review_graph_note(user,'selected-graph',nid,'skipped','Explicitly reviewed in this test.')
    with pytest.raises(ValueError):store.snapshot(user,'D2','reviewed-graph',note_ids=[nid])


def pattern_notes(db,user,one_chat=False):
    store=MemoryStore(db);first=db.new_session(user);second=first if one_chat else db.new_session(user)
    messages=[db.message(user,sid,'user',text) for sid,text in [(first,'Plan a trip to Tokyo'),(first,'Plan a trip to Rome'),(second,'Plan a trip to Paris')]]
    store.snapshot(user,'D1','pattern-extraction')
    ids=[store.save_note(user,'pattern-extraction',{'text':text,'source_message':mid,'evidence':text,'kind':'plan',
        'memory_key':'plan.travel','durable':False,'confidence':0.98,'subject':'user','sensitivity':'ordinary'})
        for mid,text in zip(messages,['Plan a trip to Tokyo','Plan a trip to Rome','Plan a trip to Paris'])]
    complete_fixture_extraction(db,user)
    return store,ids,messages


def observed(ids,**changes):
    return {'kind':'observed_pattern','text':'Observed: Requests travel planning across multiple chats.',
        'confidence':0.8,'note_ids':ids,'edge_ids':[],**changes}


def test_l3_synthesizes_scoped_cross_chat_evidence_with_expiry_and_forgetting(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user)
    store.snapshot(user,'D2','pattern-profile');store.save_profile(user,'pattern-profile','ignored extra claims',ids,[observed(ids)])
    assert store.retrieve(user)['profile']==observed(ids)['text']
    row=database.one('SELECT * FROM memory_l3_insights WHERE user_id=?',(user,))
    assert row['expires']>time.time() and row['confidence']==0.8
    assert store.retrieve(users[1]['id'])['profile']==''
    database.forget(user,'all');store.reconcile(user)
    assert store.retrieve(user)['profile']=='' and database.rows('SELECT * FROM memory_l3_insights')==[]


def test_l3_patterns_reject_single_chat_and_unsupported_certainty(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user,one_chat=True)
    store.snapshot(user,'D2','bad-pattern')
    with pytest.raises(ValueError,match='two chats'):store.save_profile(user,'bad-pattern','',ids,[observed(ids)])
    with pytest.raises(ValueError):store.save_profile(user,'bad-pattern','',ids,[observed(ids,kind='explicit_fact')])
    with pytest.raises(ValueError):store.save_profile(users[1]['id'],'bad-pattern','',ids,[observed(ids)])


def test_l3_pattern_metadata_rejects_foreign_graph_citations_and_expires(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user);store.snapshot(user,'D2','expiring')
    for proposal in [observed(ids,edge_ids=['foreign']),observed(ids,confidence=0.99),observed(ids,text='User loves travel permanently')]:
        with pytest.raises(ValueError):store.save_profile(user,'expiring','',ids,[proposal])
    store.save_profile(user,'expiring','',ids,[observed(ids)])
    database.execute('UPDATE memory_l3_insights SET expires=?',(time.time()-1,))
    assert store.retrieve(user)['profile']==''


async def test_d2_synthesizes_profile_without_any_durable_facts(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user)
    store.snapshot(user,'D2','already-reviewed')
    for nid in ids:store.review_graph_note(user,'already-reviewed',nid,'skipped','No graph relationship needed for this synthetic test.')
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),
        call('propose_profile',{'summary':observed(ids)['text'],'note_ids':[],'insights':[observed(ids)]},'profile'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    agent=DreamingAgent(database,model)
    assert (await agent.run(user,'D2','cross-chat-profile'))['status']=='completed'
    assert store.retrieve(user)['profile'].startswith('Observed:')


async def test_generic_profile_skip_cannot_ignore_counted_cross_chat_evidence(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user)
    evidence=store.profile_evidence(user)
    assert evidence['recurring_groups'][0]['message_count']==3
    assert evidence['recurring_groups'][0]['chat_count']==2
    store.snapshot(user,'D2','reviewed-patterns')
    for nid in ids:store.review_graph_note(user,'reviewed-patterns',nid,'skipped','No graph relationship needed in this test.')
    model=DreamModel(responses=[call('read_memory_batch',{},'read'),
        call('explain_profile_skip',{'reason':'These session-scoped requests cannot support a durable profile.'},'skip'),
        call('propose_profile',{'summary':'','insights':[observed(ids)]},'profile'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    assert (await DreamingAgent(database,model).run(user,'D2','no-generic-skip'))['status']=='completed'
    assert not database.rows("SELECT * FROM memory_dream_proposals WHERE run_id='no-generic-skip' AND kind='profile_skip'")
    assert store.retrieve(user)['profile'].startswith('Observed:')


async def test_d2_uses_dedicated_observation_synthesis_before_generic_skip(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user)
    store.snapshot(user,'D2','graph-reviewed')
    for nid in ids:store.review_graph_note(user,'graph-reviewed',nid,'skipped','No graph relationship needed for this test.')
    class SynthesisModel(DreamModel):
        def with_structured_output(self,schema,*args,**kwargs):
            if schema is ProfileSynthesis:return SimpleNamespace(ainvoke=AsyncMock(return_value=ProfileSynthesis(observations=[observed(['p1','p2','p3'],edge_ids=['unrelated-edge'])])))
            return super().with_structured_output(schema,*args,**kwargs)
    model=SynthesisModel(responses=[call('read_memory_batch',{},'read'),call('synthesize_profile',{},'synthesis'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    assert (await DreamingAgent(database,model).run(user,'D2','dedicated-synthesis'))['status']=='completed'
    assert model.choices[1]=={'type':'function','function':{'name':'synthesize_profile'}}
    assert store.retrieve(user)['profile'].startswith('Observed:')
    assert json.loads(database.one('SELECT edge_ids FROM memory_l3_insights')['edge_ids'])==[]
    assert set(json.loads(database.one('SELECT note_ids FROM memory_l3_insights')['note_ids']))==set(ids)
    payload=json.loads(database.one("SELECT payload FROM memory_dream_proposals WHERE run_id='dedicated-synthesis' AND kind='profile'")['payload'])
    assert payload['omitted_graph_citations']==['unrelated-edge']


async def test_automatic_daily_d2_synthesizes_observations_after_d1_coverage(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user)
    for episode in store.episodes(user):
        notes=[n['id'] for n in store.review_notes(user) if n['source_message']==episode['source_id']]
        store.review_episode(user,'pattern-extraction',episode['id'],note_ids=notes)
    for n in store.review_notes(user):
        database.execute('INSERT INTO memory_l1_embeddings VALUES(?,?,?,?,?,?)',
            (n['id'],user,config.MEMORY_EMBEDDING_MODEL,512,digest(n['text']),struct.pack('<512f',*([1.0]*512))))
    store.snapshot(user,'D2','scheduled-graph-reviewed')
    for nid in ids:store.review_graph_note(user,'scheduled-graph-reviewed',nid,'skipped','No graph assertion needed for this test.')
    database.execute("UPDATE memory_dream_runs SET state='completed',completed=0")
    database.execute("INSERT INTO memory_user_settings VALUES(?,1,'UTC',0,0)",(user,))
    class DailyModel(DreamModel):
        def with_structured_output(self,schema,*args,**kwargs):
            if schema is ProfileSynthesis:return SimpleNamespace(ainvoke=AsyncMock(return_value=ProfileSynthesis(observations=[observed(['p1','p2','p3'])])))
            return super().with_structured_output(schema,*args,**kwargs)
    model=DailyModel(responses=[call('read_memory_batch',{},'read'),call('synthesize_profile',{},'synthesis'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    service=MemoryService(database,model);jobs=service.due(time.time()+1)
    assert len(jobs)==1 and jobs[0]['stage']=='D2'
    assert (await service.agents.run(user,'D2',jobs[0]['job_id']))['status']=='completed'
    assert store.retrieve(user)['profile'].startswith('Observed:')


async def test_l3_keeps_valid_insights_when_another_claim_fails_grounding(database,users):
    user=users[0]['id'];store,ids,_=pattern_notes(database,user)
    store.snapshot(user,'D2','partial-graph-reviewed')
    for nid in ids:store.review_graph_note(user,'partial-graph-reviewed',nid,'skipped','No graph assertion needed for this test.')
    class PartialModel(DreamModel):
        def with_structured_output(self,schema,*args,**kwargs):
            if schema is ProfileSynthesis:
                return SimpleNamespace(ainvoke=AsyncMock(return_value=ProfileSynthesis(observations=[observed(['p1','p2','p3']),
                    observed(['p1','p2','p3'],text='Observed: The user is a billionaire.')])))
            async def validate(messages,**kwargs):
                claim=json.loads(messages[-1].content)['proposal']['insights'][0]['text']
                return Grounding(supported='billionaire' not in claim,reason='Unsupported wealth inference' if 'billionaire' in claim else 'Supported requests')
            return SimpleNamespace(ainvoke=validate)
    model=PartialModel(responses=[call('read_memory_batch',{},'read'),call('synthesize_profile',{},'synthesis'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    assert (await DreamingAgent(database,model).run(user,'D2','partial-profile'))['status']=='completed'
    assert 'billionaire' not in store.retrieve(user)['profile']
    assert len(database.rows('SELECT * FROM memory_l3_insights'))==1
    payload=json.loads(database.one("SELECT payload FROM memory_dream_proposals WHERE run_id='partial-profile' AND kind='profile'")['payload'])
    assert len(payload['rejected_insights'])==1


async def test_profile_sensitivity_is_enforced_even_when_claim_is_supported(database):
    class SensitiveModel(DreamModel):
        def with_structured_output(self,schema,*args,**kwargs):
            assert schema is ProfileGrounding
            return SimpleNamespace(ainvoke=AsyncMock(return_value=ProfileGrounding(supported=True,sensitivity='sensitive',reason='Private account activity')))
    with pytest.raises(ValueError,match='Sensitive profile insight'):
        await DreamingAgent(database,SensitiveModel(responses=[])).grounded('profile_synthesis',{'insights':[]},{'notes':[]})


async def test_d2_compact_graph_aliases_prevent_batch_reread_loop(database,users):
    user=users[0]['id'];_,_,fid=fact(database,user)
    complete_fixture_extraction(database,user)
    from pydantic import Field
    class MenuModel(DreamModel):
        menus:list=Field(default_factory=list)
        def bind_tools(self,tools,**kwargs):
            self.menus.append([getattr(t,'name','') for t in tools])
            return super().bind_tools(tools,**kwargs)
    model=MenuModel(responses=[call('read_memory_batch',{},'read'),
        call('read_memory_batch',{},'stale-reread'),
        call('review_graph_notes',{'reviews':[{'note_id':'n1','relationships':[edge(['n1'])]}]},'review'),
        call('propose_profile',{'summary':'Prefers Marriott hotels','note_ids':['fact:'+str(fid)]},'profile'),
        call('finish_dream',{},'finish'),AIMessage(content='Done')])
    assert (await DreamingAgent(database,model).run(user,'D2','compact-alias'))['status']=='completed'
    assert all('read_memory_batch' not in menu for menu in model.menus[1:])
    assert model.choices[2]=={'type':'function','function':{'name':'review_graph_notes'}}
    initial=next(m for m in model.seen[1] if getattr(m,'name','')=='read_memory_batch')
    payload=json.loads(initial.content)
    assert payload['unreviewed_notes'][0]['id']=='n1'
    assert 'profile_evidence' not in payload and 'durable_profile_notes' not in payload and 'graph' not in payload
    assert len(initial.content)<10000
    reread=next(m for messages in model.seen for m in messages if getattr(m,'tool_call_id','')=='stale-reread')
    assert json.loads(reread.content)['status']=='already_loaded'
    assert len(reread.content)<500
    assert database.one('SELECT COUNT(*) n FROM memory_graph_reviews WHERE run_id=?',('compact-alias',))['n']==1
    assert database.one('SELECT summary FROM memory_l3 WHERE user_id=?',(user,))['summary']=='Prefers Marriott hotels'
