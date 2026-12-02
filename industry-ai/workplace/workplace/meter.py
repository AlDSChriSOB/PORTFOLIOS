"""Meter import and transparent inspection rules. No theft or fault ground truth is inferred."""
import hashlib
import io
import json
import math
import re
from datetime import datetime,timezone,timedelta
import pandas as pd
import polars as pl
from fastapi import HTTPException
from sqlalchemy import select,insert,func
from . import db
from .config import kind,root

DEFAULTS=dict(coverage_min=.95,ratio_high=2.,ratio_low=.5,flat_readings=12,absolute_change_kwh=.1,inspection_budget=10)

def canonical_time(value,tz='Europe/London'):
    try:
        d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
        if d.tzinfo is None:d=pd.Timestamp(d).tz_localize(tz,ambiguous='raise',nonexistent='raise').to_pydatetime()
        d=d.astimezone(timezone.utc)
        if not 1970<=d.year<=2100 or d.minute not in [0,30] or d.second or d.microsecond:raise ValueError()
        return d.isoformat()
    except Exception as exc:raise HTTPException(422,'Use valid half-hour timestamps; ambiguous/nonexistent local times require explicit UTC offsets.') from exc

def parse_csv(text,tz):
    if len(text.encode())>10_000_000:raise HTTPException(413,'CSV exceeds 10 MB; split the import into smaller files.')
    try:frame=pl.read_csv(io.BytesIO(text.encode()),infer_schema=False,null_values=['','Null','NULL','null'])
    except Exception as exc:raise HTTPException(422,'CSV cannot be parsed.') from exc
    if set(frame.columns)!={'meter_id','timestamp','kwh'}:raise HTTPException(422,'Required CSV columns: meter_id,timestamp,kwh. Values are kWh per half-hour, not cumulative readings.')
    if not 1<=frame.height<=100000:raise HTTPException(422,'Import between 1 and 100,000 rows.')
    out={};duplicates=0
    for index,row in enumerate(frame.iter_rows(named=True),2):
        meter=str(row['meter_id'] or '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',meter):raise HTTPException(422,f'Invalid meter identifier on CSV line {index}.')
        stamp=canonical_time(row['timestamp'],tz)
        try:
            value=None if row['kwh'] is None else float(row['kwh'])
            if value is not None and (not math.isfinite(value) or not 0<=value<=100000):raise ValueError()
        except (ValueError,TypeError):raise HTTPException(422,f'Invalid kWh on CSV line {index}; missing values may be blank, but negative or nonfinite values are rejected.')
        key=(meter,stamp)
        if key in out:
            if out[key]!=value:raise HTTPException(409,f'Conflicting duplicate reading for {meter} at {stamp}. No rows imported.')
            duplicates+=1
        out[key]=value
    if len({m for m,_ in out})>500:raise HTTPException(422,'Import at most 500 meter IDs per file.')
    return out,duplicates,frame.height

def import_csv(text,source,tz,actor):
    rows,duplicate_rows,count=parse_csv(text,tz)
    raw_sha=hashlib.sha256(text.encode()).hexdigest();identity=hashlib.sha256((kind()+'|'+tz+'|'+raw_sha).encode()).hexdigest()
    with db.connection(write=True) as c:
        prior=c.execute(select(db.imports).where(db.imports.c.domain==kind(),db.imports.c.id==identity)).mappings().first()
        if prior:return {**dict(prior),'inserted':0,'duplicates':prior['rows'],'original_inserted':prior['inserted'],'duplicate_import':True}
        meters=list({m for m,_ in rows});lo=min(t for _,t in rows);hi=max(t for _,t in rows)
        old={(r['meter_id'],r['timestamp']):r['kwh'] for r in c.execute(select(db.readings).where(db.readings.c.meter_id.in_(meters),db.readings.c.timestamp>=lo,db.readings.c.timestamp<=hi)).mappings()}
        new=[];duplicates=duplicate_rows
        for (meter,stamp),value in rows.items():
            if (meter,stamp) in old:
                if old[meter,stamp]!=value:raise HTTPException(409,f'A different reading already exists for {meter} at {stamp}. Nothing was overwritten.')
                duplicates+=1
            else:new.append(dict(meter_id=meter,timestamp=stamp,kwh=value))
        if new:c.execute(insert(db.readings),new)
        receipt=dict(domain=kind(),id=identity,source=source,timezone=tz,sha256=raw_sha,rows=count,inserted=len(new),duplicates=duplicates,created_utc=db.utc_now())
        c.execute(insert(db.imports).values(**receipt));db.log(c,'import',identity,'imported',actor,'Validated meter-consumption import',after=receipt)
        return {**receipt,'duplicate_import':False}

def demo(actor):
    meta=json.loads((root()/'data/provenance.json').read_text());path=root()/'data/readings.csv.gz'
    import gzip
    payload=gzip.decompress(path.read_bytes())
    if hashlib.sha256(payload).hexdigest()!=meta['derived_csv_sha256']:raise HTTPException(503,'Bundled data integrity check failed.')
    return import_csv(payload.decode(),'UK Power Networks / Low Carbon London historical sample','Europe/London',actor)

def read_frame(meter_id=None):
    with db.connection() as c:
        q=select(db.readings)
        if meter_id:q=q.where(db.readings.c.meter_id==meter_id)
        rows=[dict(r) for r in c.execute(q.order_by(db.readings.c.timestamp,db.readings.c.meter_id)).mappings()]
    if not rows:return pd.DataFrame(columns=['meter_id','timestamp','kwh'])
    f=pd.DataFrame(rows);f['timestamp']=pd.to_datetime(f['timestamp'],utc=True);return f

def longest_flat(values):
    best=run=0;prior=None
    for value in values:
        if pd.isna(value):run=0;prior=None;continue
        run=run+1 if prior is not None and abs(value-prior)<1e-9 else 1
        prior=value;best=max(best,run)
    return best

def overview(rules):
    f=read_frame()
    with db.connection() as c:
        active={r['asset_id'] for r in c.execute(select(db.orders.c.asset_id).where(db.orders.c.domain==kind(),db.orders.c.status.not_in(['completed','cancelled']))).mappings()}
        counts=dict(c.execute(select(db.orders.c.status,func.count()).where(db.orders.c.domain==kind()).group_by(db.orders.c.status)).all())
        sources=[dict(r) for r in c.execute(select(db.imports).where(db.imports.c.domain==kind()).order_by(db.imports.c.created_utc.desc())).mappings()]
    if f.empty:return dict(readings=0,meters=0,kwh=0,as_of=None,ranked=[],work_orders=counts,sources=sources)
    asof=f.timestamp.max()+pd.Timedelta(minutes=30);recent_start=asof-pd.Timedelta(days=7);prior_start=recent_start-pd.Timedelta(days=7)
    ranked=[]
    for meter,g in f.groupby('meter_id',sort=True):
        current=g.loc[g.timestamp>=recent_start].copy();previous=g.loc[(g.timestamp>=prior_start)&(g.timestamp<recent_start)]
        # Missing reports are measured only inside the meter's observed operating span.
        lo=max(recent_start,g.timestamp.min());hi=min(asof,g.timestamp.max()+pd.Timedelta(minutes=30))
        expected=max(0,int((hi-lo)/pd.Timedelta(minutes=30)));valid=int(current.kwh.notna().sum())
        coverage=min(1.,valid/expected) if expected else 0.;reasons=[];priority=0
        if expected and coverage<rules['coverage_min']:
            reasons.append(dict(code='coverage',text=f'{valid} valid readings of {expected} expected in the observed recent window.'));priority+=60
        missing=int(current.kwh.isna().sum())
        if missing:reasons.append(dict(code='missing_value',text=f'{missing} explicit missing consumption values.'));priority+=40
        grid=current.set_index('timestamp').reindex(pd.date_range(lo,hi,freq='30min',inclusive='left')) if expected else current
        flat=longest_flat(grid.kwh.to_list())
        if g.timestamp.max()<recent_start:
            reasons.append(dict(code='stale_feed',text='No readings in the workspace recent window; verify whether this meter/feed remains active.'));priority+=60
        if flat>=rules['flat_readings']:reasons.append(dict(code='flat_run',text=f'{flat} consecutive equal readings; check occupancy and data before inferring a fault.'));priority+=30
        a=current.kwh.mean();b=previous.kwh.mean();ratio=float(a/b) if pd.notna(a) and pd.notna(b) and b>0 else None
        if ratio is not None and len(previous)>=48 and coverage>=rules['coverage_min'] and abs(a-b)>=rules['absolute_change_kwh']:
            if ratio>=rules['ratio_high'] or ratio<=rules['ratio_low']:
                reasons.append(dict(code='change',text=f'Recent mean consumption is {ratio:.2f} times the preceding week.'));priority+=35
        ranked.append(dict(meter_id=meter,priority=min(priority,100),coverage=coverage,valid_recent_readings=valid,expected_recent_readings=expected,
                           recent_kwh=float(current.kwh.sum()),previous_kwh=float(previous.kwh.sum()),mean_ratio=ratio,
                           first_seen=g.timestamp.min().isoformat(),last_seen=g.timestamp.max().isoformat(),reasons=reasons,inspection_open=meter in active))
    ranked.sort(key=lambda r:(-r['priority'],r['meter_id']))
    return dict(readings=len(f),meters=len(ranked),kwh=float(f.kwh.sum()),as_of=asof.isoformat(),ranked=ranked,
                inspection_candidates=sum(r['priority']>0 for r in ranked),inspection_budget=rules['inspection_budget'],
                recommended=[r['meter_id'] for r in ranked if r['priority']>0 and not r['inspection_open']][:rules['inspection_budget']],work_orders=counts,sources=sources)

def history(meter_id):
    f=read_frame(meter_id)
    if f.empty:raise HTTPException(404,'Meter not found.')
    f['local_day']=f.timestamp.dt.tz_convert('Europe/London').dt.strftime('%Y-%m-%d')
    daily=[]
    for day,g in f.groupby('local_day'):
        start=pd.Timestamp(day).tz_localize('Europe/London');end=(pd.Timestamp(day)+pd.Timedelta(days=1)).tz_localize('Europe/London')
        daily.append(dict(date=day,kwh=float(g.kwh.sum()),valid=int(g.kwh.notna().sum()),expected=int((end.tz_convert('UTC')-start.tz_convert('UTC'))/pd.Timedelta(minutes=30))))
    return dict(meter_id=meter_id,daily=daily,latest=[dict(timestamp=r.timestamp.isoformat(),kwh=None if pd.isna(r.kwh) else float(r.kwh)) for r in f.tail(336).itertuples()])
