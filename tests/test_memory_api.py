from types import SimpleNamespace
from fastapi.testclient import TestClient

from availability.security import Security
from personal_agent import config
from personal_agent.app import create_app
from personal_agent.service import Service
from test_layered_memory import fact,note


def test_internal_shared_memory_requires_service_auth_and_user_scope(database,users):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    user=users[0]['id'];sid,mid,fid=fact(database,user)
    with TestClient(create_app(database,service),base_url=config.ORIGIN) as client:
        url='/api/internal/memory/retrieve'
        assert client.post(url,json={'query':'Marriott'}).status_code==403
        headers=Security(config.RUNTIME).headers(user)
        result=client.post(url,headers=headers,json={'query':'Marriott','session_id':sid})
        assert result.status_code==200 and result.json()['notes'][0]['source_fact']==fid
        other=Security(config.RUNTIME).headers(users[1]['id'])
        assert client.post(url,headers=other,json={'query':'Marriott'}).json()['notes']==[]
        assert client.post(url,headers=other,json={'query':'Marriott','session_id':sid}).status_code==404


def test_subagent_candidates_are_queued_not_automatically_promoted(database,users):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    user=users[0]['id'];sid=database.new_session(user);mid=database.message(user,sid,'user','I prefer Marriott hotels')
    with TestClient(create_app(database,service),base_url=config.ORIGIN) as client:
        headers={**Security(config.RUNTIME).headers(user),'X-Aster-Agent':'travel'}
        body={'session_id':sid,'note':note(mid)}
        result=client.post('/api/internal/memory/propose',headers=headers,json=body)
        assert result.status_code==200 and result.json()['status']=='queued_for_D1'
        assert database.facts(user,inspect=True)==[]
        assert database.one('SELECT agent FROM memory_note_inbox')['agent']=='travel'
        body['note']['source_message']=-1
        assert client.post('/api/internal/memory/propose',headers=headers,json=body).status_code==409


def test_user_endpoints_do_not_accept_internal_credentials_as_user_login(database,users):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    with TestClient(create_app(database,service),base_url=config.ORIGIN) as client:
        assert client.get('/api/memory/layers',headers=Security(config.RUNTIME).headers(users[0]['id'])).status_code==401


def test_memory_schedule_settings_are_owned_and_validate_timezones(database,users,credentials):
    service=Service(database,SimpleNamespace(model=None,browsers=SimpleNamespace()))
    with TestClient(create_app(database,service),base_url=config.ORIGIN,headers={'origin':config.ORIGIN}) as client:
        from conftest import authenticate
        authenticate(client,credentials)
        result=client.get('/api/memory/settings')
        assert result.status_code==200 and result.json()['d1_idle_seconds']==300
        settings={'enabled':False,'timezone':'Asia/Dubai','d1_idle_seconds':2400,'d2_hour':3}
        assert client.put('/api/memory/settings',json=settings).json()=={**settings,'d1_idle_seconds':300}
        assert client.get('/api/memory/settings').json()['timezone']=='Asia/Dubai'
        assert not database.one('SELECT user_id FROM memory_user_settings WHERE user_id=?',(users[1]['id'],))
        settings['timezone']='invalid/timezone'
        assert client.put('/api/memory/settings',json=settings).status_code==409
        assert client.get('/api/memory/ontology').status_code==403
