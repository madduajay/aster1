import json
import pytest
from datetime import date
from personal_agent.knowledge.engine import KnowledgeService
from personal_agent.knowledge.interaction_history import build_history,persona,InteractionHistory


def test_all_25_histories_have_varied_explicit_categories_and_no_external_actions():
    profiles=[]
    for index in range(1,26):
        name=f'user{index:02}';profiles.append(json.dumps(persona(name),sort_keys=True))
        chats=build_history(name,date(2026,12,12))
        assert len(chats)==32
        notes=[n for c in chats for m in c['messages'] for n in m['notes']]
        durable=[n for n in notes if n['durable']]
        assert len(durable)==26 and len({n['key'] for n in durable})==26
        assert sum(n['kind']=='event' for n in notes)==30
        assert all(date.fromisoformat(c['day'])<date(2026,12,12) for c in chats)
        assert all('synthetic' not in m['text'].casefold() for c in chats for m in c['messages'])
    assert len(set(profiles))==25


def test_import_projects_grounded_memory_is_idempotent_and_keeps_existing_chats(database,users):
    uid=users[0]['id'];other=users[1]['id'];sid=database.new_session(uid)
    original=database.message(uid,sid,'user','My name is tiger')
    kernel=KnowledgeService(database);history=InteractionHistory(kernel)
    first=history.seed(uid,'2026-12-12');assert first['sessions']==32 and first['messages']==232
    result=history.project(uid);assert result['pending']==0 and result['notes']==146
    assert len(kernel.call('preferences',uid))==26
    before={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in ['sessions','messages','facts','memory_l1','memory_l2_edges']}
    history.seed(uid,'2026-12-12');history.project(uid)
    assert before=={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in before}
    assert database.one('SELECT content FROM messages WHERE id=?',(original,))['content']=='My name is tiger'
    assert not database.rows('SELECT * FROM runs')
    from personal_agent.knowledge.session_history import _catalog
    current=database.new_session(uid);request=database.message(uid,current,'user','What did I do in my last chat?')
    assert _catalog(database,uid,current,request)[0]['id']==sid
    notes=kernel.repository.retrieval_notes(uid,database.new_session(uid))
    assert any('Indian' in n['text'] and 'Thai' in n['text'] for n in notes)
    assert any('Marriott' in n['text'] and 'sea-view' in n['text'] for n in notes)
    assert not kernel.repository.retrieval_notes(other,database.new_session(other))
    for note in database.rows('SELECT * FROM memory_l1 WHERE user_id=?',(uid,)):
        source=database.one('SELECT content FROM messages WHERE id=?',(note['source_message'],))
        assert note['evidence'] in source['content']
    assert database.one('SELECT COUNT(*) n FROM memory_l2_edges WHERE user_id=?',(uid,))['n']>=120
    with database.connect() as c:assert not c.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('reject_cuisine',[False,True])
async def test_d2_groups_explicit_preferences_and_preserves_identity(database,users,reject_cuisine):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from langchain_core.messages import AIMessage
    from personal_agent.dreaming_agents import DreamingAgent,ProfileSynthesis,ProfileGrounding
    from test_layered_memory import DreamModel,call,complete_fixture_extraction
    uid=users[0]['id'];sid=database.new_session(uid)
    mid=database.message(uid,sid,'user','My name is tiger')
    database.put_fact(uid,'User name is tiger',mid,'profile.name',evidence='My name is tiger')
    kernel=KnowledgeService(database);history=InteractionHistory(kernel)
    history.seed(uid,'2026-12-12');history.project(uid)
    complete_fixture_extraction(database,uid)
    store=kernel.repository.store;evidence=store.profile_evidence(uid)
    store.snapshot(uid,'D2','fixture-graph-review',note_ids=[])
    for n in store.consolidation_notes(uid,limit=1000):
        store.review_graph_note(uid,'fixture-graph-review',n['id'],'skipped','This profile fixture tests synthesis; graph extraction is supplied separately.')
    notes={n['memory_key']:n for n in evidence['notes']}
    explicit=[{'text':notes[key]['text'],'note_ids':[notes[key]['id']],'confidence':.99} for key in
        ('preference.dining.cuisine','preference.dining.atmosphere','preference.dining.seating',
         'preference.travel.hotels','preference.travel.style','preference.travel.destinations')]
    if reject_cuisine:explicit[0]['text']='Unsupported cuisine paraphrase.'
    group=next(g for g in evidence['recurring_groups'] if g['key']=='history.dining.request')
    observation={'text':'Observed: Repeatedly requests Indian or Thai dining with vegetarian-friendly choices.',
                 'note_ids':group['note_ids'],'confidence':.8}
    class Model(DreamModel):
        def with_structured_output(self,schema,*args,**kwargs):
            if schema is ProfileSynthesis:return SimpleNamespace(ainvoke=AsyncMock(return_value=ProfileSynthesis(explicit_facts=explicit,observations=[observation])))
            if schema is ProfileGrounding:
                async def ground(messages,**kwargs):
                    value=json.loads(messages[-1].content)
                    supported='Unsupported cuisine paraphrase.' not in json.dumps(value['proposal'])
                    return ProfileGrounding(supported=supported,reason='Claim must match the source',sensitivity='ordinary')
                return SimpleNamespace(ainvoke=ground)
            return super().with_structured_output(schema,*args,**kwargs)
    model=Model(responses=[call('read_memory_batch',{},'read'),call('synthesize_profile',{},'profile'),call('finish_dream',{},'finish'),AIMessage(content='Done')])
    result=await DreamingAgent(database,model).run(uid,'D2','history-profile-test',note_ids=[])
    assert result['status']=='completed'
    summary=database.one('SELECT summary FROM memory_l3 WHERE user_id=?',(uid,))['summary']
    assert 'tiger' in summary and 'Indian' in summary and 'Marriott' in summary and 'Observed:' in summary
    assert database.one('SELECT COUNT(*) n FROM memory_l3_insights WHERE user_id=?',(uid,))['n']==8
