"""Fetch a publisher ZIP member by HTTP ranges, then take a documented real-data subset."""
from pathlib import Path
from datetime import datetime,timezone
import gzip
import hashlib
import json
import pandas as pd
from remotezip import RemoteZip

ROOT=Path(__file__).resolve().parent
URL='https://data.london.gov.uk/download/vqm0d/04feba67-f1a3-4563-98d0-f3071e3d56d1/Partitioned%20LCL%20Data.zip'
MEMBER='Small LCL Data/LCL-June2015v2_0.csv'
def build(payload,crc):
    import io
    df=pd.read_csv(io.BytesIO(payload));df.columns=[c.strip() for c in df.columns]
    df['DateTime']=pd.to_datetime(df['DateTime'])
    ids=sorted(df.LCLid.unique())[:12]
    sub=df.loc[df.LCLid.isin(ids)&df.DateTime.ge('2013-01-01')&df.DateTime.lt('2013-03-01')].copy()
    values=pd.to_numeric(sub['KWH/hh (per half hour)'].astype(str).str.strip().replace({'Null':None}),errors='raise')
    out=pd.DataFrame(dict(meter_id=sub.LCLid,timestamp=sub.DateTime.dt.tz_localize('Europe/London',ambiguous='raise',nonexistent='raise').dt.tz_convert('UTC').map(lambda t:t.isoformat()),kwh=values)).sort_values(['meter_id','timestamp'])
    csv=out.to_csv(index=False,na_rep='',float_format='%.12g').encode();(ROOT/'data').mkdir(exist_ok=True)
    (ROOT/'data/readings.csv.gz').write_bytes(gzip.compress(csv,mtime=0))
    meta=dict(publisher='UK Power Networks / Greater London Authority',catalogue='https://data.london.gov.uk/dataset/smartmeter-energy-consumption-data-in-london-households-vqm0d',
        source_url=URL,source_zip_member=MEMBER,source_member_sha256=hashlib.sha256(payload).hexdigest(),source_member_crc32=crc,
        derived_csv_sha256=hashlib.sha256(csv).hexdigest(),licence='Creative Commons Attribution, as declared by London Datastore',
        retrieved_utc=datetime.now(timezone.utc).isoformat(),source_member_rows=len(df),selected_meter_ids=ids,rows=len(out),
        subset='First 12 lexically sorted meter IDs in publisher partition 0; 2013-01-01 inclusive to 2013-03-01 exclusive.',
        transformations='Strip source headers; convert numeric energy and declared London clock to UTC; retain missing values. No measurements or outcome labels invented.',
        unit='kWh per half hour',interval_minutes=30,first_timestamp=out.timestamp.min(),last_timestamp=out.timestamp.max(),missing_values=int(out.kwh.isna().sum()),
        limitations='Historical convenience sample, not a representative live fleet. The final selected meter (MAC000016) is cut by the publisher partition boundary; its recent-data flag reflects incomplete sample coverage, not proof of a real outage. Consumption does not label theft or verified meter faults. No address or household demographic fields included.')
    (ROOT/'data/provenance.json').write_text(json.dumps(meta,indent=2)+'\n');print(json.dumps(meta,indent=2))
if __name__=='__main__':
    with RemoteZip(URL) as archive:
        info=archive.getinfo(MEMBER);payload=archive.read(MEMBER)
        build(payload,f'{info.CRC:08x}')
