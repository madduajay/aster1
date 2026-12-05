import json
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

from availability.security import Security
from personal_agent import config
from personal_agent.app import create_app
from personal_agent.layered_memory import MemoryStore
from personal_agent.memory_inspector import InspectorAuth,memory_state
from personal_agent.service import Service
from conftest import authenticate
from test_layered_memory import fact,edge


def client_for(database):
    return TestClient(create_app(database,Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))),
                      base_url=config.ORIGIN,headers={'origin':config.ORIGIN})


def unlock(client):
    key=InspectorAuth(config.RUNTIME).path.read_text()
    result=client.post('/api/memory/inspection/owner-session',json={'token':key})
    assert result.status_code==200
    assert 'HttpOnly' in result.headers['set-cookie'] and 'Secure' in result.headers['set-cookie']
    assert 'SameSite=strict' in result.headers['set-cookie']
    assert key not in result.text


def seed_graph(database,user):
    sid,mid,fid=fact(database,user)
    store=MemoryStore(database);store.snapshot(user,'D2','inspector-graph')
    nid='fact:'+str(fid);store.save_edge(user,'inspector-graph',edge([nid]))
    store.save_profile(user,'inspector-graph','Prefers Marriott hotels',[nid])
    return sid,mid,nid


def test_regular_users_can_inspect_only_their_own_layers(database,users,credentials):
    user=users[0]['id'];other=users[1]['id'];seed_graph(database,user)
    _,secret,_=fact(database,other,text='I prefer a private other-user hotel',key='preference.hotel')
    with client_for(database) as client:
        assert client.get('/memory').status_code==200
        assert client.get('/api/memory/inspection/users').status_code==401
        authenticate(client,credentials)
        owners=client.get('/api/memory/inspection/users').json()
        assert owners=={'owner':False,'users':[{'id':user,'username':'user01'}]}
        result=client.get('/api/memory/inspection/users/'+user)
        assert result.status_code==200
        data=result.json();assert set(data['layers'])=={'l0','l1','l2','l3'}
        assert data['layers']['l2']['edges'][0]['relationship']=='prefers'
        assert data['layers']['l3']['profile']['summary']=='Prefers Marriott hotels'
        assert 'private other-user' not in result.text and 'vector' not in result.text
        assert client.get('/api/memory/inspection/users/'+other).status_code==403
        assert client.get('/api/memory/inspection/ontology').status_code==403


def test_owner_can_inspect_all_users_and_global_ontology_without_account_login(database,users):
    for user in users[:2]:fact(database,user['id'])
    with client_for(database) as client:
        assert client.post('/api/memory/inspection/owner-session',json={'token':'incorrect'}).status_code==401
        unlock(client)
        result=client.get('/api/memory/inspection/users').json()
        assert result['owner'] and len(result['users'])==len(users)
        for user in users[:2]:
            state=client.get('/api/memory/inspection/users/'+user['id']).json()
            assert state['user']['id']==user['id']
        schema=client.get('/api/memory/inspection/ontology').json()
        assert schema['schema']['version']==1 and 'prefers' in schema['schema']['relationships']
        assert schema['versions'] and schema['proposals']==[]
        assert client.get('/api/memory/ontology').json()['version']==1
        assert client.get('/api/memory/inspection/users/nonexistent').status_code==404
        assert client.delete('/api/memory/inspection/owner-session').status_code==200
        assert client.get('/api/memory/inspection/users').status_code==401


def test_owner_access_does_not_grant_normal_chat_account_access(database,users):
    with client_for(database) as client:
        unlock(client)
        assert client.get('/api/me').status_code==401
        assert client.get('/api/sessions').status_code==401
        assert client.get('/api/memory/inspection/users',headers=Security(config.RUNTIME).headers()).status_code==200
    with client_for(database) as client:
        assert client.get('/api/memory/inspection/users',headers=Security(config.RUNTIME).headers()).status_code==401


def test_inspection_is_read_only_searchable_paged_and_graph_endpoints_are_complete(database,users):
    user=users[0]['id'];_,mid,nid=seed_graph(database,user)
    before=database.one('SELECT COUNT(*) n FROM events')['n']
    tables=('memory_l0','memory_l1','memory_l2_entities','memory_l2_edges','memory_l3','memory_dream_runs')
    counts={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in tables}
    data=memory_state(database,user,limit=1)
    assert set(data['layers'])=={'l0','l1','l2','l3'}
    graph=data['layers']['l2'];ids={n['id'] for n in graph['nodes']}
    assert all(e['subject_id'] in ids and e['object_id'] in ids for e in graph['edges'])
    assert graph['edges'][0]['evidence_note_ids']==[nid]
    assert memory_state(database,user,'l1',query=nid)['layers']['l1']['total']==1
    assert memory_state(database,user,'l1',offset=99)['layers']['l1']['items']==[]
    assert memory_state(database,user,'l2',query='Marriott')['layers']['l2']['edges']
    assert memory_state(database,user,'l1',query='nonexistent')['layers']['l1']['total']==0
    assert database.one('SELECT COUNT(*) n FROM events')['n']==before
    assert counts=={t:database.one('SELECT COUNT(*) n FROM '+t)['n'] for t in tables}


def test_owner_cookie_cannot_be_forged_and_expires(database,monkeypatch):
    auth=InspectorAuth(config.RUNTIME);key=auth.path.read_text();cookie=auth.unlock(key)
    assert auth.valid(cookie) and not auth.valid(cookie+'changed') and not auth.valid('broken')
    assert auth.unlock('invalid ☃') is None
    issued=int(cookie.split('.')[0]);monkeypatch.setattr('personal_agent.memory_inspector.time.time',lambda:issued+3601)
    assert not auth.valid(cookie)


def test_inspector_input_bounds_and_owner_unlock_rate_limit(database,users,credentials):
    with client_for(database) as client:
        authenticate(client,credentials)
        url='/api/memory/inspection/users/'+users[0]['id']
        for params in ({'limit':101},{'limit':0},{'offset':-1},{'layer':'facts'},{'q':'a'*201}):
            assert client.get(url,params=params).status_code==422
        for _ in range(8):assert client.post('/api/memory/inspection/owner-session',json={'token':'bad'}).status_code==401
        assert client.post('/api/memory/inspection/owner-session',json={'token':'bad'}).status_code==429
