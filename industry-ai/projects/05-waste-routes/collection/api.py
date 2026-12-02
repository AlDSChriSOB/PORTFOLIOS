import json,os,secrets,io,csv
from uuid import uuid4
from fastapi import FastAPI,APIRouter,Depends,Header,HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse,JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select,insert,update
from sqlalchemy.exc import DBAPIError
from . import domain,store
class Strict(BaseModel):
 model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
 @model_validator(mode='after')
 def meaningful(self):
  for key in ['name','owner','actor','note']:
   value=getattr(self,key,None)
   if isinstance(value,str):
    value=value.strip()
    if len(value)<(3 if key in ['name','note'] else 1):raise ValueError('Enter meaningful '+key+' text.')
    setattr(self,key,value)
  return self
class Route(Strict):
 bin_ids:list[str]=Field(min_length=1,max_length=32)
 depot_id:str
 vehicles:int=Field(default=2,ge=1,le=8)
 max_stops:int=Field(default=10,ge=1,le=32)
 service_minutes:float=Field(default=5,ge=1,le=60)
 max_minutes:int=Field(default=240,ge=10,le=720)
 as_of:str=Field(default='2021-05-03',pattern=r'^\d{4}-\d{2}-\d{2}$')
class Create(Strict):
 name:str=Field(min_length=3,max_length=120)
 owner:str=Field(min_length=1,max_length=80)
 actor:str=Field(min_length=1,max_length=80)
 note:str=Field(min_length=3,max_length=2000)
 route:Route
class Decision(Strict):
 expected_version:int=Field(ge=1)
 status:str
 owner:str|None=Field(default=None,min_length=1,max_length=80)
 actor:str=Field(min_length=1,max_length=80)
 note:str=Field(min_length=3,max_length=2000)
 access_checked:bool=False
 streams_checked:bool=False
 readiness_checked:bool=False
class Stop(Strict):
 expected_version:int=Field(ge=1)
 status:str
 actor:str=Field(min_length=1,max_length=80)
 note:str=Field(min_length=3,max_length=2000)
def access(x_operator_key:str|None=Header(default=None)):
 key=os.getenv('APP_TOKEN','')
 if key and (not x_operator_key or not secrets.compare_digest(key,x_operator_key)):raise HTTPException(401,'Enter the operator key.')
def calculate(r):
 review=domain.overview(r.as_of);s=domain.route(r.bin_ids,r.depot_id,r.vehicles,r.max_stops,r.service_minutes,r.max_minutes);s['as_of']=r.as_of;s['observations']=[x for x in review['rows'] if x['bin_id'] in r.bin_ids];return s

def get(c,id):
 row=c.execute(select(store.plans).where(store.plans.c.id==id)).mappings().first()
 if row is None:raise HTTPException(404,'Collection plan not found.')
 return row

def write(c,old,row,actor,note,action):
 row.update(version=old['version']+1,updated_utc=store.now());result=c.execute(update(store.plans).where(store.plans.c.id==old['id'],store.plans.c.version==old['version']).values(**row))
 if result.rowcount!=1:raise HTTPException(409,'Plan changed concurrently; refresh before updating.')
 store.log(c,row['id'],action,actor,note,store.decoded(old),store.decoded(row));return store.decoded(row)
app=FastAPI(title='Waste Collection Route Manager',version='1.0.0')
@app.exception_handler(RequestValidationError)
async def invalid(req,exc):return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg']} for e in exc.errors()]})
@app.exception_handler(DBAPIError)
async def unavailable(req,exc):return JSONResponse(status_code=503,content={'detail':'Database unavailable; no decision saved. Retry after recovery.'})
@app.get('/health')
def health():
 with store.connection() as c:c.execute(select(1))
 return dict(status='ok',product='waste-collection-operations')
r=APIRouter(prefix='/api',dependencies=[Depends(access)])
@r.get('/overview')
def overview(as_of:str='2021-05-03'):return domain.overview(as_of)
@r.get('/bins/{id}')
def history(id:str):return domain.history(id)
@r.get('/forecast-check')
def check():return domain.forecast_check()
@r.post('/routes/preview')
def preview(request:Route):return calculate(request)
@r.get('/plans')
def plans():
 with store.connection() as c:return [store.decoded(x) for x in c.execute(select(store.plans).order_by(store.plans.c.created_utc.desc(),store.plans.c.id)).mappings()]
@r.post('/plans',status_code=201)
def create(p:Create):
 s=calculate(p.route);stamp=store.now();row=dict(id=uuid4().hex,name=p.name,day=p.route.as_of,owner=p.owner,status='draft',version=1,payload=json.dumps(s),created_utc=stamp,updated_utc=stamp)
 with store.connection(write=True) as c:c.execute(insert(store.plans).values(**row));store.log(c,row['id'],'created',p.actor,p.note,None,store.decoded(row))
 return store.decoded(row)
@r.patch('/plans/{id}')
def change(id:str,p:Decision):
 with store.connection(write=True) as c:
  old=get(c,id)
  if old['version']!=p.expected_version:raise HTTPException(409,'Plan changed; refresh before saving.')
  allowed={'draft':{'assigned','cancelled'},'assigned':{'in_progress','cancelled'},'in_progress':{'completed','cancelled'},'completed':set(),'cancelled':set()}
  if p.status not in allowed[old['status']]:raise HTTPException(409,'That collection status transition is not allowed.')
  row=dict(old);s=json.loads(row['payload'])
  if p.owner:row['owner']=p.owner
  if p.status=='assigned':
   if not (p.access_checked and p.streams_checked and p.readiness_checked):raise HTTPException(422,'Confirm road access, waste-stream segregation and sensor/readiness review before assigning collection.')
   s['supervisor_confirmation']=dict(access_checked=True,streams_checked=True,readiness_checked=True,actor=p.actor,note=p.note,time_utc=store.now());row['payload']=json.dumps(s)
  if p.status=='completed' and any(x['status']=='pending' for route in s['routes'] for x in route['stops']):raise HTTPException(422,'Record collected or missed outcomes for every stop before completing the shift.')
  row['status']=p.status;return write(c,old,row,p.actor,p.note,'status_changed')
@r.patch('/plans/{id}/stops/{bin_id}')
def stop(id:str,bin_id:str,p:Stop):
 if p.status not in ['collected','missed']:raise HTTPException(422,'Record collected or missed with a decision note.')
 with store.connection(write=True) as c:
  old=get(c,id)
  if old['version']!=p.expected_version:raise HTTPException(409,'Plan changed; refresh before saving.')
  if old['status']!='in_progress':raise HTTPException(409,'Start the assigned shift before recording stop outcomes.')
  row=dict(old);s=json.loads(row['payload']);stops=[x for route in s['routes'] for x in route['stops']];target=next((x for x in stops if x['bin_id']==bin_id),None)
  if target is None:raise HTTPException(404,'Stop is not in this plan.')
  if target['status']!='pending':raise HTTPException(409,'This stop outcome is final; record follow-up work in a new plan.')
  target.update(status=p.status,decision_note=p.note,actor=p.actor,recorded_utc=store.now());s['completed_stops']=sum(x['status']=='collected' for x in stops);s['missed_stops']=sum(x['status']=='missed' for x in stops);row['payload']=json.dumps(s);return write(c,old,row,p.actor,p.note,'stop_'+p.status)
@r.get('/plans/{id}/audit')
def audit(id:str):
 with store.connection() as c:
  get(c,id);return [dict(x) for x in c.execute(select(store.audit).where(store.audit.c.plan_id==id).order_by(store.audit.c.time_utc,store.audit.c.id)).mappings()]
@r.get('/plans/{id}/export')
def report(id:str):
 with store.connection() as c:p=store.decoded(get(c,id))
 return dict(plan=p,audit=audit(id),provenance=domain.source()[3],exported_utc=store.now())
@r.get('/plans/{id}/manifest.csv')
def manifest(id:str):
 with store.connection() as c:p=store.decoded(get(c,id))
 if p['status'] in ['draft','cancelled']:raise HTTPException(409,'Assign the reviewed route before exporting a collection manifest.')
 out=io.StringIO();w=csv.writer(out);w.writerow(['plan','owner','reference_date','vehicle','sequence','bin_id','latitude','longitude','description','outcome','decision_note'])
 safe=lambda s:"'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@','\t','\r')) else s
 for route in p['scenario']['routes']:
  for s in route['stops']:w.writerow([safe(p['name']),safe(p['owner']),p['day'],route['vehicle'],s['sequence'],s['bin_id'],s['latitude'],s['longitude'],safe(s['description']),s['status'],safe(s['decision_note'])])
 return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=collection-manifest.csv'})
app.include_router(r)
@app.get('/',response_class=HTMLResponse)
def index():return (domain.ROOT/'web/index.html').read_text()
app.mount('/static',StaticFiles(directory=domain.ROOT/'web'),name='static')
