import json
from pathlib import Path
from types import SimpleNamespace
from fastapi.testclient import TestClient
from personal_agent import config,eval_dashboard
from personal_agent.app import create_app
from personal_agent.memory_inspector import InspectorAuth


def unlock(client):
    response=client.post('/api/evals/owner-session',json={'token':InspectorAuth(config.RUNTIME).path.read_text()})
    assert response.status_code==200
    assert 'HttpOnly' in response.headers['set-cookie']


def report(path):
    path.mkdir()
    (path/'report.json').write_text(json.dumps({'schema_version':'1.0','runs':[{'scenario_id':'synthetic','run_id':'one','prompts':['<script>unsafe</script>'],'responses':['Hello'],'evaluations':[{'status':'PASS','group':'technical'}],'metadata':{}}]}))


def test_owner_only_catalog_and_details(database,tmp_path,monkeypatch):
    root=tmp_path/'reports';root.mkdir();report(root/'batch')
    monkeypatch.setattr(eval_dashboard,'roots',lambda:[root])
    with TestClient(create_app(database,SimpleNamespace()),base_url=config.ORIGIN,headers={'origin':config.ORIGIN}) as client:
        assert client.get('/evals').status_code==200
        assert client.get('/api/evals/runs').status_code==401
        unlock(client)
        data=client.get('/api/evals/runs').json();assert data['total']==1
        key=data['items'][0]['id']
        detail=client.get('/api/evals/runs/'+key).json()
        assert detail['responses']==['Hello']
        assert detail['input_data']['fixture_verified'] is False
        assert client.get('/api/evals/runs/not-a-file').status_code==404
        assert client.get('/api/evals/runs?q=absent').json()['total']==0
        assert client.get('/api/evals/runs?limit=5000').status_code==422
        assert client.get('/api/me').status_code==401
        client.delete('/api/evals/owner-session')
        assert client.get('/api/evals/runs').status_code==401


def test_catalog_ignores_symlinks_and_partial_publication(tmp_path,monkeypatch):
    root=tmp_path/'reports';root.mkdir();report(root/'batch')
    report(root/'pending-123');(root/'linked').symlink_to(root/'batch',target_is_directory=True)
    monkeypatch.setattr(eval_dashboard,'roots',lambda:[root])
    assert eval_dashboard.list_runs()['total']==1


def test_specialist_list_uses_latest_judgment_without_discarding_original_report(tmp_path,monkeypatch):
    root=tmp_path/'reports';root.mkdir()
    for revision in (1,2):
        folder=root/str(revision);folder.mkdir()
        row={'run_id':'child-'+str(revision),'user_id':'u','session_ids':['s'],'prompts':['Task'],
            'metadata':{'agent_role':'travel','subagent_call_id':'call','parent_aster_run_id':'parent','evaluated_at':revision},
            'evaluations':[{'status':'PASS','group':'technical'}]}
        (folder/'report.json').write_text(json.dumps({'schema_version':'1.0','runs':[row]}))
    monkeypatch.setattr(eval_dashboard,'roots',lambda:[root])
    listed=eval_dashboard.list_runs()
    assert listed['total']==1 and listed['items'][0]['run_id']=='child-2'
    assert len(eval_dashboard.catalog())==2
    original=next(e for e in eval_dashboard.catalog() if e[3]['run_id']=='child-1')
    assert eval_dashboard.detail(original[0])['run_id']=='child-1'


def test_snapshot_handoff_redacts_without_waiting_for_writer(tmp_path,monkeypatch):
    from personal_agent.eval_capture import capture_context,capture_event,_workers
    import time,sqlite3
    monkeypatch.setattr(config,'RUNTIME',tmp_path)
    (tmp_path/'eval-observer-config.json').write_text('{"enabled":true}')
    capture_context('u','s','r',1,{'notes':[],'secret':'sk-hidden','token_count':40})
    capture_event('u','r','trace_begin',{'message_id':1})
    _workers[tmp_path].queue.join()
    with sqlite3.connect(tmp_path/'eval-context-capture.sqlite') as c:
        payload=c.execute('SELECT payload FROM contexts').fetchone()[0]
        assert 'sk-hidden' not in payload and 'token_count' in payload
        assert c.execute('SELECT count(*) FROM trace_events').fetchone()[0]==1


def test_capture_failure_cannot_fail_chat(monkeypatch,tmp_path):
    from personal_agent.eval_capture import capture_context
    monkeypatch.setattr(config,'RUNTIME',tmp_path)
    capture_context('u','s','r',1,{'anything':object()})
    assert not (tmp_path/'eval-context-capture.sqlite').exists()


def test_user_filter_combines_with_status_and_pagination_without_crossing_users(database,users,tmp_path,monkeypatch):
    root=tmp_path/'user-reports';root.mkdir();batch=root/'batch';batch.mkdir()
    u1,u2=users[0]['id'],users[1]['id']
    rows=[]
    for uid,check in [(u1,'PASS'),(u1,'FAIL'),(u2,'PASS'),('eval-synthetic','PASS'),('','PASS')]:
        rows.append({'run_id':str(len(rows)),'scenario_id':'synthetic','user_id':uid,'prompts':['A synthetic prompt'],
            'evaluations':[{'status':check,'group':'technical'}],'metadata':{}})
    (batch/'report.json').write_text(json.dumps({'schema_version':'1.0','runs':rows}))
    monkeypatch.setattr(eval_dashboard,'roots',lambda:[root])
    with TestClient(create_app(database,SimpleNamespace()),base_url=config.ORIGIN,headers={'origin':config.ORIGIN}) as client:
        assert client.get('/api/evals/users').status_code==401
        unlock(client)
        options=client.get('/api/evals/users').json()['users']
        assert next(u for u in options if u['id']==u1)['username']=='user01'
        assert next(u for u in options if u['id']=='eval-synthetic')['kind']=='synthetic'
        result=client.get('/api/evals/runs',params={'user_id':u1,'limit':1}).json()
        assert result['total']==2 and len(result['items'])==1
        assert result['counts']['PASS']==1 and result['counts']['FAIL']==1
        assert result['items'][0]['user_id']==u1 and result['items'][0]['username']=='user01'
        result=client.get('/api/evals/runs',params={'user_id':u1,'status':'FAIL'}).json()
        assert result['total']==1 and result['items'][0]['user_id']==u1
        assert client.get('/api/evals/runs',params={'user_id':u2,'q':'user01'}).json()['total']==0
        assert client.get('/api/evals/runs',params={'user_id':'__synthetic__'}).json()['total']==1
        assert client.get('/api/evals/runs',params={'user_id':'__unknown__'}).json()['total']==1
        assert client.get('/api/evals/runs',params={'user_id':'missing'}).json()['total']==0


def test_subagent_payload_steps_and_own_scores_are_linked_to_the_correct_main_run(database,users,tmp_path,monkeypatch):
    from availability.store import Store
    from test_session_memory_inspection import seed
    uid=users[0]['id'];sid,mid,run=seed(database,uid)
    original_prompt=database.one('SELECT content FROM messages WHERE id=?',(mid,))['content']
    task={'request_id':'dining-request','user_id':uid,'session_id':sid,'source_message_id':mid,
        'prompt':'Recommend nearby restaurants.','queries':[{'domain':'dining','criteria':{'location':'Dublin'}}],
        'memory':{'contexts':[{'context_id':'dining-context','context_label':'C1','version':3}]},'api_key':'never-display'}
    execution={'response':{'request_id':'dining-request','results':[]},'execution_trace':{'complete':True,'steps':[
        {'id':'1','sequence':1,'name':'Dining web research','kind':'web_research','status':'completed','arguments':{}}]}}
    store=Store(config.RUNTIME/'availability.sqlite')
    store.execute('INSERT INTO subagent_calls(id,user_id,session_id,source_message_id,run_id,request_id,role,started,completed,status,payload,execution) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
        ('dining-call',uid,sid,mid,run,'dining-request','dining',1,2,'returned',json.dumps(task),json.dumps(execution)))
    root=tmp_path/'linked-reports';root.mkdir()
    def save(name,row):
        folder=root/name;folder.mkdir();(folder/'report.json').write_text(json.dumps({'schema_version':'1.0','runs':[row]}))
    main={'run_id':'main-observation','scenario_id':'MAIN','user_id':uid,'session_ids':[sid],
        'input_data':{'prompt_message_id':mid},'evaluations':[{'evaluator_id':'relevance','status':'PASS','score':.95}],
        'metadata':{'origin':'production_observation','aster_run_id':run}}
    child={'run_id':'dining-observation','scenario_id':'DINING','user_id':uid,'session_ids':[sid],
        'input_data':{'prompt_message_id':mid},'evaluations':[{'evaluator_id':'relevance','status':'FAIL','score':.35}],
        'metadata':{'origin':'production_observation','agent_role':'dining','subagent_call_id':'dining-call','parent_aster_run_id':run}}
    save('main',main);save('dining',child)
    save('foreign',{**child,'user_id':users[1]['id'],'metadata':{**child['metadata'],'evaluated_at':999}})
    monkeypatch.setattr(eval_dashboard,'roots',lambda:[root])
    with TestClient(create_app(database,SimpleNamespace()),base_url=config.ORIGIN,headers={'origin':config.ORIGIN}) as client:
        assert client.get('/api/evals/runs').status_code==401
        unlock(client);listing=client.get('/api/evals/runs',params={'user_id':uid}).json()['items']
        main_id=next(r['id'] for r in listing if r['run_id']=='main-observation')
        detail=client.get('/api/evals/runs/'+main_id).json();call=detail['subagent_runs'][0]
        assert detail['agent_role']=='main' and call['role']=='dining'
        assert call['payload']['prompt']=='Recommend nearby restaurants.'
        assert call['parent_prompt']['content']==original_prompt
        assert call['parent_prompt']['message_id']==mid and call['parent_prompt']['report_id']==main_id
        assert 'never-display' not in json.dumps(detail)
        assert call['execution']['execution_trace']['steps'][0]['name']=='Dining web research'
        assert call['evaluation']['evaluations'][0]['score']==.35 and detail['evaluations'][0]['score']==.95
        filtered=client.get('/api/evals/runs',params={'agent':'dining','user_id':uid}).json()
        assert filtered['total']==1
        assert filtered['items'][0]['parent_prompt']['content']==original_prompt
        assert client.get('/api/evals/runs',params={'agent':'dining','user_id':uid,'q':original_prompt}).json()['total']==1
        child_detail=client.get('/api/evals/runs/'+filtered['items'][0]['id']).json()
        assert child_detail['parent_report_id']==main_id and child_detail['subagent_runs'][0]['id']=='dining-call'
        assert child_detail['parent_prompt']['content']==original_prompt
        assert child_detail['parent_prompt']['conversation_id']==sid


def test_parent_prompt_resolution_keeps_conversations_users_and_hidden_messages_separate(database,users):
    from personal_agent.eval_subagents import parent_prompts,origin_key
    from test_session_memory_inspection import seed
    uid=users[0]['id'];sid,mid,run=seed(database,uid,'Find hotels and restaurants near the first hotel')
    other_sid,other_mid,other_run=seed(database,uid,'A different conversation')
    def child(user=uid,session=sid,message=mid,parent=run):
        return {'user_id':user,'session_ids':[session],'prompts':['Specialist instructions are not the original prompt'],
            'metadata':{'subagent_call_id':'call','parent_aster_run_id':parent,'prompt_message_id':message}}
    good=child();foreign=child(user=users[1]['id']);wrong_session=child(session=other_sid);wrong_run=child(parent=other_run)
    cases=[good,foreign,wrong_session,wrong_run]
    result=parent_prompts(cases,[],database)
    assert result[origin_key(good)]['content']=='Find hotels and restaurants near the first hotel'
    assert result[origin_key(good)]['report_id'] is None
    for row in cases[1:]:assert result[origin_key(row)]['content'] is None
    database.execute("INSERT INTO context_exclusions(message_id,reason) VALUES(?,'withdrawn')",(mid,))
    parent={'user_id':uid,'session_ids':[sid],'prompts':['This saved report must not resurrect excluded content'],
        'metadata':{'aster_run_id':run,'prompt_message_id':mid}}
    hidden=parent_prompts([good],[('parent',None,0,parent)],database)[origin_key(good)]
    assert hidden['content'] is None and hidden['report_id'] is None


def test_parent_report_fallback_requires_the_exact_prompt_even_within_one_main_run():
    from personal_agent.eval_subagents import parent_prompts,origin_key
    parent={'user_id':'u','session_ids':['s'],'prompts':['Original main request'],
        'metadata':{'aster_run_id':'r','prompt_message_id':1}}
    child={'user_id':'u','session_ids':['s'],'prompts':['Delegated task'],
        'metadata':{'subagent_call_id':'call','parent_aster_run_id':'r','prompt_message_id':2}}
    assert parent_prompts([child],[('parent',None,0,parent)])[origin_key(child)]['content'] is None
    child['metadata']['prompt_message_id']=1
    matched=parent_prompts([child],[('parent',None,0,parent)])[origin_key(child)]
    assert matched['content']=='Original main request' and matched['report_id']=='parent'
