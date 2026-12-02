import json
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
from planner import data,store
SCENARIO=dict(day='2025-10-01',start_hour=8,hours=8,crews=20,service_minutes=45,target_utilization=.75)
def draft(client):
 r=client.post('/api/plans',json=dict(name='Day shift',owner='planner',actor='operator',note='Review shift assumptions.',scenario=SCENARIO));assert r.status_code==201,r.text;return r.json()
def change(client,p,status,**kwargs):return client.patch('/api/plans/'+p['id'],json=dict(expected_version=p['version'],actor='reviewer',note='Reviewed available staffing and assumptions.',status=status,**kwargs))
def test_real_data_and_privacy(client):
 r=client.get('/api/overview');assert r.status_code==200;d=r.json();assert (d['calls'],d['days'],d['zones'])==(29373,92,24)
 df,m=data.source();assert sum(df.calls)==m['source_rows'];assert set(df.columns)=={'hour_utc','zone','calls','time'};assert all(x not in json.dumps(d) for x in ['incident_number','latitude','longitude'])
def test_authentication(client):assert client.get('/api/plans',headers={'X-Operator-Key':'bad'}).status_code==401

def test_no_future_leakage_and_zero_hours(client):
 f=data.frame();issue=pd.Timestamp('2025-09-15',tz=data.TZ);fc=data.forecast('2025-09-15');assert len(fc['rows'])==24*24
 row=fc['rows'][8*24];zone=row['zone'];t=pd.Timestamp(row['time']);train=f[(f.time<issue)&(f.time>=issue-pd.Timedelta(days=56))];expected=train[(train.zone==zone)&(train.weekday==t.dayofweek)&(train.hour==t.hour)].calls.mean();assert abs(row['expected_calls']-expected)<1e-5
 assert len(f)==92*24*24;assert (f.calls==0).any();assert fc['training_end_exclusive']==issue.isoformat();assert all(r['lower']>=0 and r['lower']<=r['expected_calls']<=r['upper'] for r in fc['rows'])
def test_model_comparison(client):
 d=client.get('/api/validation').json();assert d['zone_hours']==14*24*24;assert d['model_mae']>=0 and d['last_week_mae']>=0

def test_capacity_balance_and_manual_overallocation(client):
 s=client.post('/api/scenario',json=SCENARIO).json();assert sum(r['crews'] for r in s['rows'])==20;assert s['allocated_crews']==20
 for r in s['rows']:assert r['planned_call_capacity']==round(r['crews']*8*60*.75/45,3)
 allocations={r['zone']:0 for r in s['rows']};allocations[s['rows'][0]['zone']]=21
 assert client.post('/api/scenario',json={**SCENARIO,'allocations':allocations}).status_code==422
 allocations[s['rows'][0]['zone']]=10;s2=client.post('/api/scenario',json={**SCENARIO,'allocations':allocations}).json();assert s2['unallocated_crews']==10;assert s2['uncovered_calls']>=0
 assert client.post('/api/scenario',json={**SCENARIO,'allocations':{'unknown':1}}).status_code==422

def test_invalid_assumptions(client):
 for change in [dict(day='2025-12-01'),dict(day='2025-07-02'),dict(start_hour=23,hours=8),dict(crews=0),dict(target_utilization=1),dict(service_minutes=-1),dict(day='bad')]:assert client.post('/api/scenario',json={**SCENARIO,**change}).status_code==422

def test_review_approval_export_and_immutability(client):
 p=draft(client);assert client.get('/api/plans/'+p['id']+'/manifest.csv').status_code==409
 assert change(client,p,'approved').status_code==409
 r=change(client,p,'review');assert r.status_code==200;review=r.json()
 assert change(client,p,'review').status_code==409
 assert change(client,review,'approved',scenario=SCENARIO).status_code==409
 approved=change(client,review,'approved').json();assert approved['status']=='approved'
 assert change(client,approved,'draft').status_code==409
 assert client.get('/api/plans/'+p['id']+'/manifest.csv').status_code==200
 report=client.get('/api/plans/'+p['id']+'/export').json();assert len(report['audit'])==3;assert report['plan']['scenario']['service_minutes']==45

def test_revised_draft_and_persistence(client):
 p=draft(client);p=change(client,p,'review').json();p=change(client,p,'draft',scenario={**SCENARIO,'crews':10}).json();assert p['scenario']['allocated_crews']==10
 store.engine.cache_clear();assert client.get('/api/plans').json()[0]['scenario']['allocated_crews']==10

def test_concurrent_version_check(client):
 p=draft(client)
 with ThreadPoolExecutor(2) as pool:codes=list(pool.map(lambda _:change(client,p,'review').status_code,range(2)))
 assert sorted(codes)==[200,409];assert len(client.get('/api/plans/'+p['id']+'/audit').json())==2

def test_formula_safe_manifest(client):
 p=client.post('/api/plans',json=dict(name='=FORMULA()',owner='+danger',actor='operator',note='Export handling check.',scenario=SCENARIO)).json();p=change(client,p,'review').json();p=change(client,p,'approved').json();csv=client.get('/api/plans/'+p['id']+'/manifest.csv').text;assert "'=FORMULA()" in csv and "'+danger" in csv

def test_unknown_plan_and_whitespace(client):
 assert client.get('/api/plans/absent/export').status_code==404
 assert client.post('/api/plans',json=dict(name='   ',owner='planner',actor='operator',note='Review assumptions.',scenario=SCENARIO)).status_code==422
