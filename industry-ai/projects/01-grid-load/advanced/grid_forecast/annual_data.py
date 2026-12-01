"""Annual data adapter: mixed native cadence and explicit exclusion of missing values."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .data import REGIONS,WEATHER,cached_json,weather_frame
from urllib.parse import urlencode
START='2025-11-01';END='2026-10-31'


def annual_panel(root,offline=True):
    root=Path(root);output=[];audit=[]
    for region,config in REGIONS.items():
        raw=cached_json('https://api.energy-charts.info/public_power?'+urlencode({'country':region,'start':START,'end':END}),root/'data'/f'power-{region}.json.gz',offline)
        wxraw=cached_json('https://previous-runs-api.open-meteo.com/v1/forecast?'+urlencode({'latitude':config['latitude'],'longitude':config['longitude'],'start_date':START,'end_date':END,'hourly':','.join(WEATHER),'timezone':'UTC'}),root/'data'/f'weather-{region}.json.gz',offline)
        idx=pd.to_datetime(raw['unix_seconds'],unit='s',utc=True)
        if idx.duplicated().any() or not idx.is_monotonic_increasing:raise ValueError('Duplicate/unordered annual timestamps')
        steps=idx.to_series().diff().dropna()
        if not steps.isin([pd.Timedelta(minutes=15),pd.Timedelta(hours=1)]).all():raise ValueError('Unrecognised native cadence or missing timestamp')
        cols={p['name']:p['data'] for p in raw['production_types']}
        df=pd.DataFrame({k:cols[k] for k in ['Load','Wind onshore','Wind offshore','Solar']},index=idx,dtype=float)
        if (df.to_numpy()<0).any():raise ValueError('Negative annual power')
        # Explicitly invalidate any hour containing missing telemetry; never fill a target.
        group=df.resample('h');hourly=group.mean();bad=group.apply(lambda x:x.isna().any()).any(axis=1)
        duration=idx.to_series().diff().shift(-1).fillna(steps.iloc[-1]).dt.total_seconds()/60
        expected=60/duration.resample('h').min()
        bad=bad | (group.size()!=expected)
        hourly.loc[bad,:]=np.nan
        expectedidx=pd.date_range(START,pd.Timestamp(END)+pd.Timedelta(hours=23),freq='h',tz='UTC');hourly=hourly.reindex(expectedidx)
        grid=pd.DataFrame({'load':hourly.Load,'wind_solar':hourly[['Wind onshore','Wind offshore','Solar']].sum(axis=1,min_count=3)})
        weather=weather_frame(wxraw)
        for target in ['load','wind_solar']:
            data=pd.DataFrame({'y':grid[target]}).join(weather)
            for lag in [49,168]:data[f'lag_{lag}']=data.y.shift(lag)
            data['hour_sin']=np.sin(2*np.pi*data.index.hour/24);data['hour_cos']=np.cos(2*np.pi*data.index.hour/24);data['weekday']=data.index.dayofweek
            missing_y=int(data.y.isna().sum());possible=len(data)-168
            data=data.iloc[168:].dropna().copy()
            data['time']=data.index;data['origin']=data.index-pd.Timedelta(hours=24);data['time_idx']=((data.index-expectedidx[0])/pd.Timedelta(hours=1)).astype(int)
            data['region']=region;data['target']=target;data['series']=region+'_'+target
            if (data.weather_available_at>data.origin).any():raise ValueError('Weather unavailable at origin')
            audit.append({'region':region,'target':target,'expected_hours':len(expectedidx),'missing_target_hours':missing_y,'retained_feature_hours':len(data),'excluded_after_warmup':possible-len(data),'treatment':'No target imputation; exclude rows with missing target, lag or forecast. Lags are formed on the complete hourly index before exclusions.'})
            output.append(data.reset_index(drop=True))
    result=pd.concat(output,ignore_index=True);(root/'quality.json').write_text(json.dumps(audit,indent=2))
    result.to_csv(root/'panel.csv.gz',index=False,compression={'method':'gzip','mtime':0})
    return result
