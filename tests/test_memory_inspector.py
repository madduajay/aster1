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
        assert client.get('/api/memory/inspection/agent').status_code==403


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
        agent=client.get('/api/memory/inspection/agent')
        assert agent.status_code==200 and agent.json()['minimum_support_users']==3
        assert agent.json()['notes']==[]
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


def seed_transactions(database,user,other):
    for tid,day,merchant,amount,category in [
        ('tx-dinner','2026-12-01','Bistro',1234,'dining'),
        ('tx-coffee','2026-12-02','Cafe',201,'dining'),
        ('tx-hotel','2026-12-03','Hotel',67890,'hotel'),
        ('tx-party','2026-12-04','Party Supplies',300,'party_expenses'),
    ]:
        database.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,1,1)',(tid,user,day,merchant,amount,'USD',category))
    database.execute('INSERT INTO transactions VALUES(?,?,?,?,?,?,?,1,1)',('tx-other',other,'2026-12-05','Private Other Merchant',99999,'USD','dining'))


def test_transaction_totals_cover_all_pages_and_remain_user_scoped(database,users):
    user,other=users[0]['id'],users[1]['id'];seed_transactions(database,user,other)
    before=database.rows('SELECT * FROM transactions ORDER BY id')
    result=memory_state(database,user,'transactions',limit=2)
    data=result['layers']['transactions']
    assert result['counts']['transactions']==4
    assert data['total']==4 and data['has_more']
    assert [r['id'] for r in data['items']]==['tx-party','tx-hotel']
    assert data['totals']==[{'currency':'USD','count':4,'amount_minor':69625}]
    assert data['category_totals']==[
        {'category':'hotel','currency':'USD','count':1,'amount_minor':67890},
        {'category':'dining','currency':'USD','count':2,'amount_minor':1435},
        {'category':'party_expenses','currency':'USD','count':1,'amount_minor':300},
    ]
    assert data['period']=={'start':'2026-12-01','end':'2026-12-04'}
    assert not data['filtered'] and 'Private Other Merchant' not in json.dumps(result)
    second=memory_state(database,user,'transactions',limit=2,offset=2)['layers']['transactions']
    assert [r['id'] for r in second['items']]==['tx-coffee','tx-dinner'] and not second['has_more']
    assert second['totals']==data['totals']
    assert database.rows('SELECT * FROM transactions ORDER BY id')==before


def test_transaction_search_updates_exact_totals_and_handles_empty_pages(database,users):
    user,other=users[0]['id'],users[1]['id'];seed_transactions(database,user,other)
    for query,ids,amount in [('bIsTrO',['tx-dinner'],1234),('party expenses',['tx-party'],300),('2026-12-02',['tx-coffee'],201)]:
        data=memory_state(database,user,'transactions',query=query)['layers']['transactions']
        assert [r['id'] for r in data['items']]==ids and data['filtered']
        assert data['totals'][0]['amount_minor']==amount
        assert sum(r['amount_minor'] for r in data['category_totals'])==amount
    empty=memory_state(database,user,'transactions',query="%' OR 1=1--")['layers']['transactions']
    assert empty['total']==0 and empty['items']==empty['totals']==empty['category_totals']==[]
    assert empty['period']=={'start':None,'end':None}
    assert memory_state(database,user,'transactions',offset=100)['layers']['transactions']['items']==[]
    assert memory_state(database,users[2]['id'],'transactions')['layers']['transactions']['total']==0


def test_transactions_api_preserves_regular_user_and_owner_access(database,users,credentials):
    user,other=users[0]['id'],users[1]['id'];seed_transactions(database,user,other)
    with client_for(database) as client:
        url='/api/memory/inspection/users/'
        assert client.get(url+user,params={'layer':'transactions'}).status_code==401
        authenticate(client,credentials)
        own=client.get(url+user,params={'layer':'transactions','limit':1})
        assert own.status_code==200 and own.json()['layers']['transactions']['total']==4
        assert own.json()['layers']['transactions']['totals'][0]['amount_minor']==69625
        assert 'Private Other Merchant' not in own.text
        assert client.get(url+other,params={'layer':'transactions'}).status_code==403
        unlock(client)
        foreign=client.get(url+other,params={'layer':'transactions'})
        assert foreign.status_code==200
        assert foreign.json()['layers']['transactions']['total']==1
        assert foreign.json()['layers']['transactions']['items'][0]['merchant']=='Private Other Merchant'
