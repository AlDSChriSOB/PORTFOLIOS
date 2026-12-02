import csv,io,json,os,secrets
from datetime import date
from uuid import uuid4
from fastapi import FastAPI,APIRouter,Depends,Header,HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse,JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from sqlalchemy import select,insert,update
from sqlalchemy.exc import IntegrityError,DBAPIError
from . import data,store
class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    @model_validator(mode='after')
    def text(self):
        for key in ['name','owner','actor','note']:
            value=getattr(self,key,None)
            if isinstance(value,str):
                value=value.strip()
                if len(value)<(3 if key in ['name','note'] else 1):raise ValueError('Enter meaningful '+key+' text.')
                setattr(self,key,value)
        return self
class Scenario(Strict):
    day:str=Field(pattern=r'^\d{4}-\d{2}-\d{2}$')
    start_hour:int=Field(default=8,ge=0,le=23)
    hours:int=Field(default=8,ge=1,le=24)
    crews:int=Field(default=20,ge=1,le=300)
    service_minutes:float=Field(default=45,ge=5,le=240)
    target_utilization:float=Field(default=.75,ge=.1,le=.95)
    allocations:dict[str,int]|None=None
    @model_validator(mode='after')
    def constraints(self):
        date.fromisoformat(self.day)
        if self.start_hour+self.hours>24:raise ValueError('A shift must end by local midnight; create separate shifts for an overnight roster.')
        if self.allocations is not None and any(isinstance(v,bool) or v<0 or v>300 for v in self.allocations.values()):raise ValueError('Zone crews must be nonnegative integers up to 300.')
        return self
class PlanCreate(Strict):
    name:str=Field(min_length=3,max_length=120)
    owner:str=Field(min_length=1,max_length=80)
    actor:str=Field(min_length=1,max_length=80)
    note:str=Field(min_length=3,max_length=2000)
    scenario:Scenario
class PlanChange(Strict):
    expected_version:int=Field(ge=1)
    actor:str=Field(min_length=1,max_length=80)
    note:str=Field(min_length=3,max_length=2000)
    status:str|None=None
    owner:str|None=Field(default=None,min_length=1,max_length=80)
    scenario:Scenario|None=None

def access(x_operator_key:str|None=Header(default=None)):
    key=os.getenv('APP_TOKEN','')
    if key and (not x_operator_key or not secrets.compare_digest(key,x_operator_key)):raise HTTPException(401,'Enter the operator key.')
def calculate(s):return data.scenario(s.day,s.start_hour,s.hours,s.crews,s.service_minutes,s.target_utilization,s.allocations)
def get_plan(c,id):
    row=c.execute(select(store.plans).where(store.plans.c.id==id)).mappings().first()
    if row is None:raise HTTPException(404,'Shift plan not found.')
    return row
app=FastAPI(title='Emergency Workload & Shift Planner',version='1.0.0')
@app.exception_handler(RequestValidationError)
async def invalid(request,exc):return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg']} for e in exc.errors()]})
@app.exception_handler(DBAPIError)
async def unavailable(request,exc):return JSONResponse(status_code=503,content={'detail':'Database unavailable; no decision was saved. Retry after recovery.'})
@app.get('/health')
def health():
    with store.connection() as c:c.execute(select(1))
    return dict(status='ok',product='emergency-shift-planning')
r=APIRouter(prefix='/api',dependencies=[Depends(access)])
@r.get('/overview')
def overview():return data.summary()
@r.get('/forecast')
def forecast(day:str='2025-10-01'):return data.forecast(day)
@r.get('/validation')
def validation(day:str='2025-10-01'):return data.validation(day)
@r.post('/scenario')
def scenario(s:Scenario):return calculate(s)
@r.get('/plans')
def plans():
    with store.connection() as c:return [store.decoded(x) for x in c.execute(select(store.plans).order_by(store.plans.c.created_utc.desc(),store.plans.c.id)).mappings()]
@r.post('/plans',status_code=201)
def create(p:PlanCreate):
    s=calculate(p.scenario);stamp=store.now();row=dict(id=uuid4().hex,name=p.name,day=p.scenario.day,owner=p.owner,status='draft',version=1,payload=json.dumps(s),created_utc=stamp,updated_utc=stamp)
    with store.connection(write=True) as c:
        c.execute(insert(store.plans).values(**row));store.log(c,row['id'],'created',p.actor,p.note,None,store.decoded(row))
    return store.decoded(row)
@r.patch('/plans/{id}')
def change(id:str,p:PlanChange):
    # The submitted scenario is always recalculated server-side, never accepted as an invented result.
    calculated=calculate(p.scenario) if p.scenario else None
    with store.connection(write=True) as c:
        old=get_plan(c,id)
        if old['version']!=p.expected_version:raise HTTPException(409,'Plan changed; refresh before saving.')
        if old['status'] in ['approved','cancelled']:raise HTTPException(409,'Final decisions are immutable; create a new plan for a revised shift.')
        status=p.status or old['status'];allowed={'draft':{'draft','review','cancelled'},'review':{'draft','review','approved','cancelled'}}
        if status not in allowed[old['status']]:raise HTTPException(409,'Move the draft to review before approving it.')
        if old['status']=='review' and calculated is not None and status!='draft':raise HTTPException(409,'Return a reviewed plan to draft before changing its allocations.')
        row=dict(old)
        if calculated is not None:row.update(payload=json.dumps(calculated),day=p.scenario.day)
        if p.owner is not None:row['owner']=p.owner
        row.update(status=status,version=old['version']+1,updated_utc=store.now())
        result=c.execute(update(store.plans).where(store.plans.c.id==id,store.plans.c.version==old['version']).values(**row))
        if result.rowcount!=1:raise HTTPException(409,'Plan changed concurrently; refresh.')
        store.log(c,id,'updated',p.actor,p.note,store.decoded(old),store.decoded(row))
    return store.decoded(row)
@r.get('/plans/{id}/audit')
def audit(id:str):
    with store.connection() as c:
        get_plan(c,id)
        return [dict(x) for x in c.execute(select(store.audit).where(store.audit.c.plan_id==id).order_by(store.audit.c.time_utc,store.audit.c.id)).mappings()]
@r.get('/plans/{id}/export')
def export(id:str):
    with store.connection() as c:plan=store.decoded(get_plan(c,id))
    return dict(plan=plan,audit=audit(id),provenance=data.source()[1],exported_utc=store.now())
@r.get('/plans/{id}/manifest.csv')
def manifest(id:str):
    with store.connection() as c:plan=store.decoded(get_plan(c,id))
    if plan['status']!='approved':raise HTTPException(409,'Approve the reviewed plan before exporting a staffing manifest.')
    out=io.StringIO();w=csv.writer(out);w.writerow(['plan','day','start_hour','hours','owner','zone','crews','expected_calls','assumed_service_minutes','target_utilization'])
    safe=lambda s:"'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@','\t','\r')) else s
    s=plan['scenario']
    for row in s['rows']:w.writerow([safe(plan['name']),s['day'],s['start_hour'],s['hours'],safe(plan['owner']),row['zone'],row['crews'],row['expected_calls'],s['service_minutes'],s['target_utilization']])
    return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=shift-staffing-manifest.csv'})
app.include_router(r)
@app.get('/',response_class=HTMLResponse)
def index():return (data.ROOT/'web/index.html').read_text()
app.mount('/static',StaticFiles(directory=data.ROOT/'web'),name='static')
