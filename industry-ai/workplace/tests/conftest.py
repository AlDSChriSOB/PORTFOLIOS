import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from workplace import config,db
from workplace.api import app

@pytest.fixture
def client(tmp_path,monkeypatch):
    project=config.root()
    if not (project/'data/provenance.json').exists():project=Path(__file__).resolve().parents[1]
    monkeypatch.setenv('APP_ROOT',str(project));monkeypatch.setenv('APP_KIND','meter');monkeypatch.setenv('APP_TOKEN','verification-key')
    url=os.getenv('TEST_DATABASE_URL')
    if url:
        if not url.split('?')[0].endswith('_test'):raise RuntimeError('TEST_DATABASE_URL must name a disposable *_test database.')
        monkeypatch.setenv('DATABASE_URL',url)
        with db.connection(write=True) as c:
            for table in reversed(db.metadata.sorted_tables):c.execute(table.delete())
    else:monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(tmp_path/'workspace.sqlite'))
    with TestClient(app,headers={'X-Operator-Key':'verification-key'}) as c:yield c
    if url:
        with db.connection(write=True) as c:
            for table in reversed(db.metadata.sorted_tables):c.execute(table.delete())

@pytest.fixture
def imported(client):
    r=client.post('/api/demo',json={'actor':'operator'});assert r.status_code==200,r.text
    return client
