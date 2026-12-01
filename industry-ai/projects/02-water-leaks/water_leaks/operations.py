"""Durable operator workflow and stateful hourly ingestion; no automatic leak confirmation."""
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
from datetime import datetime,timezone
import numpy as np
import pandas as pd
from fastapi import APIRouter,HTTPException,Header
from pydantic import BaseModel,ConfigDict,Field,field_validator
from .data import ROOT,topology
from .revision import Episodes,features,scores

router=APIRouter()
STATUSES={'new','acknowledged','investigating','resolved','false_alarm'}
TRANSITIONS={'new':{'acknowledged','false_alarm'},'acknowledged':{'investigating','false_alarm'},
             'investigating':{'resolved','false_alarm'},'resolved':set(),'false_alarm':set()}

def now():return datetime.now(timezone.utc).isoformat()

def authorise(key):
    token=os.getenv('OPERATOR_TOKEN')
    if token and (key is None or not secrets.compare_digest(token,key)):
        raise HTTPException(401,'Operator key required')

@lru_cache
def config():return json.loads((ROOT/'models/revision.json').read_text())

@contextmanager
def connection():
    path=Path(os.getenv('OPS_DB_PATH',str(ROOT/'state/operations.sqlite')))
    path.parent.mkdir(parents=True,exist_ok=True)
    conn=sqlite3.connect(path,timeout=30);conn.row_factory=sqlite3.Row
    try:
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS incidents (
          id TEXT PRIMARY KEY,source_id TEXT NOT NULL,observed_time TEXT NOT NULL,sensor TEXT NOT NULL,
          score REAL NOT NULL,x_m REAL NOT NULL,y_m REAL NOT NULL,status TEXT NOT NULL DEFAULT 'new',
          version INTEGER NOT NULL DEFAULT 1,created_utc TEXT NOT NULL,updated_utc TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit (
          id INTEGER PRIMARY KEY AUTOINCREMENT,incident_id TEXT NOT NULL,time_utc TEXT NOT NULL,
          actor TEXT NOT NULL,old_status TEXT,new_status TEXT NOT NULL,note TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS telemetry (
          source_id TEXT NOT NULL,time TEXT NOT NULL,payload TEXT NOT NULL,fingerprint TEXT NOT NULL,result TEXT NOT NULL,
          PRIMARY KEY(source_id,time));
        CREATE TABLE IF NOT EXISTS states (source_id TEXT PRIMARY KEY,payload TEXT NOT NULL);
        ''')
        yield conn
        conn.commit()
    except Exception:
        conn.rollback();raise
    finally:conn.close()


def insert_incident(conn,source_id,time,sensor,score,actor='detector',note='Unconfirmed pressure-change candidate'):
    stamp=str(pd.Timestamp(time));identity=hashlib.sha256(f'{source_id}|{stamp}|{sensor}'.encode()).hexdigest()[:24]
    coords,_=topology();x,y=coords[sensor];utc=now()
    cur=conn.execute('INSERT OR IGNORE INTO incidents VALUES (?,?,?,?,?,?,?,\'new\',1,?,?)',
                     (identity,source_id,stamp,sensor,float(score),x,y,utc,utc))
    if cur.rowcount:
        conn.execute('INSERT INTO audit (incident_id,time_utc,actor,old_status,new_status,note) VALUES (?,?,?,NULL,?,?)',
                     (identity,utc,actor,'new',note))
    return identity,cur.rowcount==1

class Transition(BaseModel):
    model_config=ConfigDict(extra='forbid')
    status:str
    expected_version:int=Field(ge=1)
    actor:str=Field(min_length=1,max_length=80)
    note:str=Field(min_length=3,max_length=2000)
    @field_validator('actor','note')
    @classmethod
    def meaningful_text(cls,value,info):
        value=value.strip()
        if len(value)<(3 if info.field_name=='note' else 1):raise ValueError('A meaningful operator/note is required')
        return value

@router.get('/operations/incidents')
def incidents(status:str|None=None,limit:int=200,x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key)
    if status is not None and status not in STATUSES:raise HTTPException(422,'Unknown status')
    if not 1<=limit<=1000:raise HTTPException(422,'limit must be 1..1000')
    with connection() as c:
        rows=c.execute('SELECT * FROM incidents '+('WHERE status=? ' if status else '')+'ORDER BY observed_time DESC,id LIMIT ?',
                       (status,limit) if status else (limit,)).fetchall()
    return [dict(r) for r in rows]

@router.get('/operations/summary')
def summary(x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key)
    with connection() as c:
        counts={row['status']:row['n'] for row in c.execute('SELECT status,count(*) AS n FROM incidents GROUP BY status')}
        observations=c.execute('SELECT count(*) FROM telemetry').fetchone()[0]
    return dict(counts={s:counts.get(s,0) for s in sorted(STATUSES)},observations=observations,
                requires_operator_key=bool(os.getenv('OPERATOR_TOKEN')),source='Candidate alerts; operator decisions are audited, not independently verified leaks')

@router.post('/operations/demo')
def seed_demo(x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key);rows=json.loads((ROOT/'results/revision/alerts.json').read_text());created=0
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        for row in rows:
            _,new=insert_incident(c,'battledim-2019-replay',row['time'],row['sensor'],row['score'],
                                  note='Publisher-simulated historical benchmark replay; not a live utility leak')
            created+=new
    return dict(created=created,replayed=len(rows),source_id='battledim-2019-replay')

@router.patch('/operations/incidents/{identity}')
def transition(identity:str,request:Transition,x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key)
    with connection() as c:
        c.execute('BEGIN IMMEDIATE');row=c.execute('SELECT * FROM incidents WHERE id=?',(identity,)).fetchone()
        if row is None:raise HTTPException(404,'Incident not found')
        if row['version']!=request.expected_version:raise HTTPException(409,'Incident changed; refresh before updating')
        if request.status not in TRANSITIONS[row['status']]:raise HTTPException(409,'Invalid incident transition')
        utc=now();c.execute('UPDATE incidents SET status=?,version=version+1,updated_utc=? WHERE id=?',(request.status,utc,identity))
        c.execute('INSERT INTO audit (incident_id,time_utc,actor,old_status,new_status,note) VALUES (?,?,?,?,?,?)',
                  (identity,utc,request.actor,row['status'],request.status,request.note))
        return dict(c.execute('SELECT * FROM incidents WHERE id=?',(identity,)).fetchone())

@router.get('/operations/incidents/{identity}/audit')
def audit(identity:str,x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key)
    with connection() as c:
        if not c.execute('SELECT 1 FROM incidents WHERE id=?',(identity,)).fetchone():raise HTTPException(404,'Incident not found')
        return [dict(r) for r in c.execute('SELECT * FROM audit WHERE incident_id=? ORDER BY id',(identity,))]

@router.get('/operations/export')
def export(x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key)
    with connection() as c:
        return dict(exported_utc=now(),incidents=[dict(r) for r in c.execute('SELECT * FROM incidents ORDER BY observed_time,id')],
                    audit=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id')])

class HourlyObservation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    source_id:str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    timestamp:str
    sensors:list[str]=Field(min_length=37,max_length=37)
    values:list[float]=Field(min_length=37,max_length=37)
    @field_validator('values')
    @classmethod
    def finite(cls,v):
        if not np.isfinite(v).all() or min(v)<0 or max(v)>1000000:raise ValueError('Require finite nonnegative supported measurements')
        return v


def restore_state(conf,saved):
    state=Episodes(conf)
    if saved:
        state.high=np.array(saved['high']);state.low=np.array(saved['low']);state.active=np.array(saved['active'],bool)
        state.last_time=pd.Timestamp(saved['last_time']) if saved['last_time'] else None
        from collections import deque
        state.recent=deque((pd.Timestamp(t),int(i)) for t,i in saved['recent'])
    return state


def mirror_observation(url,request,time):
    import psycopg
    with psycopg.connect(url) as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS live_measurements (
          time timestamp NOT NULL,source_id text NOT NULL,sensor text NOT NULL,value double precision NOT NULL,unit text NOT NULL,
          PRIMARY KEY(time,source_id,sensor));
          SELECT create_hypertable('live_measurements','time',if_not_exists=>TRUE);''')
        with conn.cursor() as cur:
            cur.executemany('INSERT INTO live_measurements VALUES (%s,%s,%s,%s,%s) ON CONFLICT(time,source_id,sensor) DO UPDATE SET value=excluded.value,unit=excluded.unit',
                            [(time.to_pydatetime(),request.source_id,s,float(v),'m3/h' if s.startswith('flow:') else 'm')
                             for s,v in zip(request.sensors,request.values)])

@router.post('/operations/ingest')
def ingest_hour(request:HourlyObservation,x_operator_key:str|None=Header(default=None)):
    authorise(x_operator_key);conf=config()
    if request.sensors!=conf['columns']:raise HTTPException(422,'Sensor identifiers/order must match /v2/model')
    try:
        t=pd.Timestamp(request.timestamp)
        if pd.isna(t) or not 1970<=t.year<=2100 or t.tz is not None or t.minute or t.second or t.microsecond or t.nanosecond:raise ValueError()
    except (ValueError,TypeError):raise HTTPException(422,'Require a timezone-naive hour-end source timestamp')
    stamp=str(t);payload=json.dumps(request.values,separators=(',',':'));fingerprint=hashlib.sha256(payload.encode()).hexdigest()
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        existing=c.execute('SELECT fingerprint,result FROM telemetry WHERE source_id=? AND time=?',(request.source_id,stamp)).fetchone()
        if existing:
            if existing['fingerprint']!=fingerprint:raise HTTPException(409,'Conflicting measurements at an existing timestamp')
            return {**json.loads(existing['result']),'duplicate':True}
        last=c.execute('SELECT max(time) FROM telemetry WHERE source_id=?',(request.source_id,)).fetchone()[0]
        if last and stamp<=last:raise HTTPException(409,'Out-of-order new observation; ingest in chronological order')
        history=c.execute('SELECT time,payload FROM telemetry WHERE source_id=? ORDER BY time DESC LIMIT 899',(request.source_id,)).fetchall()[::-1]
        index=[pd.Timestamp(row['time']) for row in history]+[t]
        values=[json.loads(row['payload']) for row in history]+[request.values]
        gaps=[i for i in range(1,len(index)) if index[i]-index[i-1]!=pd.Timedelta(hours=1)]
        if gaps:
            index=index[gaps[-1]:];values=values[gaps[-1]:]
        frame=pd.DataFrame(values,index=pd.DatetimeIndex(index),columns=request.sensors)
        change=features(frame,conf['noise_scale']);row=scores(change,conf,conf['method'])[-1]
        saved=c.execute('SELECT payload FROM states WHERE source_id=?',(request.source_id,)).fetchone()
        state=restore_state(conf,json.loads(saved['payload']) if saved else None)
        candidates=state.step(t,row);identities=[]
        for a in candidates:
            identity,_=insert_incident(c,request.source_id,t,a['sensor'],a['score'],note='Unconfirmed topology-aware pressure-change alert; field performance unvalidated')
            identities.append(identity)
        finite=np.isfinite(row).all();strongest=int(np.argmax(row)) if finite else None
        result=dict(source_id=request.source_id,timestamp=stamp,status='scored' if finite else 'warming_up',
                    score=float(np.max(row)) if finite else None,
                    triage_sensor=conf['pressure_sensors'][strongest] if finite else None,
                    incident_ids=identities,duplicate=False,history_hours=len(frame))
        state_payload=dict(high=state.high.tolist(),low=state.low.tolist(),active=state.active.tolist(),
                           last_time=str(state.last_time),recent=[(str(t),i) for t,i in state.recent])
        c.execute('INSERT OR REPLACE INTO states VALUES (?,?)',(request.source_id,json.dumps(state_payload)))
        c.execute('INSERT INTO telemetry VALUES (?,?,?,?,?)',(request.source_id,stamp,payload,fingerprint,json.dumps(result)))
        if os.getenv('DATABASE_URL'):
            try:mirror_observation(os.environ['DATABASE_URL'],request,t)
            except Exception as exc:raise HTTPException(503,'Telemetry sink unavailable; observation was not committed locally') from exc
        return result

@router.get('/v2/model')
def model():
    c=config()
    return {**{k:v for k,v in c.items() if k not in ['noise_scale','neighbour_weights','distances_m']},
            'units':{'pressure':'m','flow':'m3/h','level':'m'},'history_capacity_hours':900,
            'timestamp_convention':'Timezone-naive source clock; hour-end measurements; publisher timezone unspecified'}

@router.get('/v2/results')
def revision_results():
    return json.loads((ROOT/'results/revision/metrics.json').read_text())
