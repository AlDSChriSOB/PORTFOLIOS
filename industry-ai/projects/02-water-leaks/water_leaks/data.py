"""Publisher snapshots only; no invented measurements or leak labels."""
from pathlib import Path
import gzip
import hashlib
import json
import datetime
import concurrent.futures
from .http import get_public
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
MD5 = {
 '2018_SCADA_Pressures.csv':'d389d8541350c19ff0bfc6b80f246d35',
 '2019_SCADA_Pressures.csv':'5ea1e46d3f2f0a89a3f98d6fd39a851d',
 '2018_SCADA_Flows.csv':'d0602c06946b46287e956f007e4264ee',
 '2019_SCADA_Flows.csv':'28fc99fdcbf80fcd26079e7fe602d6dc',
 '2018_SCADA_Levels.csv':'92a512d6749ddf66fd6d99f2bdde6cc4',
 '2019_SCADA_Levels.csv':'e5a8050bd38729e4b7648b9d52abd5b1',
 'L-TOWN.inp':'bfbb16b8b463e0576200ba6ad360f68e',
 'README.txt':'7ad5cdc2eebfe78197a3412e80d07ddc',
 'dataset_configuration.yaml':'48486401f5b4d0447023f5ce5d242c52',
}

def raw_bytes(name):
    path = DATA / name
    return path.read_bytes() if path.exists() else gzip.decompress(path.with_suffix(path.suffix+'.gz').read_bytes())

def verify():
    manifest = json.loads((DATA/'provenance.json').read_text())
    for row in manifest:
        payload = raw_bytes(row['file'])
        if hashlib.sha256(payload).hexdigest() != row['sha256']:
            raise ValueError('SHA256 mismatch: '+row['file'])
        if hashlib.md5(payload).hexdigest() != MD5[row['file']]:
            raise ValueError('Publisher MD5 mismatch: '+row['file'])
    if {r['file'] for r in manifest} != set(MD5):
        raise ValueError('Incomplete source manifest')
    return manifest

def ingest():
    DATA.mkdir(exist_ok=True)
    def fetch(name):
        url = 'https://zenodo.org/records/4017659/files/'+name+'?download=1'
        r = get_public(url, timeout=180)
        r.raise_for_status()
        if hashlib.md5(r.content).hexdigest() != MD5[name]:
            raise ValueError('Publisher checksum mismatch: '+name)
        p = DATA/name
        if name.endswith('.csv'):
            p.with_suffix('.csv.gz').write_bytes(gzip.compress(r.content, mtime=0))
        else:
            p.write_bytes(r.content)
        return dict(file=name, url=url, sha256=hashlib.sha256(r.content).hexdigest(),
                    md5=MD5[name], bytes=len(r.content),
                    retrieved_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(fetch, MD5))
    (DATA/'provenance.json').write_text(json.dumps(rows, indent=2)+'\n')
    verify()

def panel():
    """Right-closed hourly means, available at timestamp; reject missing/raw duplicate rows."""
    import io
    years=[]
    quality=[]
    for year in (2018,2019):
        parts=[]
        for kind, prefix in [('Pressures','pressure'),('Flows','flow'),('Levels','level')]:
            df=pd.read_csv(io.BytesIO(raw_bytes(f'{year}_SCADA_{kind}.csv')), sep=';', decimal=',')
            idx=pd.to_datetime(df.pop('Timestamp'))
            df.index=pd.DatetimeIndex(idx)
            expected=pd.date_range(f'{year}-01-01',f'{year}-12-31 23:55',freq='5min')
            if not df.index.equals(expected) or not np.isfinite(df.to_numpy()).all():
                raise ValueError('Incomplete/nonfinite 5-minute grid: '+kind)
            df.columns=[prefix+':'+str(c) for c in df.columns]
            parts.append(df)
        raw=pd.concat(parts,axis=1)
        hours=raw.resample('1h',label='right',closed='right').mean()
        counts=raw.iloc[:,0].resample('1h',label='right',closed='right').count()
        hours=hours.loc[counts.eq(12)]
        years.append(hours)
        quality.append(dict(year=year,raw_rows=len(raw),features=raw.shape[1],
                            full_hours=len(hours),missing_values=int(raw.isna().sum().sum())))
    all_hours=pd.concat(years)
    if all_hours.index.has_duplicates: raise ValueError('Duplicate hourly timestamps')
    # Each year's partial boundary hours are excluded. Windows are independently checked for gaps.
    return all_hours,quality

def topology():
    section=''; coords={}; pipes={}
    for line in raw_bytes('L-TOWN.inp').decode().splitlines():
        row=line.split(';')[0].strip()
        if row.startswith('['): section=row.upper(); continue
        v=row.split()
        if not v: continue
        if section=='[COORDINATES]': coords[v[0]]=[float(v[1]),float(v[2])]
        if section=='[PIPES]': pipes[v[0]]=dict(a=v[1],b=v[2],length_m=float(v[3]))
        if section in ('[PUMPS]','[VALVES]'): pipes[v[0]]=dict(a=v[1],b=v[2],length_m=0.)
    return coords,pipes

def events(year):
    """Read official leak metadata for evaluation ONLY, never passed to fitting."""
    out=[]; section=False
    for line in raw_bytes('dataset_configuration.yaml').decode().splitlines():
        if line.strip()=='leakages:': section=True; continue
        if section and line and not line.startswith(('-', ' ', '#')): break
        if section and line.startswith('- ') and ',' in line and not line.startswith('- #'):
            v=[t.strip() for t in line[2:].split(',')]
            start=pd.Timestamp(v[1]); end=pd.Timestamp(v[2])
            if start.year==year:
                out.append(dict(pipe=v[0],start=start,end=end,type=v[4],peak=pd.Timestamp(v[5])))
    return sorted(out,key=lambda r:r['start'])
