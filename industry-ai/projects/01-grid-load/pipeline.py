"""Recent GB demand benchmark. Run from this directory: python pipeline.py."""
import argparse
import hashlib
import json
import math
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

URL = 'https://data.elexon.co.uk/bmrs/api/v1/demand/outturn?format=json'

def download(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent':'ChristianObiechina-Portfolio/1.0'}), timeout=45) as response:
                return response.read()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

def clean(payload):
    df = pd.DataFrame(payload['data'])
    df['time'] = pd.to_datetime(df['startTime'], utc=True)
    df['published'] = pd.to_datetime(df['publishTime'], utc=True)
    df['load_mw'] = pd.to_numeric(df['initialDemandOutturn'], errors='raise')
    if df['time'].duplicated().any():
        raise ValueError('Duplicate settlement intervals require explicit revision resolution')
    df = df.sort_values('time').set_index('time')
    if df.load_mw.isna().any() or not np.isfinite(df.load_mw).all() or (df.load_mw <= 0).any():
        raise ValueError('Invalid demand')
    expected = pd.date_range(df.index.min(), df.index.max(), freq='30min')
    if not df.index.equals(expected):
        raise ValueError('Missing or irregular settlement intervals')
    return df

def features(df):
    x = pd.DataFrame(index=df.index)
    # At a 24-hour origin, lag 48 may not yet have been published.
    for lag in [49, 96, 336]:
        x[f'lag_{lag}'] = df.load_mw.shift(lag)
    x['hour_sin'] = np.sin(2*np.pi*df.index.hour/24)
    x['hour_cos'] = np.cos(2*np.pi*df.index.hour/24)
    x['weekday'] = df.index.dayofweek
    valid = x.notna().all(axis=1)
    x = x.loc[valid]
    # Verify every lagged observation was published by its forecast origin.
    origin = x.index - pd.Timedelta(hours=24)
    for lag in [49,96,336]:
        published = df.published.shift(lag).loc[x.index]
        if (published > origin).any():
            raise ValueError('Unavailable lag at forecast origin')
    return x, df.load_mw.loc[x.index]

def metrics(y, pred, low, high):
    return {'mae_mw':float(mean_absolute_error(y,pred)), 'rmse_mw':float(np.sqrt(mean_squared_error(y,pred))),
            'interval_coverage':float(np.mean((y>=low)&(y<=high))), 'mean_interval_width_mw':float(np.mean(high-low))}

def run(output, offline=False):
    output.mkdir(parents=True,exist_ok=True)
    raw = output/'source.json'
    if not offline:
        b = download(URL)
        clean(json.loads(b))  # Never replace a cache with malformed data.
        raw.write_bytes(b)
        (output/'provenance.json').write_text(json.dumps({'url':URL,'retrieved_at':datetime.now(timezone.utc).isoformat(),'sha256':hashlib.sha256(b).hexdigest()},indent=2))
    b = raw.read_bytes()
    provenance = json.loads((output/'provenance.json').read_text())
    if provenance['sha256'] != hashlib.sha256(b).hexdigest():
        raise ValueError('Source checksum mismatch')
    df = clean(json.loads(b)); x,y=features(df)
    if len(x)<800: raise ValueError('Insufficient data for chronological benchmark')
    n=len(x); a=int(n*.55); c=int(n*.78)
    # Purge labels not yet observable at each fixed model/calibration origin.
    fit_end=x.index[a]-pd.Timedelta(hours=24)
    fit=(x.index<x.index[a]) & (df.published.loc[x.index].to_numpy() <= fit_end)
    cal_end=x.index[c]-pd.Timedelta(hours=24)
    cal=(x.index>=x.index[a]) & (x.index<x.index[c]) & (df.published.loc[x.index].to_numpy() <= cal_end)
    test=x.index>=x.index[c]
    models={}
    for q in [.05,.5,.95]:
        m=GradientBoostingRegressor(loss='quantile',alpha=q,n_estimators=120,max_depth=2,learning_rate=.05,random_state=42)
        m.fit(x.loc[fit],y.loc[fit]); models[q]=m
    cp=np.sort(np.column_stack([models[q].predict(x.loc[cal]) for q in [.05,.5,.95]]),axis=1)
    scores=np.maximum(cp[:,0]-y.loc[cal].to_numpy(),y.loc[cal].to_numpy()-cp[:,2])
    rank=min(len(scores), math.ceil((len(scores)+1)*.9))
    correction=max(0.,float(np.sort(scores)[rank-1]))
    p=np.sort(np.column_stack([models[q].predict(x.loc[test]) for q in [.05,.5,.95]]),axis=1)
    low=np.maximum(0,p[:,0]-correction); high=p[:,2]+correction
    actual=y.loc[test].to_numpy(); baseline=x.loc[test,'lag_336'].to_numpy()
    base_resid=np.abs(y.loc[cal].to_numpy()-x.loc[cal,'lag_336'].to_numpy())
    base_radius=float(np.sort(base_resid)[rank-1])
    table=pd.DataFrame({'actual_mw':actual,'forecast_mw':p[:,1],'lower_mw':low,'upper_mw':high,'weekly_baseline_mw':baseline},index=x.index[test])
    table.to_csv(output/'predictions.csv',index_label='target_time_utc')
    # Stylised reserve study: equal shortfall penalty; no claim of real dispatch savings.
    def dispatch(point,upper):
        reserve=np.maximum(upper-point,0)
        shortfall=np.maximum(actual-upper,0)
        return {'reserved_mwh':float(reserve.sum()*.5),'uncovered_mwh':float(shortfall.sum()*.5),'shortfall_rate':float((shortfall>0).mean()),'assumed_cost_units':float((reserve+10*shortfall).sum()*.5)}
    result={'status':'baseline evaluated; full project incomplete','target':'GB initial national demand outturn, MW','horizon_hours':24,
      'actual_source_window':[str(df.index.min()),str(df.index.max())], 'source_rows':len(df),
      'fit_rows':int(fit.sum()),'calibration_rows':int(cal.sum()),'test_rows':int(test.sum()),'test_window':[str(x.index[test].min()),str(x.index[test].max())],
      'gradient_boosting':metrics(actual,p[:,1],low,high),'weekly_seasonal_baseline':metrics(actual,baseline,np.maximum(0,baseline-base_radius),baseline+base_radius),
      'conformal_correction_mw':correction,'dispatch_model':dispatch(p[:,1],high),'dispatch_baseline':dispatch(baseline,baseline+base_radius),
      'limitations':['One recent GB window; no regional or renewable-generation model','No LightGBM/TFT comparison yet','No weather covariates yet','Temporal dependence means nominal conformal coverage is not guaranteed','Dispatch costs are hypothetical and do not represent observed operational savings','Historical publication timestamps do not prove values were never subsequently revised','No deployed inference service yet']}
    (output/'metrics.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path(__file__).parent/'results');p.add_argument('--offline',action='store_true');args=p.parse_args();run(args.output,args.offline)
