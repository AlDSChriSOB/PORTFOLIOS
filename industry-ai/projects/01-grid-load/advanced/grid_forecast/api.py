"""Validated LightGBM inference API. No training or network calls during requests."""
import hashlib
import json
import math
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Annotated,Literal
import lightgbm as lgb
import numpy as np
import pandas as pd
from fastapi import FastAPI,HTTPException
from pydantic import AwareDatetime,BaseModel,ConfigDict,Field,model_validator

class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)

Nonnegative=Annotated[float,Field(ge=0,le=1_000_000)]

class Observation(StrictModel):
    value:Nonnegative
    observed_at:AwareDatetime
    available_at:AwareDatetime
    @model_validator(mode='after')
    def publication(self):
        if self.available_at<self.observed_at:raise ValueError('Publication precedes observation')
        return self

class Weather(StrictModel):
    valid_at:AwareDatetime
    issued_at:AwareDatetime
    temperature:Annotated[float,Field(ge=-100,le=70)]
    wind_speed:Annotated[float,Field(ge=0,le=300)]
    radiation:Annotated[float,Field(ge=0,le=1600)]

class ForecastRequest(StrictModel):
    region:Literal['de','fr']
    target:Literal['load','wind_solar']
    origin:AwareDatetime
    target_time:AwareDatetime
    lag49:Observation
    lag168:Observation
    weather:Weather
    @model_validator(mode='after')
    def availability(self):
        if self.target_time-self.origin!=timedelta(hours=24):raise ValueError('Only the 24-hour horizon is supported')
        if self.target_time.minute or self.target_time.second or self.target_time.microsecond:raise ValueError('Target must be an exact hourly timestamp')
        for lag,obs in [(49,self.lag49),(168,self.lag168)]:
            if obs.observed_at!=self.target_time-timedelta(hours=lag):raise ValueError('Incorrect lag timestamp')
            if obs.available_at>self.origin:raise ValueError('Lag unavailable at forecast origin')
        if self.weather.valid_at!=self.target_time:raise ValueError('Weather valid time differs from target')
        if self.weather.issued_at!=self.target_time-timedelta(hours=48):raise ValueError('Use a fixed 48-hour-lead weather forecast to match training')
        return self

class ForecastResponse(StrictModel):
    region:str
    target:str
    origin:AwareDatetime
    target_time:AwareDatetime
    unit:Literal['MW']='MW'
    model:str='lightgbm_weather'
    p05:Nonnegative
    p50:Nonnegative
    p95:Nonnegative
    nominal_coverage:float=.9
    trained_through:str
    calibrated_through:str
    status:str='research model; coverage and operational suitability are not guaranteed'

class Bundle:
    def __init__(self,path):
        self.path=Path(path);self.config=json.loads((self.path/'config.json').read_text())
        hashes=json.loads((self.path/'checksums.json').read_text())
        required={'config.json'} | {f'{s}-q{q}.txt' for s in self.config['series'] for q in [.05,.5,.95]}
        if not required.issubset(hashes):raise ValueError('Unverified model configuration or weights')
        for name,digest in hashes.items():
            p=self.path/name
            if p.parent!=self.path or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise ValueError('Model checksum mismatch')
        self.models={s:[lgb.Booster(model_file=str(self.path/f'{s}-q{q}.txt')) for q in [.05,.5,.95]] for s in self.config['series']}
    def predict(self,req):
        if pd.Timestamp(req.origin)<pd.Timestamp(self.config['calibrated_through']):raise HTTPException(422,'Origin precedes model calibration availability')
        s=req.region+'_'+req.target;t=pd.Timestamp(req.target_time).tz_convert('UTC')
        values={'lag_49':req.lag49.value,'lag_168':req.lag168.value,'hour_sin':np.sin(2*np.pi*t.hour/24),'hour_cos':np.cos(2*np.pi*t.hour/24),'weekday':t.dayofweek,
            'temperature':req.weather.temperature,'wind_speed':req.weather.wind_speed,'radiation':req.weather.radiation}
        frame=pd.DataFrame([values])[self.config['series'][s]['features']]
        pred=np.sort([float(m.predict(frame,num_threads=1)[0]) for m in self.models[s]])
        if self.config['series'][s].get('mode')=='residual':pred+=req.lag168.value
        correction=self.config['correction'][s];low=max(0,pred[0]-correction);mid=max(0,pred[1]);high=max(mid,pred[2]+correction)
        return ForecastResponse(region=req.region,target=req.target,origin=req.origin,target_time=req.target_time,p05=low,p50=mid,p95=high,model=self.config['series'][s].get('selected','lightgbm_weather'),
            trained_through=self.config['trained_through'],calibrated_through=self.config['calibrated_through'])


def create_app(artifact_dir=None):
    path=Path(artifact_dir or os.environ.get('GRID_ARTIFACT_DIR',Path(__file__).resolve().parents[1]/'artifacts'))
    @asynccontextmanager
    async def lifespan(app):
        app.state.bundle=Bundle(path)
        yield
    app=FastAPI(title='Regional Grid Forecast API',version='1.0.0',lifespan=lifespan)
    @app.get('/health')
    def health():
        bundle=getattr(app.state,'bundle',None)
        if bundle is None:raise HTTPException(503,'Model not loaded')
        return {'status':'ready','model':'lightgbm_weather','series':sorted(bundle.models),'horizon_hours':24,'trained_through':bundle.config['trained_through']}
    @app.post('/v1/forecast',response_model=ForecastResponse)
    def forecast(req:ForecastRequest):
        bundle=getattr(app.state,'bundle',None)
        if bundle is None:raise HTTPException(503,'Model not loaded')
        return bundle.predict(req)
    return app

app=create_app()
