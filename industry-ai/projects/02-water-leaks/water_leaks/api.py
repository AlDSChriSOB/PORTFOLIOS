from contextlib import asynccontextmanager
import json
import os
from functools import lru_cache
import numpy as np
import pandas as pd
import torch
from fastapi import FastAPI,HTTPException
from fastapi.responses import HTMLResponse,JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field,field_validator
from .data import ROOT,topology
from .model import LSTMAutoencoder,seasonal_residual

@lru_cache
def registry():
    config=json.loads((ROOT/'models/config.json').read_text())
    model=LSTMAutoencoder(len(config['columns']))
    model.load_state_dict(torch.load(ROOT/'models/lstm.pt',map_location='cpu',weights_only=True))
    torch.set_num_threads(2);model.eval()
    return config,model

class ScoreRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    timestamps:list[str]=Field(min_length=24,max_length=24)
    sensors:list[str]=Field(min_length=37,max_length=37)
    values:list[list[float]]=Field(min_length=24,max_length=24)
    @field_validator('values')
    @classmethod
    def finite_rectangular(cls,v):
        if any(len(row)!=37 for row in v) or not np.isfinite(np.array(v)).all():
            raise ValueError('Expected a finite 24 by 37 matrix')
        return v

app=FastAPI(title='Water Network Detection and Operations API',version='2.0.0')
from .operations import router as operations_router
app.include_router(operations_router)

@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    # Invalid values may contain infinity: do not echo non-JSON inputs into errors.
    return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg'],'type':e['type']} for e in exc.errors()]})

@app.get('/health')
def health():
    try:
        config,_=registry()
    except (OSError,RuntimeError,ValueError) as exc:
        raise HTTPException(503,'Model registry unavailable') from exc
    return {'status':'ok','source':config['source'],'database_configured':bool(os.getenv('DATABASE_URL'))}

@app.get('/model')
def model_info():
    c,_=registry()
    return {k:v for k,v in c.items() if k not in ['seasonal_template','center','scale']}

@app.post('/score')
def score_request(request:ScoreRequest):
    c,model=registry()
    if request.sensors!=c['columns']:
        raise HTTPException(422,'Sensor identifiers and order must exactly match /model')
    try:
        idx=pd.DatetimeIndex(pd.to_datetime(request.timestamps))
        # Publisher timestamps are naive local clock values, timezone unspecified.
        if idx.tz is not None or idx.hasnans or not idx.is_unique or not idx.is_monotonic_increasing:
            raise ValueError('Invalid timestamps')
        if not ((idx[1:]-idx[:-1])==pd.Timedelta(hours=1)).all() or any(t.minute or t.second or t.microsecond or t.nanosecond for t in idx):
            raise ValueError('Expected consecutive hour-end timestamps')
    except (ValueError,TypeError) as exc:
        raise HTTPException(422,'Require 24 consecutive timezone-naive hour-end timestamps') from exc
    values=np.array(request.values,dtype=np.float64)
    # Physical plausibility guard; no arbitrary clipping to fit the model.
    if (values<0).any() or (values>1000000).any():
        raise HTTPException(422,'Inputs outside supported nonnegative measurement range')
    z=((values-np.array(c['center']))/np.array(c['scale'])).astype(np.float32)
    with torch.no_grad():
        prediction=model(torch.from_numpy(z[None])).numpy()[0,-1]
    residual=np.abs(prediction-z[-1])
    seasonal=seasonal_residual(pd.DataFrame(values,index=idx,columns=c['columns']),
                               np.array(c['seasonal_template']),np.array(c['scale']))[-1]
    pidx=[i for i,col in enumerate(c['columns']) if col.startswith('pressure:')]
    coords,_=topology()
    out={}
    for name,r in [('lstm_autoencoder',residual),('seasonal_median',seasonal)]:
        value=float(np.max(r));sensor=c['columns'][max(pidx,key=lambda i:r[i])].split(':')[1]
        out[name]={'score':value,'threshold':c['thresholds'][name],
                   'exceeds_threshold':value>c['thresholds'][name],
                   'triage_sensor':sensor,'network_xy_m':coords[sensor]}
    return {'timestamp':str(idx[-1]),'source':c['source'],'detectors':out,
            'note':'Single-window scores are not persisted alerts; replay applies persistence and cooldown.'}

@app.get('/alerts')
def get_alerts(limit:int=100):
    if not 1<=limit<=1000: raise HTTPException(422,'limit must be 1..1000')
    url=os.getenv('DATABASE_URL')
    if not url: raise HTTPException(503,'TimescaleDB is not configured; use /replay for frozen benchmark alerts')
    import psycopg
    try:
        with psycopg.connect(url) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT time, model, sensor, score, x_m, y_m FROM alerts ORDER BY time DESC, model, sensor LIMIT %s',(limit,))
                return [dict(zip(['time','model','sensor','score','x_m','y_m'],row)) for row in cur.fetchall()]
    except psycopg.Error as exc:
        raise HTTPException(503,'TimescaleDB unavailable') from exc

@app.get('/replay')
def replay(limit:int=100):
    if not 1<=limit<=1000: raise HTTPException(422,'limit must be 1..1000')
    return json.loads((ROOT/'results/alerts.json').read_text())[-limit:]

@app.get('/operations',response_class=HTMLResponse)
def operations_page():
    return (ROOT/'operations.html').read_text()

@app.get('/',response_class=HTMLResponse)
def index():
    return (ROOT/'dashboard.html').read_text()

app.mount("/results",StaticFiles(directory=ROOT/"results"),name="results")
