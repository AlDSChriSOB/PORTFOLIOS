from concurrent.futures import ThreadPoolExecutor
import json
from collection import domain,store
ROUTE=dict(bin_ids=['1511200','1511203','1511220'],depot_id='1510830',vehicles=2,max_stops=3,service_minutes=5,max_minutes=240)
def draft(c,**kwargs):
 r=c.post('/api/plans',json=dict(name='Wyndham collection run',owner='crew team',actor='operator',note='Review measured readiness and constraints.',route={**ROUTE,**kwargs}));assert r.status_code==201,r.text;return r.json()
def change(c,p,status,**kwargs):return c.patch('/api/plans/'+p['id'],json=dict(expected_version=p['version'],status=status,actor='supervisor',note='Checked demonstration route and collection arrangements.',**kwargs))
def assign(c,p):return change(c,p,'assigned',access_checked=True,streams_checked=True,readiness_checked=True).json()
def test_real_source_and_duplicate_audit(client):
 d=client.get('/api/overview').json();assert d['bins']==33 and d['observations']==30657;assert d['collection_candidates']==3 and d['needs_review']==2;assert d['source']['source_rows']==31427;assert len(d['source']['excluded_conflicting_keys'])==2
 assert client.get('/api/bins/1511200').json()[-1]['fill_level']==8
 assert '0–10' in d['source']['fill_unit'];assert client.get('/api/bins/unknown').status_code==404

def test_alert_stale_and_missing_dates_not_zero(client):
 d=client.get('/api/overview').json();rows={x['bin_id']:x for x in d['rows']};assert rows['1511202']['review_status']=='stale';assert rows['1511215']['review_status']=='alert';assert rows['1510830']['review_status']=='monitor';assert rows['1510830']['provider_reason']=='NOT_READY'
 assert client.get('/api/overview?as_of=2030-01-01').status_code==422

def test_auth(client):assert client.get('/api/plans',headers={'X-Operator-Key':'bad'}).status_code==401

def test_real_road_route_exactly_once_and_limits(client):
 r=client.post('/api/routes/preview',json=ROUTE);assert r.status_code==200,r.text;s=r.json();assert sorted(x['bin_id'] for r in s['routes'] for x in r['stops'])==sorted(ROUTE['bin_ids']);assert all(len(r['stops'])<=3 and r['planned_minutes']<=240 for r in s['routes']);assert s['total_distance_m']>0;assert 'router.project-osrm.org' in s['matrix_source']

def test_no_silent_stop_drop(client):
 for edit in [dict(vehicles=1,max_stops=2),dict(bin_ids=['1511200','1511200']),dict(depot_id='1511200'),dict(bin_ids=['invalid']),dict(max_minutes=10,service_minutes=60)]:assert client.post('/api/routes/preview',json={**ROUTE,**edit}).status_code==422

def test_forecast_check_is_forward_only(client):
 f=client.get('/api/forecast-check').json();assert f['rows']>500 and f['median7_mae']>=0 and f['last_reading_mae']>=0
 d,b,m,meta=domain.source();o=domain.overview('2021-04-01');r=next(x for x in o['rows'] if x['bin_id']=='1511200');prior=d[(d.bin_id=='1511200')&(d.date<='2021-04-01')].sort_values('date').tail(7);assert r['next_report_median']==float(prior.fill_level.median())

def test_full_collection_lifecycle_with_missed_stop(client):
 p=draft(client);assert client.get('/api/plans/'+p['id']+'/manifest.csv').status_code==409;assert change(client,p,'assigned').status_code==422
 p=assign(client,p);assert p['status']=='assigned';assert client.get('/api/plans/'+p['id']+'/manifest.csv').status_code==200
 p=change(client,p,'in_progress').json();assert change(client,p,'completed').status_code==422
 for i,id in enumerate(ROUTE['bin_ids']):
  r=client.patch('/api/plans/'+p['id']+'/stops/'+id,json=dict(expected_version=p['version'],status='missed' if i==0 else 'collected',actor='collector',note='Blocked access; follow up.' if i==0 else 'Collection recorded in demonstration workflow.'));assert r.status_code==200,r.text;p=r.json()
 p=change(client,p,'completed').json();assert p['scenario']['completed_stops']==2 and p['scenario']['missed_stops']==1
 assert change(client,p,'assigned').status_code==409
 report=client.get('/api/plans/'+p['id']+'/export').json();assert len(report['audit'])==7;assert report['plan']['status']=='completed';assert domain.history('1511200')[-1]['fill_level']==8

def test_concurrent_plan_update(client):
 p=draft(client)
 with ThreadPoolExecutor(2) as pool:codes=list(pool.map(lambda _:change(client,p,'assigned',access_checked=True,streams_checked=True,readiness_checked=True).status_code,range(2)))
 assert sorted(codes)==[200,409]

def test_stop_state_and_persistence(client):
 p=draft(client);body=dict(expected_version=1,status='collected',actor='operator',note='Not started yet.')
 assert client.patch('/api/plans/'+p['id']+'/stops/1511200',json=body).status_code==409
 p=assign(client,p);store.engine.cache_clear();assert client.get('/api/plans').json()[0]['status']=='assigned'

def test_invalid_requests_and_formula_safe_export(client):
 assert client.post('/api/plans',json={}).status_code==422
 r=client.post('/api/plans',json=dict(name='=FORMULA()',owner='+collector',actor='operator',note='Export review check.',route=ROUTE));p=assign(client,r.json());s=client.get('/api/plans/'+p['id']+'/manifest.csv').text;assert "'=FORMULA()" in s and "'+collector" in s
