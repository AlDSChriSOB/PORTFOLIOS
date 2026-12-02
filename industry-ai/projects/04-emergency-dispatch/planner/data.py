"""Observed demand ingestion, forward-only forecasting and explicit capacity scenarios."""
from pathlib import Path
import csv,io,json,gzip,hashlib,math
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from functools import lru_cache
import pandas as pd
from fastapi import HTTPException
ROOT=Path(__file__).resolve().parents[1]
TZ='America/Los_Angeles'

@lru_cache(maxsize=1)
def source():
    meta=json.loads((ROOT/'data/provenance.json').read_text());raw=gzip.decompress((ROOT/'data/hourly_calls.csv.gz').read_bytes())
    if hashlib.sha256(raw).hexdigest()!=meta['derived_csv_sha256']:raise RuntimeError('Bundled source integrity check failed.')
    d=pd.read_csv(io.BytesIO(raw));d['time']=pd.to_datetime(d.hour_utc,utc=True).dt.tz_convert(TZ)
    return d,meta

@lru_cache(maxsize=1)
def frame():
    d,meta=source();zones=sorted(d.zone.unique());start=pd.Timestamp(meta['period_local']['start'],tz=TZ);end=pd.Timestamp(meta['period_local']['end_exclusive'],tz=TZ)
    index=pd.date_range(start,end,freq='h',inclusive='left');grid=pd.MultiIndex.from_product([index,zones],names=['time','zone'])
    f=d.set_index(['time','zone'])[['calls']].reindex(grid,fill_value=0).reset_index();f['weekday']=f.time.dt.dayofweek;f['hour']=f.time.dt.hour
    return f

def summary():
    d,m=source();daily=d.groupby(d.time.dt.strftime('%Y-%m-%d')).calls.sum()
    zones=d.groupby('zone').calls.sum().sort_values(ascending=False)
    return dict(calls=int(d.calls.sum()),zones=len(zones),days=len(daily),source=m,daily=[dict(date=str(t),calls=int(n)) for t,n in daily.items()],zone_totals=[dict(zone=z,calls=int(n)) for z,n in zones.items()])

def prediction(train,target):
    # Zero hours remain observations; no target or post-issue data enter the averages.
    means=train.groupby(['zone','weekday','hour']).calls.mean()
    fallback=train.groupby(['zone','hour']).calls.mean()
    return [float(means.get((r.zone,r.weekday,r.hour),fallback.get((r.zone,r.hour),0))) for r in target.itertuples()]

def cutoff(value):
    try:t=pd.Timestamp(value)
    except ValueError:raise HTTPException(422,'Invalid forecast date.')
    if t.tzinfo is not None:raise HTTPException(422,'Use a local calendar date without a timestamp offset.')
    if t!=t.normalize():raise HTTPException(422,'Forecast starts at local midnight; supply a calendar date.')
    t=t.tz_localize(TZ);_,meta=source();start=pd.Timestamp(meta['period_local']['start'],tz=TZ);end=pd.Timestamp(meta['period_local']['end_exclusive'],tz=TZ)
    if t<start+pd.Timedelta(days=35) or t>end:raise HTTPException(422,'Forecast date must have 35 days of history and cannot exceed source coverage end.')
    return t

@lru_cache(maxsize=16)
def forecast(value,hours=24):
    issue=cutoff(value);f=frame();train=f[(f.time<issue)&(f.time>=issue-pd.Timedelta(days=56))]
    dates=pd.date_range(issue,periods=hours,freq='h');zones=sorted(f.zone.unique());target=pd.MultiIndex.from_product([dates,zones],names=['time','zone']).to_frame(index=False)
    target['weekday']=target.time.dt.dayofweek;target['hour']=target.time.dt.hour;target['expected_calls']=prediction(train,target)
    # Empirical calibration errors are forward-origin predictions on the previous 14 days only.
    residuals={z:[] for z in zones}
    for day in range(14,0,-1):
        origin=issue-pd.Timedelta(days=day);before=f[(f.time<origin)&(f.time>=origin-pd.Timedelta(days=56))];test=f[(f.time>=origin)&(f.time<origin+pd.Timedelta(days=1))]
        preds=prediction(before,test)
        for row,pred in zip(test.itertuples(),preds):residuals[row.zone].append(abs(row.calls-pred))
    def q90(values):return float(pd.Series(values).quantile(.9,interpolation='higher')) if values else 0.
    bands={z:q90(v) for z,v in residuals.items()}
    result=[]
    for r in target.itertuples():
        q=bands[r.zone];result.append(dict(time=r.time.isoformat(),zone=r.zone,expected_calls=round(r.expected_calls,5),lower=max(0,round(r.expected_calls-q,5)),upper=round(r.expected_calls+q,5)))
    return dict(issue_local=issue.isoformat(),training_end_exclusive=issue.isoformat(),model='Trailing weekday/hour mean, up to 8 prior weeks',interval='Per-zone empirical 90th percentile absolute forward-origin error, previous 14 days; coverage is not guaranteed.',rows=result)

@lru_cache(maxsize=16)
def validation(value):
    issue=cutoff(value);f=frame();start=issue-pd.Timedelta(days=14);actual=[];predicted=[];baseline=[]
    for day in range(14):
        origin=start+pd.Timedelta(days=day);train=f[(f.time<origin)&(f.time>=origin-pd.Timedelta(days=56))];test=f[(f.time>=origin)&(f.time<origin+pd.Timedelta(days=1))]
        p=prediction(train,test);lag=f.set_index(['time','zone']).calls
        actual.extend(test.calls.tolist());predicted.extend(p);baseline.extend(float(lag.get((r.time-pd.Timedelta(days=7),r.zone),0)) for r in test.itertuples())
    mae=lambda a:sum(abs(x-y) for x,y in zip(actual,a))/len(actual)
    return dict(period_start=start.isoformat(),period_end_exclusive=issue.isoformat(),zone_hours=len(actual),model_mae=round(mae(predicted),5),last_week_mae=round(mae(baseline),5),unit='calls per zone-hour',note='Forward-only operational sanity check on historical demand; this does not validate staffing or response times.')

def allocate(weights,budget):
    total=sum(weights.values())
    if total<=0:return {z:0 for z in weights}
    exact={z:budget*w/total for z,w in weights.items()};a={z:int(math.floor(v)) for z,v in exact.items()}
    for z in sorted(weights,key=lambda z:(-(exact[z]-a[z]),z))[:budget-sum(a.values())]:a[z]+=1
    return a

def scenario(day,start_hour,hours,crews,service_minutes,target_utilization,overrides=None):
    fc=forecast(day,24);rows=[r for r in fc['rows'] if start_hour<=pd.Timestamp(r['time']).hour<start_hour+hours]
    weights={z:0. for z in sorted({r['zone'] for r in rows})}
    for r in rows:weights[r['zone']]+=r['expected_calls']
    allocations=allocate(weights,crews) if overrides is None else overrides
    if set(allocations)!=set(weights):raise HTTPException(422,'Manual allocations must specify every known zone once.')
    if sum(allocations.values())>crews:raise HTTPException(422,'Allocated crews exceed the available shift budget.')
    capacity_per_crew=hours*60*target_utilization/service_minutes
    zone_rows=[dict(zone=z,expected_calls=round(w,3),crews=allocations[z],planned_call_capacity=round(allocations[z]*capacity_per_crew,3),uncovered_calls=round(max(0,w-allocations[z]*capacity_per_crew),3)) for z,w in weights.items()]
    return dict(day=day,start_hour=start_hour,hours=hours,available_crews=crews,allocated_crews=sum(allocations.values()),unallocated_crews=crews-sum(allocations.values()),service_minutes=service_minutes,target_utilization=target_utilization,expected_calls=round(sum(weights.values()),3),uncovered_calls=round(sum(r['uncovered_calls'] for r in zone_rows),3),rows=zone_rows,forecast=fc,note='Planning approximation: calls × assumed service minutes versus entered crew-hours at target utilization. Zones cannot share capacity in this scenario. No travel, skill mix, simultaneous incident, queue wait or clinical response-time model is represented.')
