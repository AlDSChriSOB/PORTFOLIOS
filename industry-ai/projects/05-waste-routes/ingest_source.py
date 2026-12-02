"""Reproduce the council extract; accept updates explicitly and refresh routing separately."""
import argparse,collections,csv,gzip,hashlib,io,json
from pathlib import Path
from datetime import datetime,timezone
import requests
ROOT=Path(__file__).resolve().parent

def derive(raw):
 groups=collections.defaultdict(list);features=json.loads(raw)['features']
 for f in features:
  r=f['properties'];groups[(str(r['serialNumber']),r['timestamp'])].append(f)
 rows=[];bins={};conflicts=[]
 for (id,day),fs in sorted(groups.items()):
  fills={f['properties']['latestFullness'] for f in fs};thresholds={f['properties']['fullnessThreshold'] for f in fs}
  if len(fills)>1 or len(thresholds)>1:conflicts.append(dict(bin_id=id,date=day,rows=len(fs)));continue
  f=fs[0];r=f['properties'];lon,lat=f['geometry']['coordinates'][:2]
  if r['latestFullness'] not in [0,2,4,6,8,10] or r['fullnessThreshold'] not in [6,8]:raise ValueError('Unexpected provider fullness unit; review the schema.')
  bins[id]=dict(bin_id=id,description=r['description'].strip(),latitude=lat,longitude=lon);rows.append(dict(bin_id=id,date=day,fill_level=r['latestFullness'],threshold=r['fullnessThreshold'],reason=r['reason']))
 def encoded(items):
  out=io.StringIO();w=csv.DictWriter(out,fieldnames=list(items[0]),lineterminator='\n');w.writeheader();w.writerows(items);return out.getvalue().encode()
 return encoded(rows),encoded(list(bins.values())),dict(source_rows=len(features),daily_rows=len(rows),bins=len(bins),duplicate_extra_rows=len(features)-len(groups),excluded_conflicting_keys=conflicts,first_date=min(r['date'] for r in rows),last_date=max(r['date'] for r in rows))

def refresh_matrix(bins_raw):
 bins=list(csv.DictReader(io.StringIO(bins_raw.decode())));coords=';'.join(r['longitude']+','+r['latitude'] for r in bins);r=requests.get('https://router.project-osrm.org/table/v1/driving/'+coords,params={'annotations':'distance,duration'},timeout=90);r.raise_for_status();d=r.json()
 if d.get('code')!='Ok':raise RuntimeError('Road matrix not available; do not substitute straight-line estimates.')
 artifact=dict(provider='OSRM public demonstration routing service, OpenStreetMap road network',attribution='© OpenStreetMap contributors, ODbL; routing data provided by OSRM demonstration service',source_url=r.url,retrieved_utc=datetime.now(timezone.utc).isoformat(),bin_ids=[x['bin_id'] for x in bins],distances_m=d['distances'],durations_s=d['durations'],snap_distances_m=[x['distance'] for x in d['sources']],limitations='Driving road-network matrix, not a surveyed waste-vehicle route. No live traffic, truck height/weight limits, stopping legality or service time is represented. Snap distances must be reviewed.')
 return (json.dumps(artifact,separators=(',',':'))+'\n').encode()

def main():
 p=argparse.ArgumentParser();p.add_argument('--source-file',type=Path);p.add_argument('--accept-source-update',action='store_true');p.add_argument('--refresh-road-matrix',action='store_true');a=p.parse_args();meta=json.loads((ROOT/'data/provenance.json').read_text())
 if a.source_file:raw=a.source_file.read_bytes()
 else:r=requests.get(meta['source_url'],timeout=120);r.raise_for_status();raw=r.content
 digest=hashlib.sha256(raw).hexdigest()
 if digest!=meta['source_sha256'] and not a.accept_source_update:raise RuntimeError('Provider content changed. Review the update before using --accept-source-update.')
 history,bins,stats=derive(raw)
 if not a.accept_source_update:
  assert hashlib.sha256(history).hexdigest()==meta['history_csv_sha256'];assert hashlib.sha256(bins).hexdigest()==meta['bins_csv_sha256']
 matrix_raw=refresh_matrix(bins) if a.refresh_road_matrix else (ROOT/'data/road_matrix.json').read_bytes()
 matrix=json.loads(matrix_raw);ids={r['bin_id'] for r in csv.DictReader(io.StringIO(bins.decode()))}
 if ids!=set(matrix['bin_ids']):raise RuntimeError('Bin IDs changed: refresh the road matrix before releasing this data update.')
 if bins!=(ROOT/'data/bins.csv').read_bytes() and not a.refresh_road_matrix:raise RuntimeError('Bin metadata changed: refresh routing before accepting the source update.')
 meta.update(stats,source_sha256=digest,history_csv_sha256=hashlib.sha256(history).hexdigest(),bins_csv_sha256=hashlib.sha256(bins).hexdigest(),road_matrix_sha256=hashlib.sha256(matrix_raw).hexdigest(),retrieved_utc=datetime.now(timezone.utc).isoformat())
 # All validation and network work precede writes. Refresh a stopped application, then restart it.
 pending={'fill_history.csv.gz':gzip.compress(history,mtime=0),'bins.csv':bins,'road_matrix.json':matrix_raw,'provenance.json':(json.dumps(meta,indent=2)+'\n').encode()}
 for name,content in pending.items():
  target=ROOT/'data'/name;temp=target.with_suffix(target.suffix+'.tmp');temp.write_bytes(content);temp.replace(target)
 print(stats)
if __name__=='__main__':main()
