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
