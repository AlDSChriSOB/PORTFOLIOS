import copy
import gzip
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
import pytest
from workplace import config,db
from workplace.api import app


def test_real_source_hash_and_demo_import(imported):
    meta=json.loads((config.root()/'data/provenance.json').read_text())
    payload=gzip.decompress((config.root()/'data/readings.csv.gz').read_bytes())
    assert hashlib.sha256(payload).hexdigest()==meta['derived_csv_sha256']
    result=imported.get('/api/overview').json()
    assert result['readings']==31872 and result['meters']==12
    assert result['as_of'].startswith('2013-03-01')
    assert imported.post('/api/demo',json={'actor':'operator'}).json()['duplicate_import'] is True
    assert imported.get('/api/overview').json()['readings']==31872


def test_authentication_guards_data_and_mutations(client):
    c=TestClient(app)
    assert c.get('/health').status_code==200
    assert c.get('/api/info').json()['auth_enabled'] is True
    assert c.get('/api/overview').status_code==401
    assert c.post('/api/demo',json={'actor':'operator'}).status_code==401
    assert c.get('/api/export/audit.json').status_code==401


def test_atomic_import_conflicts_and_missing_values(client):
    body=dict(csv_text='meter_id,timestamp,kwh\nM1,2013-01-01T00:00:00Z,1\nM1,2013-01-01T00:30:00Z,\n',source='Test fixture',timezone='UTC',actor='operator')
    r=client.post('/api/imports',json=body);assert r.status_code==200,r.text
    assert r.json()['inserted']==2
    assert client.get('/api/meters/M1').json()['latest'][1]['kwh'] is None
    conflict={**body,'csv_text':'meter_id,timestamp,kwh\nM2,2013-01-01T00:00:00Z,2\nM1,2013-01-01T00:00:00Z,9\n'}
    assert client.post('/api/imports',json=conflict).status_code==409
    assert client.get('/api/meters/M2').status_code==404
    assert client.get('/api/overview').json()['readings']==2

@pytest.mark.parametrize('csv',[
 'meter_id,timestamp,kwh\nM1,2013-01-01T00:00:00Z,-1',
 'meter_id,timestamp,kwh\nM1,2013-01-01T00:00:00Z,NaN',
 'meter_id,timestamp,kwh\nM1,2013-01-01T00:15:00Z,1',
 'meter_id,timestamp,kwh\n=BAD,2013-01-01T00:00:00Z,1',
 'meter_id,timestamp,kwh\nM1,2013-01-01T00:00:00Z,1\nM1,2013-01-01T00:00:00Z,2',
 'meter_id,reading\nM1,1'])
def test_invalid_import_leaves_no_partial_data(client,csv):
    r=client.post('/api/imports',json=dict(csv_text=csv,source='Test fixture',timezone='UTC',actor='operator'))
    assert r.status_code in [409,422]
    assert client.get('/api/overview').json()['readings']==0


def test_dst_ambiguity_requires_explicit_offset(client):
    body=dict(csv_text='meter_id,timestamp,kwh\nM1,2013-10-27T01:00:00,1',source='DST fixture',timezone='Europe/London',actor='operator')
    assert client.post('/api/imports',json=body).status_code==422
    body['csv_text']='meter_id,timestamp,kwh\nM1,2013-10-27T01:00:00+01:00,1\nM1,2013-10-27T01:00:00+00:00,2'
    assert client.post('/api/imports',json=body).status_code==200
    day=client.get('/api/meters/M1').json()['daily'][0]
    assert day['expected']==50 and day['valid']==2


def test_full_inspection_lifecycle_and_follow_up(imported):
    meter=imported.get('/api/overview').json()['ranked'][0]['meter_id']
    request=dict(asset_id=meter,reason='Routine inspection requested',priority=60,actor='supervisor')
    row=imported.post('/api/workorders',json=request).json();identity=row['id']
    assert row['status']=='open'
    assert imported.post('/api/workorders',json=request).status_code==409
    base=dict(expected_version=1,status='assigned',actor='supervisor',note='Assign the morning inspection.')
    assert imported.patch('/api/workorders/'+identity,json=base).status_code==422
    row=imported.patch('/api/workorders/'+identity,json={**base,'assignee':'inspection-team'}).json();assert row['version']==2
    assert imported.patch('/api/workorders/'+identity,json={**base,'assignee':'other'}).status_code==409
    row=imported.patch('/api/workorders/'+identity,json={**base,'expected_version':2,'status':'in_progress'}).json();assert row['version']==3
    assert imported.patch('/api/workorders/'+identity,json={**base,'expected_version':3,'status':'completed'}).status_code==422
    r=imported.patch('/api/workorders/'+identity,json={**base,'expected_version':3,'status':'completed','outcome':'no_issue','note':'Inspection completed; no issue recorded.'})
    assert r.status_code==200 and r.json()['version']==4
    assert len(imported.get('/api/audit?entity_id='+identity).json())==4
    assert imported.patch('/api/workorders/'+identity,json={**base,'expected_version':4,'status':'open'}).status_code==409
    assert imported.post('/api/workorders',json=request).status_code==201
    assert imported.get('/api/report').json()['completed_outcomes']['no_issue']==1


def test_concurrent_duplicate_inspections_are_prevented(imported):
    meter=imported.get('/api/overview').json()['ranked'][0]['meter_id']
    request=dict(asset_id=meter,reason='Concurrent inspection fixture',actor='supervisor')
    def create(_):return imported.post('/api/workorders',json=request).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:codes=sorted(pool.map(create,range(2)))
    assert codes==[201,409]


def test_rules_and_capacity_are_versioned(imported):
    r=imported.get('/api/settings').json();assert r['version']==0
    rules=r['rules'];rules['inspection_budget']=2
    body=dict(expected_version=0,rules=rules,actor='supervisor',note='Limit inspections to two available slots.')
    changed=imported.patch('/api/settings',json=body)
    assert changed.status_code==200,changed.text
    assert changed.json()['version']==1
    assert imported.patch('/api/settings',json=body).status_code==409
    assert len(imported.get('/api/overview').json()['recommended'])<=2


def test_export_escapes_spreadsheet_formulas(imported):
    meter=imported.get('/api/overview').json()['ranked'][0]['meter_id']
    r=imported.post('/api/workorders',json=dict(asset_id=meter,reason='=HYPERLINK("https://example.invalid")',actor='operator'))
    assert r.status_code==201
    data=imported.get('/api/export/workorders.csv').text
    assert "'=HYPERLINK" in data
    exported=imported.get('/api/export/audit.json').json();assert exported['audit'] and exported['workorders']


def test_state_survives_new_client_and_missing_order_is_404(imported):
    assert TestClient(app,headers={'X-Operator-Key':'verification-key'}).get('/api/overview').json()['meters']==12
    r=imported.patch('/api/workorders/missing',json=dict(expected_version=1,status='assigned',assignee='team',actor='operator',note='Check missing record.'))
    assert r.status_code==404
