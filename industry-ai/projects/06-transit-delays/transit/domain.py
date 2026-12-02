from pathlib import Path
import gzip,json,hashlib,time
from datetime import datetime,timezone
from functools import lru_cache
from collections import defaultdict,Counter
from fastapi import HTTPException
from sqlalchemy import select,insert
from . import store
ROOT=Path(__file__).resolve().parents[1]
@lru_cache(maxsize=1)
def bundled():
 raw=gzip.decompress((ROOT/'data/snapshot.json.gz').read_bytes());meta=json.loads((ROOT/'data/provenance.json').read_text())
 if hashlib.sha256(raw).hexdigest()!=meta['derived_snapshot_sha256']:raise RuntimeError('Snapshot integrity check failed.')
 return json.loads(raw)
def save_snapshot(payload):
 raw=json.dumps(payload,separators=(',',':'));id=hashlib.sha256(json.dumps(payload['meta']['hashes'],sort_keys=True).encode()).hexdigest();stamp=int(payload['meta']['trip_feed_timestamp'])
 if not payload['events'] or len(payload['events'])>250000 or len(payload['vehicles'])>10000:raise HTTPException(422,'Unexpected feed size; review before importing.')
 if any(e['uncertainty_seconds'] is not None and e['uncertainty_seconds']<0 for e in payload['events']):raise HTTPException(422,'Provider uncertainty must be nonnegative or absent.')
 with store.connection(write=True) as c:
  old=c.execute(select(store.snapshots.c.id).where(store.snapshots.c.id==id)).first()
  if old:return dict(id=id,duplicate=True,events=len(payload['events']),feed_timestamp=stamp)
  c.execute(insert(store.snapshots).values(id=id,feed_timestamp=stamp,received_utc=store.now(),payload=raw))
 return dict(id=id,duplicate=False,events=len(payload['events']),feed_timestamp=stamp)
def latest():
 with store.connection() as c:row=c.execute(select(store.snapshots).order_by(store.snapshots.c.feed_timestamp.desc(),store.snapshots.c.received_utc.desc()).limit(1)).mappings().first()
 if row is None:raise HTTPException(409,'Load the attributed demonstration snapshot or refresh the provider feeds first.')
 return row['id'],json.loads(row['payload'])
def snapshot(id):
 with store.connection() as c:r=c.execute(select(store.snapshots).where(store.snapshots.c.id==id)).mappings().first()
 if r is None:raise HTTPException(404,'Snapshot not found.')
 return json.loads(r['payload'])
def summaries(payload):
 reference=payload['meta']['trip_feed_timestamp'];events=defaultdict(list);vehicle_trips=defaultdict(list)
 for v in payload['vehicles']:
  if v['trip_id']:vehicle_trips[v['trip_id']].append(v)
 for event in payload['events']:
  if reference<=event['predicted_time']<=reference+3*3600:events[event['trip_id']].append(event)
 result=[]
 for trip,rows in events.items():
  rows.sort(key=lambda r:r['stop_sequence']);deviations=[r['predicted_deviation_seconds'] for r in rows if r['predicted_deviation_seconds'] is not None];vs=vehicle_trips[trip]
  # Never interpret missing occupancy as empty; retain every reported vehicle in the trip drilldown.
  observed=[v for v in vs if v['occupancy_status'] is not None or v['occupancy_percentage'] is not None];crowded=any(v['occupancy_status'] in ['STANDING_ROOM_ONLY','CRUSHED_STANDING_ROOM_ONLY','FULL','NOT_ACCEPTING_PASSENGERS'] or (v['occupancy_percentage'] is not None and v['occupancy_percentage']>=80) for v in observed)
  max_delay=max(deviations) if deviations else None;occupancy=' / '.join(sorted({v['occupancy_status'] or 'percentage only' for v in observed})) or 'unknown';stale=any(v['timestamp'] is None or abs(reference-v['timestamp'])>180 for v in vs)
  result.append(dict(trip_id=trip,route_id=rows[0]['route_id'],route_name=rows[0]['route_name'],next_stop=rows[0]['stop_name'],next_event_type=rows[0]['event_type'],next_prediction=rows[0]['predicted_time'],next_uncertainty_seconds=rows[0]['uncertainty_seconds'],max_predicted_lateness_seconds=max_delay,downstream_change_seconds=deviations[-1]-deviations[0] if len(deviations)>=2 else None,occupancy=occupancy,occupancy_known=bool(observed),occupancy_percentages=[v['occupancy_percentage'] for v in observed if v['occupancy_percentage'] is not None],crowding_review=crowded,vehicle_feed_stale=stale,review_required=(max_delay is not None and max_delay>=300) or crowded or stale,event_count=len(rows),priority=min(100,round(max(0,max_delay or 0)/60*3)+(40 if crowded else 0)+(10 if stale else 0))))
 result.sort(key=lambda r:(-r['priority'],r['trip_id']));return result

def overview(route_id=None,review_only=False):
 id,p=latest();rows=summaries(p);selected=[r for r in rows if (not route_id or r['route_id']==route_id) and (not review_only or r['review_required'])];meta=p['meta'];now=int(time.time());age=now-meta['trip_feed_timestamp']
 with store.connection() as c:count=len(list(c.execute(select(store.snapshots.c.id))))
 return dict(snapshot_id=id,feed_timestamp=meta['trip_feed_timestamp'],source_age_seconds=age,source_stale=age>180,display_mode='Recorded source snapshot; source age is measured against the current clock.',trips=len(rows),displayed_trips=len(selected),review_trips=sum(r['review_required'] for r in rows),occupancy_known_trips=sum(r['occupancy_known'] for r in rows),known_occupancy_vehicles=meta['occupancy_reported'],all_vehicle_rows=meta['vehicle_rows'],event_rows=meta['event_rows'],schedule_matched_rows=meta['schedule_matched_rows'],canceled_trips=p['canceled_trips'],snapshots=count,routes=sorted({r['route_id'] for r in rows}),rows=selected,source=meta)
def trip(id):
 sid,p=latest();rows=[e for e in p['events'] if e['trip_id']==id];vehicles=[v for v in p['vehicles'] if v['trip_id']==id]
 if not rows:raise HTTPException(404,'Trip not found in the selected source snapshot.')
 return dict(snapshot_id=sid,trip_id=id,events=sorted(rows,key=lambda r:r['stop_sequence']),vehicles=vehicles,note='Arrival/departure times are provider predictions. Schedule deviation is not an observed arrival delay; uncertainty is a publisher field, not verified confidence coverage. Downstream differences describe predictions, not causal propagation.')
