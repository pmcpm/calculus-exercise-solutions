import gzip
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from server import store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('STAGE2_DB', str(tmp_path / 'test.sqlite'))
    monkeypatch.delenv('STAGE2_SECRET', raising=False)
    store._attempts.clear()
    app = FastAPI()
    app.include_router(store.router)
    with TestClient(app) as c:
        yield c


def test_auth_and_sync(client):
    a = client.post('/api/register', json={'username': 'alice', 'password': 'password123'})
    assert a.status_code == 200
    token = a.json()['token']
    headers = {'Authorization': 'Bearer ' + token}
    assert client.post('/api/register', json={'username': 'alice', 'password': 'password123'}).status_code == 409
    assert client.post('/api/login', json={'username': 'alice', 'password': 'wrongpass'}).status_code == 401
    assert client.post('/api/login', json={'username': 'alice', 'password': 'password123'}).status_code == 200
    assert client.get('/api/state').status_code == 401
    assert client.get('/api/state', headers=headers).json() == {'revision': 0, 'items': {}}
    value = {'复习': {'done': True}}
    assert client.put('/api/state', headers=headers, json={'revision': 0, 'items': value}).json() == {'revision': 1, 'items': value}
    conflict = client.put('/api/state', headers=headers, json={'revision': 0, 'items': {}})
    assert conflict.status_code == 409 and conflict.json() == {'revision': 1, 'items': value}
    assert client.get('/api/state', headers=headers).json() == conflict.json()
    with store._connect() as db:
        raw = db.execute('SELECT data FROM states').fetchone()[0]
        assert gzip.decompress(raw).decode('utf-8').startswith('{')
        assert db.execute('SELECT password FROM users').fetchone()[0].startswith('$argon2')
    assert client.put('/api/state', headers=headers, json={'revision': 1, 'items': {'a': 'x' * (store.MAX_ITEM_BYTES + 1)}}).status_code == 413
    assert client.put('/api/state', headers=headers, json={'revision': 1, 'items': {str(i): i for i in range(store.MAX_ITEMS + 1)}}).status_code == 413


def test_concurrent_updates(client):
    token = client.post('/api/register', json={'username':'bob','password':'password123'}).json()['token']
    headers = {'Authorization': 'Bearer ' + token}
    def update(n):
        return client.put('/api/state', headers=headers, json={'revision': 0, 'items': {'n': n}}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(update, [1, 2])) == [200, 409]


def test_user_isolation(client):
    def auth(name):
        t = client.post('/api/register', json={'username':name,'password':'password123'}).json()['token']
        return {'Authorization': 'Bearer ' + t}
    a, b = auth('a'), auth('b')
    client.put('/api/state', headers=a, json={'revision':0,'items':{'x':1}})
    assert client.get('/api/state', headers=b).json() == {'revision':0,'items':{}}
