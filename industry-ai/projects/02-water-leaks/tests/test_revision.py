import copy
import hashlib
import json
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from water_leaks.api import app
from water_leaks.data import ROOT,panel,events,topology
from water_leaks.revision import features,scores,Episodes,detect
from water_leaks.evaluate import evaluate

@pytest.fixture(scope='module')
def conf():return json.loads((ROOT/'models/revision.json').read_text())

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('OPS_DB_PATH',str(tmp_path/'ops.sqlite'))
    monkeypatch.delenv('DATABASE_URL',raising=False)
    monkeypatch.delenv('OPERATOR_TOKEN',raising=False)
    return TestClient(app)


def test_revision_uses_only_historical_selection(conf):
    s=json.loads((ROOT/'results/revision/selection.json').read_text())
    assert s['config_sha256']==hashlib.sha256((ROOT/'models/revision.json').read_bytes()).hexdigest()
    assert len(s['candidates'])==18
    assert conf['noise_fit_end']<'2018-04-01' and conf['selection_period'].endswith('2018-12-31')
    assert 'retrospective' in conf['evaluation_status']
    assert all(f['end_exclusive']<='2019-01-01' for c in s['candidates'] for f in c['folds'])


def test_future_measurements_do_not_change_earlier_scores(conf):
    f,_=panel();f=f.iloc[:1500].copy()
    original=features(f,conf['noise_scale'])
    altered=f.copy();altered.iloc[1200:]+=1000
    changed=features(altered,conf['noise_scale'])
    np.testing.assert_allclose(original.iloc[:1200],changed.iloc[:1200],equal_nan=True)


def test_stream_context_matches_offline_endpoint(conf):
    f,_=panel();end=f.index.get_indexer([pd.Timestamp('2019-03-01 12:00')])[0]
    full=scores(features(f.iloc[:end+1],conf['noise_scale']),conf,conf['method'])[-1]
    live=scores(features(f.iloc[end-899:end+1],conf['noise_scale']),conf,conf['method'])[-1]
    np.testing.assert_allclose(live,full,rtol=1e-10,atol=1e-10)


def test_episodes_require_recovery_before_repeating(conf):
    c={**conf,'persistence_hours':3,'threshold':3.}
    state=Episodes(c);rows=[];t=pd.Timestamp('2020-01-01');signal=np.zeros(33);signal[0]=4
    for i in range(200):rows+=state.step(t+pd.Timedelta(hours=i),signal)
    assert len(rows)==1
    for i in range(200,212):assert state.step(t+pd.Timedelta(hours=i),np.zeros(33))==[]
    for i in range(212,215):rows+=state.step(t+pd.Timedelta(hours=i),signal)
    assert len(rows)==2


def test_topology_suppresses_nearby_simultaneous_reports(conf):
    dist=np.array(conf['distances_m']);np.fill_diagonal(dist,np.inf);a,b=np.unravel_index(dist.argmin(),dist.shape)
    assert dist[a,b]<=600
    c={**conf,'persistence_hours':1};state=Episodes(c);row=np.zeros(33);row[a]=10;row[b]=9
    found=state.step(pd.Timestamp('2020-01-01'),row)
    assert len(found)==1 and found[0]['sensor']==c['pressure_sensors'][a]


def test_revised_metrics_reproduce_from_saved_sensor_scores(conf):
    s=pd.read_csv(ROOT/'results/revision/sensor_scores.csv.gz',index_col=0,parse_dates=True,float_precision='round_trip')
    aa=[a for a in detect(s.to_numpy(),s.index,conf) if a['time'].year==2019]
    c,p=topology();m=json.loads((ROOT/'results/revision/metrics.json').read_text())['topology_change_detector']
    assert evaluate(aa,events(2019),c,p)==m['temporal_onset']
    assert evaluate(aa,events(2019),c,p,spatial_limit=300)==m['spatial_300m_onset']


def test_demo_is_idempotent_and_survives_new_client(client):
    n=len(json.loads((ROOT/'results/revision/alerts.json').read_text()))
    assert client.post('/operations/demo').json()['created']==n
    assert client.post('/operations/demo').json()['created']==0
    assert len(TestClient(app).get('/operations/incidents').json())==n
    assert client.get('/operations/summary').json()['counts']['new']==n


def test_status_lifecycle_audit_and_stale_version(client):
    client.post('/operations/demo');row=client.get('/operations/incidents').json()[0]
    path='/operations/incidents/'+row['id'];body=dict(expected_version=1,actor='inspector',note='Checked sensor record',status='resolved')
    assert client.patch(path,json=body).status_code==409
    for version,status in [(1,'acknowledged'),(2,'investigating'),(3,'resolved')]:
        r=client.patch(path,json={**body,'expected_version':version,'status':status});assert r.status_code==200,r.text
    assert r.json()['version']==4
    assert client.patch(path,json={**body,'expected_version':3}).status_code==409
    assert len(client.get(path+'/audit').json())==4
    exported=client.get('/operations/export').json();assert exported['audit'][-1]['new_status']=='resolved'
    assert client.post('/operations/demo').json()['created']==0
    assert client.get('/operations/incidents?status=resolved').json()[0]['id']==row['id']


def test_optional_operator_key_guards_reads_and_mutations(client,monkeypatch):
    monkeypatch.setenv('OPERATOR_TOKEN','local-test-key')
    assert client.get('/operations/summary').status_code==401
    assert client.get('/operations/export').status_code==401
    assert client.post('/operations/demo').status_code==401
    assert client.post('/operations/demo',headers={'X-Operator-Key':'wrong'}).status_code==401
    assert client.post('/operations/demo',headers={'X-Operator-Key':'local-test-key'}).status_code==200


def reading():
    x=json.loads((ROOT/'results/request.json').read_text())
    return dict(source_id='test-observed',timestamp=x['timestamps'][-1],sensors=x['sensors'],values=x['values'][-1])


def test_hourly_ingestion_warmup_idempotence_conflicts_and_gaps(client):
    r=reading();first=client.post('/operations/ingest',json=r)
    assert first.status_code==200,first.text
    assert first.json()['status']=='warming_up' and first.json()['incident_ids']==[]
    assert client.post('/operations/ingest',json=r).json()['duplicate'] is True
    bad=copy.deepcopy(r);bad['values'][0]+=1
    assert client.post('/operations/ingest',json=bad).status_code==409
    old={**r,'timestamp':str(pd.Timestamp(r['timestamp'])-pd.Timedelta(hours=1))}
    assert client.post('/operations/ingest',json=old).status_code==409
    future={**r,'timestamp':'2030-01-01 00:00:00'}
    result=client.post('/operations/ingest',json=future)
    assert result.status_code==200 and result.json()['history_hours']==1
    assert client.get('/operations/summary').json()['observations']==2

@pytest.mark.parametrize('fault',['order','size','negative','date','offset','extra'])
def test_ingestion_rejects_bad_schema(client,fault):
    r=reading()
    if fault=='order':r['sensors'].reverse()
    if fault=='size':r['values'].pop()
    if fault=='negative':r['values'][0]=-1
    if fault=='date':r['timestamp']='not-a-timestamp'
    if fault=='offset':r['timestamp']+='Z'
    if fault=='extra':r['leak_label']=1
    assert client.post('/operations/ingest',json=r).status_code==422


def test_field_source_is_not_misrepresented_as_independent_validation():
    audit=json.loads((ROOT/'results/revision/field_data_audit.json').read_text())
    assert audit['rows']==8737 and audit['features']==18
    assert audit['eligible_for_independent_raw_pressure_validation'] is False
    assert len(audit['reasons'])>=4
    manifest=json.loads((ROOT/'data/field-derived/provenance.json').read_text())
    for r in manifest:
        assert hashlib.sha256((ROOT/'data/field-derived'/r['file']).read_bytes()).hexdigest()==r['sha256']

def test_operator_decisions_require_meaningful_notes(client):
    client.post('/operations/demo');row=client.get('/operations/incidents').json()[0]
    r=client.patch('/operations/incidents/'+row['id'],json=dict(status='acknowledged',expected_version=1,actor='operator',note='   '))
    assert r.status_code==422

def test_v2_interface_exposes_units_and_evidence_status(client):
    m=client.get('/v2/model').json()
    assert m['units']=={'pressure':'m','flow':'m3/h','level':'m'}
    assert 'retrospective' in m['evaluation_status'] and m['history_capacity_hours']==900

def test_scored_ingestion_and_episode_state_survive_client_restart(client):
    from water_leaks.operations import connection
    f,_=panel();cfg=json.loads((ROOT/'models/revision.json').read_text())
    alerts=json.loads((ROOT/'results/revision/alerts.json').read_text())
    t=next(pd.Timestamp(a['time']) for a in alerts if pd.Timestamp(a['time']).month>=3)
    end=f.index.get_indexer([t])[0];pre=f.iloc[end-904:end-5]
    assert len(pre)==899
    with connection() as c:
        c.executemany('INSERT INTO telemetry VALUES (?,?,?,?,?)',[("test-observed",str(clock),json.dumps(row.to_list()),'fixture','{}') for clock,row in pre.iterrows()])
    stored_scores=pd.read_csv(ROOT/'results/revision/sensor_scores.csv.gz',index_col=0,parse_dates=True)
    outcomes=[]
    for offset in range(end-5,end+1):
        request=dict(source_id='test-observed',timestamp=str(f.index[offset]),sensors=list(f.columns),values=f.iloc[offset].to_list())
        current=TestClient(app) if offset==end else client
        response=current.post('/operations/ingest',json=request)
        assert response.status_code==200,response.text
        result=response.json();assert result['status']=='scored'
        assert result['score']==pytest.approx(stored_scores.loc[f.index[offset]].max(),rel=2e-6)
        outcomes.append(result)
    assert all(not r['incident_ids'] for r in outcomes[:5])
    assert outcomes[-1]['incident_ids']
    assert client.get('/operations/summary').json()['observations']==905


def test_revision_manifest_binds_model_protocol_and_results():
    manifest=json.loads((ROOT/'results/revision/checksums.json').read_text())
    assert 'V2_PROTOCOL.md' in manifest and 'models/revision.json' in manifest
    for path,digest in manifest.items():assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==digest,path

def test_bootstrap_does_not_credit_other_sensors_at_the_same_time():
    from water_leaks.revision import bootstrap
    t=pd.Timestamp('2019-01-16 00:00')
    metrics={'example':{'temporal_onset':{'matches':[{'alert':str(t),'sensor':'n1','pipe':'p523'}]}}}
    rows={'example':[dict(time=t,sensor='n1',score=4),dict(time=t,sensor='n4',score=5)]}
    interval=bootstrap(metrics,rows,draws=1000)['example']['precision_95pct']
    assert interval[1]==.5
