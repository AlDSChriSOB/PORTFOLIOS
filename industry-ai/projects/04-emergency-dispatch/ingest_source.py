"""Refresh an attributed, coarse hourly extract without publishing incident addresses or IDs."""
import collections,csv,gzip,hashlib,io,json
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
import requests,h3
ROOT=Path(__file__).resolve().parent
URL='https://data.seattle.gov/resource/kzjm-xkqj.json'
def main():
    params={'$select':'datetime,type,latitude,longitude','$where':"datetime >= '2025-07-01T00:00:00' AND datetime < '2025-10-01T00:00:00'",'$order':'datetime ASC','$limit':50000}
    r=requests.get(URL,params=params,timeout=120);r.raise_for_status();rows=r.json()
    if len(rows)>=50000:raise RuntimeError('Query cap reached; implement pagination before using this larger period.')
    counts=collections.Counter();missing=0
    for record in rows:
        hour=datetime.fromisoformat(record['datetime']).replace(tzinfo=ZoneInfo('America/Los_Angeles')).astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0).isoformat()
        try:
            lat,lon=float(record['latitude']),float(record['longitude'])
            if not (47.3<=lat<=47.9 and -122.6<=lon<=-122):raise ValueError()
            zone=h3.latlng_to_cell(lat,lon,6)
        except (KeyError,ValueError,TypeError):zone='unlocated';missing+=1
        counts[(hour,zone)]+=1
    out=io.StringIO();w=csv.writer(out,lineterminator='\n');w.writerow(['hour_utc','zone','calls']);w.writerows((t,z,n) for (t,z),n in sorted(counts.items()));raw=out.getvalue().encode()
    meta=json.loads((ROOT/'data/provenance.json').read_text());meta.update(source_rows=len(rows),derived_rows=len(counts),unlocated_calls=missing,source_response_sha256=hashlib.sha256(r.content).hexdigest(),derived_csv_sha256=hashlib.sha256(raw).hexdigest(),retrieved_utc=datetime.now(timezone.utc).isoformat())
    (ROOT/'data/hourly_calls.csv.gz').write_bytes(gzip.compress(raw,mtime=0));(ROOT/'data/provenance.json').write_text(json.dumps(meta,indent=2)+'\n');print({'calls':len(rows),'hour_zone_rows':len(counts)})
if __name__=='__main__':main()
