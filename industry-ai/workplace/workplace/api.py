from pathlib import Path
from datetime import date
from uuid import uuid4
import csv
import io
import json
import os
import secrets
from fastapi import FastAPI,APIRouter,Depends,Header,HTTPException
from fastapi.responses import HTMLResponse,JSONResponse,Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from sqlalchemy import select,insert,update,func
from sqlalchemy.exc import IntegrityError,DBAPIError
from . import config,db,meter

TRANSITIONS={'open':{'assigned','cancelled'},'assigned':{'open','in_progress','cancelled'},'in_progress':{'completed','cancelled'},'completed':set(),'cancelled':set()}
OUTCOMES={'no_issue','meter_issue','data_issue','follow_up'}

def access(x_operator_key:str|None=Header(default=None)):
    key=os.getenv('APP_TOKEN','')
    if key and (x_operator_key is None or not secrets.compare_digest(key,x_operator_key)):
        raise HTTPException(401,'Enter the operator key to open this workspace.')

class StrictModel(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    @model_validator(mode='after')
    def meaningful_text(self):
        for name in ['actor','note','source','reason']:
            value=getattr(self,name,None)
            if isinstance(value,str):
                value=value.strip()
                if len(value)<(1 if name=='actor' else 3):raise ValueError('Enter meaningful '+name+' text.')
                setattr(self,name,value)
        return self
class ImportRequest(StrictModel):
    csv_text:str=Field(min_length=1,max_length=10000000)
    source:str=Field(min_length=3,max_length=160)
    timezone:str=Field(default='Europe/London',max_length=64)
    actor:str=Field(default='operator',min_length=1,max_length=80)
class Actor(StrictModel):actor:str=Field(default='operator',min_length=1,max_length=80)
class OrderCreate(StrictModel):
    asset_id:str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    reason:str=Field(min_length=3,max_length=2000)
    priority:int=Field(default=50,ge=1,le=100)
    assignee:str=Field(default='',max_length=80)
    due_date:str|None=None
    actor:str=Field(min_length=1,max_length=80)
    @field_validator('due_date')
    @classmethod
    def valid_due(cls,value):
        if value is not None:date.fromisoformat(value)
        return value
class OrderChange(StrictModel):
    expected_version:int=Field(ge=1)
    status:str|None=None
    assignee:str|None=Field(default=None,max_length=80)
    due_date:str|None=None
    outcome:str|None=None
    actor:str=Field(min_length=1,max_length=80)
    note:str=Field(min_length=3,max_length=2000)
    @field_validator('actor','note')
    @classmethod
    def meaningful(cls,value):
        if not value.strip():raise ValueError('Enter meaningful operator and decision text.')
        return value.strip()
    @field_validator('due_date')
    @classmethod
    def valid_due(cls,value):
        if value is not None:date.fromisoformat(value)
        return value
class MeterRules(StrictModel):
    coverage_min:float=Field(default=.95,ge=.5,le=1)
    ratio_high:float=Field(default=2,ge=1.1,le=10)
    ratio_low:float=Field(default=.5,ge=0,le=.9)
    flat_readings:int=Field(default=12,ge=2,le=336)
    absolute_change_kwh:float=Field(default=.1,ge=0,le=1000)
    inspection_budget:int=Field(default=10,ge=1,le=100)
class RuleChange(StrictModel):
    expected_version:int=Field(ge=0)
    rules:MeterRules
    actor:str=Field(min_length=1,max_length=80)
    note:str=Field(min_length=3,max_length=2000)

def current_settings():
    with db.connection() as c:
        row=c.execute(select(db.settings).where(db.settings.c.domain==config.kind())).mappings().first()
    return dict(rules=json.loads(row['payload']),version=row['version']) if row else dict(rules=meter.DEFAULTS,version=0)

def safe_csv(rows,columns):
    out=io.StringIO();writer=csv.writer(out);writer.writerow(columns)
    for r in rows:
        values=[]
        for column in columns:
            value=r.get(column,'')
            if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@','\t','\r')):value="'"+value
            values.append(value)
        writer.writerow(values)
    return out.getvalue()


def make_app():
    app=FastAPI(title='Smart Meter Monitoring & Inspection Manager',version='1.0.0')
    @app.exception_handler(RequestValidationError)
    async def validation(request,exc):return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg']} for e in exc.errors()]})
    @app.exception_handler(IntegrityError)
    async def conflict(request,exc):return JSONResponse(status_code=409,content={'detail':'A concurrent update conflicted with this operation. Refresh and retry; the transaction was rolled back.'})
    @app.exception_handler(DBAPIError)
    async def unavailable(request,exc):return JSONResponse(status_code=503,content={'detail':'The database is temporarily unavailable. Retry when the service is healthy.'})
    @app.get('/health')
    def health():
        with db.connection() as c:c.execute(select(1))
        return dict(status='ok',product=config.kind(),version='1.0.0')
    @app.get('/api/info')
    def info():return dict(product=config.kind(),title=app.title,auth_enabled=bool(os.getenv('APP_TOKEN')),source_note='Historical public data demonstration. Inspection flags are not theft or fault findings.')
    router=APIRouter(prefix='/api',dependencies=[Depends(access)])
    @router.post('/imports')
    def import_data(request:ImportRequest):return meter.import_csv(request.csv_text,request.source,request.timezone,request.actor)
    @router.post('/demo')
    def demo(request:Actor):return meter.demo(request.actor)
    @router.get('/overview')
    def overview():return meter.overview(current_settings()['rules'])
    @router.get('/meters/{meter_id}')
    def history(meter_id:str):return meter.history(meter_id)
    @router.get('/settings')
    def settings():return current_settings()
    @router.patch('/settings')
    def change_settings(request:RuleChange):
        with db.connection(write=True) as c:
            prior=c.execute(select(db.settings).where(db.settings.c.domain==config.kind())).mappings().first()
            version=prior['version'] if prior else 0
            if request.expected_version!=version:raise HTTPException(409,'Rules changed; refresh before saving.')
            data=dict(payload=request.rules.model_dump_json(),version=version+1)
            if prior:
                result=c.execute(update(db.settings).where(db.settings.c.domain==config.kind(),db.settings.c.version==version).values(**data))
                if result.rowcount!=1:raise HTTPException(409,'Rules changed concurrently.')
            else:c.execute(insert(db.settings).values(domain=config.kind(),**data))
            db.log(c,'settings',config.kind(),'rules_updated',request.actor,request.note,before=dict(prior) if prior else None,after=data)
        return dict(rules=request.rules.model_dump(),version=version+1)
    @router.get('/workorders')
    def list_orders(status:str|None=None):
        if status is not None and status not in TRANSITIONS:raise HTTPException(422,'Unknown inspection status.')
        with db.connection() as c:
            q=select(db.orders).where(db.orders.c.domain==config.kind())
            if status:q=q.where(db.orders.c.status==status)
            return [dict(r) for r in c.execute(q.order_by(db.orders.c.priority.desc(),db.orders.c.created_utc,db.orders.c.id)).mappings()]
    @router.post('/workorders',status_code=201)
    def create_order(request:OrderCreate):
        with db.connection(write=True) as c:
            if not c.execute(select(db.readings.c.meter_id).where(db.readings.c.meter_id==request.asset_id).limit(1)).first():raise HTTPException(404,'Meter not found.')
            existing=c.execute(select(db.orders.c.id).where(db.orders.c.domain==config.kind(),db.orders.c.asset_id==request.asset_id,db.orders.c.status.not_in(['completed','cancelled']))).first()
            if existing:raise HTTPException(409,'This meter already has an open inspection; update it instead.')
            stamp=db.utc_now();row=dict(id=uuid4().hex,domain=config.kind(),asset_id=request.asset_id,reason=request.reason.strip(),priority=request.priority,
                status='assigned' if request.assignee.strip() else 'open',assignee=request.assignee.strip(),due_date=request.due_date,outcome=None,version=1,created_utc=stamp,updated_utc=stamp)
            c.execute(insert(db.orders).values(**row));db.log(c,'workorder',row['id'],'created',request.actor,request.reason,after=row)
            return row
    @router.patch('/workorders/{identity}')
    def update_order(identity:str,request:OrderChange):
        with db.connection(write=True) as c:
            old=c.execute(select(db.orders).where(db.orders.c.id==identity,db.orders.c.domain==config.kind())).mappings().first()
            if old is None:raise HTTPException(404,'Inspection not found.')
            if old['version']!=request.expected_version:raise HTTPException(409,'Inspection changed; refresh before updating.')
            row=dict(old);target=request.status or old['status']
            if target!=old['status'] and target not in TRANSITIONS[old['status']]:raise HTTPException(409,'That status transition is not allowed.')
            if old['status'] in ['completed','cancelled']:raise HTTPException(409,'Closed decisions are immutable; create a follow-up inspection.')
            if request.assignee is not None:row['assignee']=request.assignee.strip()
            if 'due_date' in request.model_fields_set:row['due_date']=request.due_date
            if target in ['assigned','in_progress'] and not row['assignee']:raise HTTPException(422,'Assign an owner before starting this inspection.')
            if target=='completed':
                if request.outcome not in OUTCOMES:raise HTTPException(422,'Record a supported inspection outcome before completion.')
                row['outcome']=request.outcome
            if target=='open':row['assignee']=''
            row.update(status=target,version=old['version']+1,updated_utc=db.utc_now())
            result=c.execute(update(db.orders).where(db.orders.c.id==identity,db.orders.c.domain==config.kind(),db.orders.c.version==old['version']).values(**row))
            if result.rowcount!=1:raise HTTPException(409,'Inspection changed concurrently.')
            db.log(c,'workorder',identity,'updated',request.actor,request.note,before=dict(old),after=row)
            return row
    @router.get('/audit')
    def audit(entity_id:str|None=None):return db.list_audit(entity_id)
    @router.get('/export/workorders.csv')
    def export_orders():
        rows=list_orders();columns=['id','asset_id','priority','status','assignee','due_date','outcome','reason','version','created_utc','updated_utc']
        return Response(safe_csv(rows,columns),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=inspection-orders.csv'})
    @router.get('/export/audit.json')
    def export_audit():return dict(exported_utc=db.utc_now(),workorders=list_orders(),audit=db.list_audit())
    @router.get('/report')
    def report():
        summary=overview();rows=list_orders()
        return dict(generated_utc=db.utc_now(),data_as_of=summary['as_of'],meters=summary['meters'],recorded_kwh=summary['kwh'],
                    inspection_candidates=summary.get('inspection_candidates',0),work_orders=summary['work_orders'],completed_outcomes={outcome:sum(r['outcome']==outcome for r in rows) for outcome in OUTCOMES},
                    note='Recorded inspection outcomes are operator decisions, not model-verified theft or fault labels.')
    app.include_router(router)
    @app.get('/',response_class=HTMLResponse)
    def index():return (config.PACKAGE/'web/meter.html').read_text()
    app.mount('/static',StaticFiles(directory=config.PACKAGE/'web'),name='static')
    return app

app=make_app()
