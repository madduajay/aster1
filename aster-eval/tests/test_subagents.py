import json,time,sqlite3
from aster_eval.observe import Observer
from aster_eval.subagents import record
from test_observe import source


def saved(db,runtime,sid,*,complete=True,wrong_domain=False):
    from availability.store import Store
    mid=db.message('u',sid,'user','Find hotels and dining.')
    task={'request_id':'dining-request','user_id':'u','session_id':sid,'source_message_id':mid,
        'prompt':'Recommend restaurants around Harbor Hotel.','queries':[{'domain':'dining','research_only':True,'criteria':{'location':'Dublin'}}],
        'memory':{'selection':{'role':'dining','context_ids':[]},'contexts':[],'payload':{}},
        'parent_run_id':'main-run','parent_thread_id':'u:'+sid+':main-run'}
    response={'request_id':task['request_id'],'results':[{'domain':'hotels' if wrong_domain else 'dining',
        'criteria':{'location':'Dublin'},'status':'researched'}]}
    trace={'complete':complete,'steps':[{'id':'1','kind':'web_research','name':'Dining web research','status':'completed',
        'arguments':{'location':'Dublin'},'result':{'answer':'Garden Table is near Harbor Hotel.'}}]}
    memory={'parent_run_id':'main-run','parent_thread_id':task['parent_thread_id'],'model_calls_attempted':0}
    execution={'response':response,'execution_trace':trace,'memory_trace':memory}
    store=Store(runtime/'availability.sqlite');now=time.time()
    store.execute('INSERT INTO subagent_calls(id,user_id,session_id,source_message_id,run_id,request_id,role,started,completed,status,payload,execution) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
        ('call-one','u',sid,mid,'main-run','dining-request','dining',now,now+.1,'returned',json.dumps(task),json.dumps(execution)))
    return dict(store.one('SELECT * FROM subagent_calls'))


async def test_child_evaluates_its_assignment_once_and_never_replays_or_changes_main_report(tmp_path,monkeypatch):
    db,sid=source(tmp_path,monkeypatch);observer=Observer(tmp_path)
    call=saved(db,tmp_path,sid);messages=db.rows('SELECT * FROM messages')
    await observer.process_subagent(call);await observer.process_subagent(call)
    reports=list(observer.output.glob('subagent-*/report.json'));assert len(reports)==1
    r=json.loads(reports[0].read_text())['runs'][0]
    assert r['metadata']['agent_role']=='dining' and r['metadata']['subagent_call_id']=='call-one'
    assert 'Recommend restaurants' in r['prompts'][0] and 'Find hotels and dining' not in r['prompts'][0]
    assert r['metadata']['parent_aster_run_id']=='main-run'
    checks={e['evaluator_id']:e for e in r['evaluations']}
    assert checks['subagent_contract']['status']=='PASS' and checks['subagent_outcome']['status']=='PASS'
    assert checks['relevance']['status']=='SKIP' and checks['trajectory_accuracy']['status']=='SKIP' # Judge disabled.
    assert checks['memory_coverage']['status']=='SKIP' and checks['tool_trace']['status']=='PASS'
    assert db.rows('SELECT * FROM messages')==messages


async def test_missing_steps_skip_trajectory_and_wrong_domain_fails_contract(tmp_path,monkeypatch):
    db,sid=source(tmp_path,monkeypatch);observer=Observer(tmp_path)
    call=saved(db,tmp_path,sid,complete=False,wrong_domain=True)
    await observer.process_subagent(call)
    r=json.loads(next(observer.output.glob('subagent-*/report.json')).read_text())['runs'][0]
    checks={e['evaluator_id']:e for e in r['evaluations']}
    assert checks['subagent_contract']['status']=='FAIL'
    assert checks['tool_trace']['status']=='SKIP' and checks['trajectory_efficiency']['status']=='SKIP'


async def test_background_worker_picks_new_completed_specialists_without_parent_reevaluation(tmp_path,monkeypatch):
    db,sid=source(tmp_path,monkeypatch);observer=Observer(tmp_path)
    saved(db,tmp_path,sid)
    await observer.process_subagents();await observer.process_subagents()
    assert len(list(observer.output.glob('subagent-*/report.json')))==1
    with observer.connect() as c:assert c.execute("SELECT state FROM subagents WHERE call_id='call-one'").fetchone()[0]=='completed'
