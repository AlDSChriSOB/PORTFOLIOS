"""Checksummed, retrying open-data ingestion and timestamp-safe feature construction."""
import gzip
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd

REGIONS={'de':{'name':'Germany','latitude':'52.52,53.55','longitude':'13.405,9.993'},
         'fr':{'name':'France','latitude':'48.857,45.764','longitude':'2.352,4.836'}}
WEATHER=['temperature_2m_previous_day2','wind_speed_10m_previous_day2','shortwave_radiation_previous_day2']
FEATURES=['lag_49','lag_168','hour_sin','hour_cos','weekday','temperature','wind_speed','radiation']


def cached_json(url, path, offline=False):
    path=Path(path);meta=path.with_suffix('.provenance.json')
    if not offline:
        for attempt in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'ObiechinaGridResearch/1.0'}),timeout=60) as response:
                    raw=response.read()
                json.loads(raw)
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(gzip.compress(raw,mtime=0))
                meta.write_text(json.dumps({'url':url,'retrieved_at':datetime.now(timezone.utc).isoformat(),'sha256_uncompressed':hashlib.sha256(raw).hexdigest()},indent=2))
                break
            except (OSError,ValueError) as exc:
                if attempt==3:raise
                delay=min(30,int(exc.headers.get('Retry-After',2**attempt))) if isinstance(exc,urllib.error.HTTPError) else 2**attempt
                time.sleep(delay)
    raw=gzip.decompress(path.read_bytes())
    if hashlib.sha256(raw).hexdigest()!=json.loads(meta.read_text())['sha256_uncompressed']:
        raise ValueError('Source checksum mismatch')
    return json.loads(raw)


def power_frame(payload, start, end):
    idx=pd.to_datetime(payload['unix_seconds'],unit='s',utc=True)
    if idx.duplicated().any() or not idx.is_monotonic_increasing:raise ValueError('Invalid grid timestamps')
    cols={p['name']:p['data'] for p in payload['production_types']}
    required=['Load','Solar','Wind onshore','Wind offshore']
    if any(k not in cols for k in required):raise ValueError('Required measured power series absent')
    df=pd.DataFrame({k:cols[k] for k in required},index=idx,dtype=float)
    df=df.loc[(df.index>=pd.Timestamp(start,tz='UTC')) & (df.index<pd.Timestamp(end,tz='UTC')+pd.Timedelta(days=1))]
    if not np.isfinite(df.to_numpy()).all() or (df.to_numpy()<0).any():raise ValueError('Missing or negative power')
    if not df.index.to_series().diff().dropna().eq(pd.Timedelta(minutes=15)).all():raise ValueError('Missing grid intervals')
    # Keep only complete hours; MW is averaged, never summed as if it were MWh.
    counts=df.resample('h').size()
    hourly=df.resample('h').mean().loc[counts==4]
    result=pd.DataFrame({'load':hourly['Load'],'wind_solar':hourly[['Solar','Wind onshore','Wind offshore']].sum(axis=1)})
    if not result.index.to_series().diff().dropna().eq(pd.Timedelta(hours=1)).all():raise ValueError('Missing hourly intervals')
    return result


def weather_frame(payload):
    sites=payload if isinstance(payload,list) else [payload]
    frames=[]
    for site in sites:
        h=site['hourly'];df=pd.DataFrame({key:h[key] for key in WEATHER},index=pd.to_datetime(h['time'],utc=True),dtype=float)
        if df.index.duplicated().any() or not np.isfinite(df.to_numpy()).all():raise ValueError('Invalid weather forecast archive')
        frames.append(df)
    if any(not frames[0].index.equals(x.index) for x in frames):raise ValueError('Weather station timestamps disagree')
    out=sum(frames)/len(frames)
    out.columns=['temperature','wind_speed','radiation']
    # Previous-day2 means fixed 48-hour lead, not realised weather at valid time.
    out['weather_available_at']=out.index-pd.Timedelta(hours=48)
    return out


def panel(cache, start='2026-09-01', end='2026-11-30', offline=False):
    output=[]
    for region,config in REGIONS.items():
        power=cached_json('https://api.energy-charts.info/public_power?'+urllib.parse.urlencode({'country':region,'start':start,'end':end}),Path(cache)/f'power-{region}.json.gz',offline)
        weather=cached_json('https://previous-runs-api.open-meteo.com/v1/forecast?'+urllib.parse.urlencode({'latitude':config['latitude'],'longitude':config['longitude'],'start_date':start,'end_date':end,'hourly':','.join(WEATHER),'timezone':'UTC'}),Path(cache)/f'weather-{region}.json.gz',offline)
        grid=power_frame(power,start,end);wx=weather_frame(weather)
        for target in ['load','wind_solar']:
            df=pd.DataFrame({'y':grid[target]});df=df.join(wx,how='left')
            for lag in [49,168]:df[f'lag_{lag}']=df.y.shift(lag)
            df['hour_sin']=np.sin(2*np.pi*df.index.hour/24);df['hour_cos']=np.cos(2*np.pi*df.index.hour/24);df['weekday']=df.index.dayofweek
            df=df.iloc[168:].copy()
            if df.isna().any().any():raise ValueError('Missing aligned features')
            df['origin']=df.index-pd.Timedelta(hours=24)
            if (df.weather_available_at>df.origin).any():raise ValueError('Weather unavailable at forecast origin')
            df['region']=region;df['target']=target;df['series']=region+'_'+target;df['time']=df.index
            output.append(df.reset_index(drop=True))
    result=pd.concat(output,ignore_index=True)
    common=set.intersection(*(set(d.time) for d in output))
    result=result[result.time.isin(common)].copy().sort_values(['series','time']).reset_index(drop=True)
    times=sorted(common);mapping={t:i for i,t in enumerate(times)};result['time_idx']=result.time.map(mapping).astype(int)
    if len(times)<1000:raise ValueError('Insufficient common history')
    return result
