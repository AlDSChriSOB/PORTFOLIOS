"""Acquire official MBTA feeds and match predictions to the published static schedule."""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import csv,io,json,gzip,hashlib,zipfile,argparse
import requests
from google.transit import gtfs_realtime_pb2 as pb
ROOT=Path(__file__).resolve().parent
BASE='https://cdn.mbta.com/'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def scheduled_epoch(service_day,clock):
 if not service_day or not clock:return None
 try:
  h,m,s=map(int,clock.split(':'));day=datetime.strptime(service_day,'%Y%m%d');noon=day.replace(hour=12,tzinfo=ZoneInfo('America/New_York'));return int((noon.astimezone(timezone.utc)-timedelta(hours=12)+timedelta(hours=h,minutes=m,seconds=s)).timestamp())
 except (ValueError,TypeError):return None

def derive(trips_raw,vehicles_raw,static_raw):
 tf=pb.FeedMessage();tf.ParseFromString(trips_raw);vf=pb.FeedMessage();vf.ParseFromString(vehicles_raw);z=zipfile.ZipFile(io.BytesIO(static_raw));tripids={e.trip_update.trip.trip_id for e in tf.entity if e.HasField('trip_update')};schedule={}
 with z.open('stop_times.txt') as file:
  for r in csv.DictReader(io.TextIOWrapper(file,encoding='utf-8-sig')):
   if r['trip_id'] in tripids:schedule[(r['trip_id'],int(r['stop_sequence']))]=r
 stops={r['stop_id']:r for r in csv.DictReader(io.StringIO(z.read('stops.txt').decode('utf-8-sig')))};routes={r['route_id']:r for r in csv.DictReader(io.StringIO(z.read('routes.txt').decode('utf-8-sig')))};feed_info=list(csv.DictReader(io.StringIO(z.read('feed_info.txt').decode('utf-8-sig'))))[0]
 vehicles=[]
 for e in vf.entity:
  if not e.HasField('vehicle'):continue
  v=e.vehicle
  vehicles.append(dict(vehicle_id=v.vehicle.id,trip_id=v.trip.trip_id,route_id=v.trip.route_id,timestamp=int(v.timestamp) if v.HasField('timestamp') else None,occupancy_status=pb.VehiclePosition.OccupancyStatus.Name(v.occupancy_status) if v.HasField('occupancy_status') else None,occupancy_percentage=int(v.occupancy_percentage) if v.HasField('occupancy_percentage') else None))
 events=[];canceled=[];matched=0
 for e in tf.entity:
  if not e.HasField('trip_update'):continue
  t=e.trip_update.trip
  if t.schedule_relationship==pb.TripDescriptor.CANCELED:canceled.append(dict(trip_id=t.trip_id,route_id=t.route_id,service_date=t.start_date));continue
  for s in e.trip_update.stop_time_update:
   if s.schedule_relationship==pb.TripUpdate.StopTimeUpdate.SKIPPED:continue
   if s.HasField('arrival') and s.arrival.HasField('time'):event=s.arrival;event_type='arrival';clock='arrival_time'
   elif s.HasField('departure') and s.departure.HasField('time'):event=s.departure;event_type='departure';clock='departure_time'
   else:continue
   st=schedule.get((t.trip_id,int(s.stop_sequence)));st=st if st and st['stop_id']==s.stop_id else None;expected=scheduled_epoch(t.start_date,st[clock]) if st else None;matched+=expected is not None
   stop=stops.get(s.stop_id,{});route=routes.get(t.route_id,{})
   events.append(dict(trip_id=t.trip_id,route_id=t.route_id,route_name=route.get('route_short_name') or route.get('route_long_name') or t.route_id,service_date=t.start_date,stop_id=s.stop_id,stop_name=stop.get('stop_name') or s.stop_id,stop_sequence=int(s.stop_sequence),event_type=event_type,predicted_time=int(event.time),scheduled_time=expected,predicted_deviation_seconds=int(event.time)-expected if expected is not None else None,uncertainty_seconds=int(event.uncertainty) if event.HasField('uncertainty') else None))
 meta=dict(provider='MassDOT / Massachusetts Bay Transportation Authority (MBTA)',licence='MassDOT Developers License Agreement, updated 13 November 2009',licence_url='https://github.com/mbta/gtfs-documentation/blob/master/developers-license-agreement.pdf',attribution='Data provided by MassDOT and MBTA. This independent application is not endorsed by or affiliated with MassDOT or MBTA.',urls=dict(trip_updates=BASE+'realtime/TripUpdates.pb',vehicle_positions=BASE+'realtime/VehiclePositions.pb',static_gtfs=BASE+'MBTA_GTFS.zip'),hashes=dict(trip_updates=sha(trips_raw),vehicle_positions=sha(vehicles_raw),static_gtfs=sha(static_raw)),trip_feed_timestamp=int(tf.header.timestamp),vehicle_feed_timestamp=int(vf.header.timestamp),static_feed_version=feed_info.get('feed_version'),event_rows=len(events),schedule_matched_rows=matched,vehicle_rows=len(vehicles),occupancy_reported=sum(v['occupancy_status'] is not None for v in vehicles),occupancy_percentage_reported=sum(v['occupancy_percentage'] is not None for v in vehicles),retrieved_utc=datetime.now(timezone.utc).isoformat(),transformations='Parse official GTFS-realtime predictions and reported occupancy. Match trip ID, stop sequence and stop ID to the captured static GTFS; convert service-day clock using GTFS noon-minus-12-hours semantics. Keep unmatched schedules and missing occupancy/uncertainty as null, never zero. Exclude precise vehicle positions and driver identity fields.',limitations='Predicted schedule deviation is not an observed arrival delay. Occupancy values are publisher-reported; missing fields mean unknown. Provider uncertainty is not a calibrated confidence interval. A frozen snapshot does not establish forecast accuracy, delay causation or passenger outcomes.')
 return dict(meta=meta,events=events,vehicles=vehicles,canceled_trips=canceled)

def main():
 p=argparse.ArgumentParser();p.add_argument('--trips-file',type=Path);p.add_argument('--vehicles-file',type=Path);p.add_argument('--static-file',type=Path);p.add_argument('--output',type=Path,default=ROOT/'data/snapshot.json.gz');a=p.parse_args()
 def content(file,url):
  if file:return file.read_bytes()
  r=requests.get(url,timeout=120);r.raise_for_status();return r.content
 result=derive(content(a.trips_file,BASE+'realtime/TripUpdates.pb'),content(a.vehicles_file,BASE+'realtime/VehiclePositions.pb'),content(a.static_file,BASE+'MBTA_GTFS.zip'));raw=(json.dumps(result,separators=(',',':'))+'\n').encode();a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_bytes(gzip.compress(raw,mtime=0));(a.output.parent/'provenance.json').write_text(json.dumps({**result['meta'],'derived_snapshot_sha256':sha(raw)},indent=2)+'\n');print({k:result['meta'][k] for k in ['event_rows','schedule_matched_rows','vehicle_rows','occupancy_reported','trip_feed_timestamp']})
if __name__=='__main__':main()
