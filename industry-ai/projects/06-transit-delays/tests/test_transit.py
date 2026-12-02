from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import json
import requests
import pytest
from fastapi import HTTPException
from transit import domain,store
from ingest_source import scheduled_epoch

def create(c,owner='controller'):
 trip=c.get('/api/overview').json()['rows'][0]['trip_id'];r=c.post('/api/cases',json=dict(trip_id=trip,owner=owner,intervention='controller_review',actor='operator',note='Review the predicted schedule deviation and source age.'));assert r.status_code==201,r.text;return r.json()
def change(c,p,status,**kwargs):return c.patch('/api/cases/'+p['id'],json=dict(expected_version=p['version'],status=status,actor='controller',note='Review source predictions and document follow-up.',**kwargs))
def test_real_source_hash_idempotency_and_auth(seeded):
 d=seeded.get('/api/overview').json();assert d['event_rows']==15269 and d['schedule_matched_rows']==15204;assert d['all_vehicle_rows']==324 and d['known_occupancy_vehicles']==211;assert d['trips']==685
 r=seeded.post('/api/demo',json={'actor':'operator'}).json();assert r['duplicate'] is True;assert len(seeded.get('/api/snapshots').json())==1;assert seeded.get('/api/overview',headers={'X-Operator-Key':'bad'}).status_code==401

def test_schedule_matching_and_gtfs_time():
 d=domain.bundled();e=next(x for x in d['events'] if x['scheduled_time'] is not None);assert e['predicted_deviation_seconds']==e['predicted_time']-e['scheduled_time']
 assert scheduled_epoch('20261201','25:15:00')==int(datetime(2026,12,2,6,15,tzinfo=timezone.utc).timestamp())
 # GTFS noon-minus-twelve-hours semantics across fall-back, not ambiguous wall-clock localisation.
 assert scheduled_epoch('20261101','01:30:00')==int(datetime(2026,11,1,6,30,tzinfo=timezone.utc).timestamp())
 assert scheduled_epoch('bad','unknown') is None

def test_missing_occupancy_and_uncertainty_are_unknown(seeded):
 p=domain.bundled();assert any(v['occupancy_status'] is None for v in p['vehicles']);assert any(e['uncertainty_seconds'] is None for e in p['events'])
 d=seeded.get('/api/overview').json();unknown=next(r for r in d['rows'] if not r['occupancy_known']);assert unknown['occupancy']=='unknown' and unknown['occupancy_percentages']==[];assert any(r['crowding_review'] for r in d['rows'])
 assert all('latitude' not in v and 'longitude' not in v for v in p['vehicles'])

def test_future_predictions_and_route_filters(seeded):
 d=seeded.get('/api/overview').json();route=d['rows'][0]['route_id'];filtered=seeded.get('/api/overview',params={'route_id':route,'review_only':'true'}).json();assert all(r['route_id']==route and r['review_required'] for r in filtered['rows']);assert all(d['feed_timestamp']<=r['next_prediction']<=d['feed_timestamp']+10800 for r in d['rows'])
 trip=seeded.get('/api/trips/'+d['rows'][0]['trip_id']).json();assert trip['events'];assert 'not an observed arrival delay' in trip['note'];assert len(d['canceled_trips'])==2

def test_lifecycle_outcome_snapshot_and_exports(seeded):
 p=create(seeded);original=p['snapshot_id'];assert change(seeded,p,'resolved').status_code==409
 p=change(seeded,p,'assigned').json();p=change(seeded,p,'in_progress').json();assert change(seeded,p,'resolved').status_code==422
 p=change(seeded,p,'resolved',outcome='follow_up').json();assert change(seeded,p,'assigned').status_code==409
 report=seeded.get('/api/cases/'+p['id']+'/export').json();assert len(report['audit'])==4 and report['case']['snapshot_id']==original;assert report['case']['scenario']['trip']['snapshot_id']==original
 assert seeded.get('/api/export/cases.csv').status_code==200

def test_duplicate_trip_case_and_follow_up(seeded):
 p=create(seeded);r=seeded.post('/api/cases',json=dict(trip_id=p['trip_id'],owner='controller',intervention='monitor',actor='operator',note='Duplicate active request.'));assert r.status_code==409
 p=change(seeded,p,'cancelled').json();assert create(seeded)['trip_id']==p['trip_id']

def test_unassigned_case_requires_owner(seeded):
 p=create(seeded,'unassigned');assert change(seeded,p,'assigned').status_code==422;assert change(seeded,p,'assigned',owner='duty-controller').status_code==200

def test_concurrent_decision_and_persistence(seeded):
 p=create(seeded)
 with ThreadPoolExecutor(2) as pool:codes=list(pool.map(lambda _:change(seeded,p,'assigned').status_code,range(2)))
 assert sorted(codes)==[200,409];store.engine.cache_clear();assert seeded.get('/api/cases').json()[0]['version']==2

def test_failed_live_refresh_preserves_snapshot(seeded,monkeypatch):
 prior=seeded.get('/api/overview').json()['snapshot_id']
 def unavailable(*args,**kwargs):raise requests.ConnectionError('Provider unavailable')
 monkeypatch.setattr(requests,'get',unavailable);assert seeded.post('/api/refresh',json={'actor':'operator'}).status_code==503;assert seeded.get('/api/overview').json()['snapshot_id']==prior

def test_invalid_requests_safe_csv_and_not_found(seeded):
 assert seeded.post('/api/cases',json=dict(trip_id='missing',intervention='monitor',actor='operator',note='Review trip.')).status_code==404
 assert seeded.post('/api/cases',json={}).status_code==422
 p=create(seeded,'=FORMULA()');assert "'=FORMULA()" in seeded.get('/api/export/cases.csv').text
 assert seeded.get('/api/cases/missing/export').status_code==404

def test_empty_workspace_and_stale_source(client):
 assert client.get('/api/overview').status_code==409
 with pytest.raises(HTTPException):domain.snapshot('missing')
