import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient
from transit import store
from transit.api import app
@pytest.fixture
def client(tmp_path,monkeypatch):
    url=os.getenv('TEST_DATABASE_URL')
    if url and not url.split('?')[0].endswith('_test'):raise RuntimeError('Only disposable *_test databases are permitted.')
    monkeypatch.setenv('DATABASE_URL',url or 'sqlite:///'+str(tmp_path/'planner.sqlite'));monkeypatch.setenv('APP_TOKEN','verification-key')
    if url:
        with store.connection(write=True) as c:
            for t in reversed(store.metadata.sorted_tables):c.execute(t.delete())
    with TestClient(app,headers={'X-Operator-Key':'verification-key'}) as c:yield c
    if url:
        with store.connection(write=True) as c:
            for t in reversed(store.metadata.sorted_tables):c.execute(t.delete())

@pytest.fixture
def seeded(client):
    r=client.post('/api/demo',json={'actor':'operator'});assert r.status_code==200,r.text
    return client
