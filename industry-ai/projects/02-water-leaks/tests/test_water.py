import copy
import hashlib
import json
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from water_leaks.api import app,registry
from water_leaks.data import ROOT,verify,panel,topology,events
from water_leaks.model import windows,reconstruct,score
from water_leaks.evaluate import alerts,evaluate,distance_to_pipe,network_distances

@pytest.fixture(scope='module')
def example():return json.loads((ROOT/'results/request.json').read_text())

@pytest.fixture(scope='module')
def client():return TestClient(app)

def test_source_hashes_and_dimensions():
    assert len(verify())==9
    f,q=panel()
    assert f.shape==(17518,37)
    assert all(a['raw_rows']==105120 and a['missing_values']==0 for a in q)
    assert len(events(2019))==19
    assert set(events(2018)[0])=={'pipe','start','end','type','peak'}

def test_endpoint_means_never_use_future():
    f,_=panel()
    import io
    from water_leaks.data import raw_bytes
    raw=pd.read_csv(io.BytesIO(raw_bytes('2019_SCADA_Pressures.csv')),sep=';',decimal=',',index_col=0,parse_dates=True)
    t=pd.Timestamp('2019-02-15 12:00')
    expected=raw.loc[(raw.index>t-pd.Timedelta(hours=1))&(raw.index<=t),'n1'].mean()
    assert f.loc[t,'pressure:n1']==pytest.approx(expected)

def test_windows_reject_gaps_and_use_no_future():
    idx=pd.date_range('2019-01-01',periods=30,freq='h')
    a=np.arange(30)[:,None]
    w,i=windows(a,idx)
    assert i[0]==23 and w[0,-1,0]==23
    w2,_=windows(np.concatenate([a[:24],a[24:]+10000]),idx)
    np.testing.assert_array_equal(w[0],w2[0])
    gap=idx.copy().to_numpy();gap[24:]+=np.timedelta64(1,'h')
    _,j=windows(a,pd.DatetimeIndex(gap))
    assert list(j)==[23]

def test_alarm_persistence_cooldown_and_gap():
    idx=pd.date_range('2019-01-01',periods=52,freq='h')
    aa=alerts(np.ones(52)*2,1,['n1']*52,idx)
    assert [a['time'] for a in aa]==[idx[2],idx[26],idx[50]]
    assert alerts([2,2,2],1,['n1']*3,pd.to_datetime(['2019-01-01','2019-01-01 01:00','2019-01-01 04:00'],format='mixed'))==[]
    assert alerts([2,np.nan,2],1,['n1']*3,idx[:3])==[]

def test_one_alert_cannot_detect_two_events_and_no_preonset_credit():
    c,p=topology();start=pd.Timestamp('2019-01-01')
    ee=[dict(pipe='p523',start=start,end=start+pd.Timedelta(days=10))]*2
    aa=[dict(time=start+pd.Timedelta(hours=1),sensor='n1',score=10)]
    assert evaluate(aa,ee,c,p)['matched']==1
    aa[0]['time']=start-pd.Timedelta(hours=1)
    result=evaluate(aa,ee,c,p)
    assert result['matched']==0 and result['false_alerts']==1 and result['missed']==2

def test_spatial_metric_and_pipe_length():
    c={'a':[0,0],'b':[100,0],'c':[200,0]}
    p={'ab':dict(a='a',b='b',length_m=100),'bc':dict(a='b',b='c',length_m=100)}
    lookup,g=network_distances(c,p)
    assert distance_to_pipe('a','bc',p,lookup,g)==150
    t=pd.Timestamp('2019-01-01')
    ee=[dict(pipe='bc',start=t,end=t+pd.Timedelta(days=1))]
    aa=[dict(time=t,sensor='a',score=2)]
    assert evaluate(aa,ee,c,p,spatial_limit=100)['matched']==0
    assert evaluate(aa,ee,c,p,spatial_limit=150)['matched']==1

def test_empty_events_and_alerts():
    c,p=topology()
    m=evaluate([],[],c,p)
    assert m['matched']==0 and m['event_precision']==0 and m['median_delay_hours'] is None

def test_api_matches_recorded_model_scores(client,example):
    assert client.get('/health').status_code==200
    assert client.get('/model').json()['fit_end']<'2018-10-01'
    r=client.post('/score',json=example);assert r.status_code==200,r.text
    scores=pd.read_csv(ROOT/'results/scores.csv.gz',index_col=0,parse_dates=True)
    at=pd.Timestamp(example['timestamps'][-1])
    for name,result in r.json()['detectors'].items():
        assert result['score']==pytest.approx(scores.loc[at,name],rel=2e-6,abs=1e-6)
        assert result['triage_sensor']==scores.loc[at,name+'_sensor']

@pytest.mark.parametrize('fault',['order','count','ragged','gap','duplicate','timezone','negative','extra','minute'])
def test_api_rejects_invalid_sensor_windows(client,example,fault):
    value=copy.deepcopy(example)
    if fault=='order':value['sensors'].reverse()
    if fault=='count':value['values'].pop()
    if fault=='ragged':value['values'][0].pop()
    if fault=='gap':value['timestamps'][0]='2019-02-01 00:00:00'
    if fault=='duplicate':value['timestamps'][1]=value['timestamps'][0]
    if fault=='timezone':value['timestamps']=[t+'Z' for t in value['timestamps']]
    if fault=='negative':value['values'][0][0]=-1
    if fault=='extra':value['invented_label']=1
    if fault=='minute':value['timestamps']=[str(pd.Timestamp(t)+pd.Timedelta(minutes=1)) for t in value['timestamps']]
    assert client.post('/score',json=value).status_code==422

def test_api_rejects_nonfinite_and_no_database_silent_fallback(client,example,monkeypatch):
    raw=json.dumps(example).replace(str(example['values'][0][0]),'1e999',1)
    assert client.post('/score',content=raw,headers={'content-type':'application/json'}).status_code==422
    monkeypatch.delenv('DATABASE_URL',raising=False)
    assert client.get('/alerts').status_code==503
    assert client.get('/replay').status_code==200
    assert client.get('/replay?limit=-1').status_code==422

def test_evidence_checksums_and_metrics_accounting():
    for file,digest in json.loads((ROOT/'results/checksums.json').read_text()).items():
        assert hashlib.sha256((ROOT/file).read_bytes()).hexdigest()==digest,file
    metrics=json.loads((ROOT/'results/metrics.json').read_text())
    for result in metrics.values():
        for metric in ['temporal_onset','spatial_300m_onset']:
            m=result[metric]
            assert m['matched']+m['missed']==m['events']
            assert m['matched']+m['false_alerts']==m['alerts']
            assert len({a['alert'] for a in m['matches']})==m['matched']

def test_recompute_event_metrics_from_frozen_scores():
    scores=pd.read_csv(ROOT/'results/scores.csv.gz',index_col=0,parse_dates=True).loc['2019']
    metrics=json.loads((ROOT/'results/metrics.json').read_text())
    c,p=topology()
    for name,m in metrics.items():
        rows=alerts(scores[name].to_numpy(),m['threshold'],scores[name+'_sensor'],scores.index)
        assert evaluate(rows,events(2019),c,p)==m['temporal_onset']
        assert evaluate(rows,events(2019),c,p,spatial_limit=300)==m['spatial_300m_onset']

def test_real_context_provenance_and_no_leak_labels():
    from water_leaks.data import DATA
    for name in ['uci-water.zip','usgs-context.json']:
        receipt=json.loads((DATA/(name+'.provenance.json')).read_text())
        assert hashlib.sha256((DATA/name).read_bytes()).hexdigest()==receipt['sha256']
    uci=json.loads((ROOT/'results/uci_audit.json').read_text())
    usgs=json.loads((ROOT/'results/usgs_audit.json').read_text())
    assert uci['rows']==527 and uci['features']==38 and uci['train_end']<uci['test_start']
    assert uci['leak_detection_metrics'] is None and usgs['leak_detection_metrics'] is None
    assert usgs['observations']==672 and usgs['units']==['ft^3/s']

def test_topology_keeps_pump_and_valve_connectivity():
    c,p=topology()
    assert p['PUMP_1']==dict(a='n54',b='T1',length_m=0.)
    assert all(p[name]['length_m']==0 for name in ['PRV-1','PRV-2','PRV-3'])
    lookup,g=network_distances(c,p)
    assert distance_to_pipe('T1','PUMP_1',p,lookup,g)==0
