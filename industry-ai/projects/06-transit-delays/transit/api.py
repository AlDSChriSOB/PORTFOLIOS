import os,json,secrets,csv,io,threading,time,zipfile
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI,APIRouter,Depends,Header,HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse,JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy import select,insert,update
from sqlalchemy.exc import DBAPIError,IntegrityError
import requests
from . import domain,store
from ingest_source import derive
from google.protobuf.message import DecodeError
INTERVENTIONS={'monitor','controller_review','capacity_review','passenger_information_review'}
OUTCOMES={'review_completed','no_action_required','follow_up'}
refresh_lock=threading.Lock()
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
class Actor(Strict):actor:str=Field(default='operator',min_length=1,max_length=80)
class Create(Strict):
 trip_id:str=Field(min_length=1,max_length=100)
 owner:str=Field(default='unassigned',min_length=1,max_length=80)
 intervention:str
 actor:str=Field(min_length=1,max_length=80)
 note:str=Field(min_length=3,max_length=2000)
class Decision(Strict):
 expected_version:int=Field(ge=1)
 status:str
 owner:str|None=Field(default=None,min_length=1,max_length=80)
 intervention:str|None=None
 outcome:str|None=None
 actor:str=Field(min_length=1,max_length=80)
 note:str=Field(min_length=3,max_length=2000)
def access(x_operator_key:str|None=Header(default=None)):
 key=os.getenv('APP_TOKEN','')
 if key and (not x_operator_key or not secrets.compare_digest(key,x_operator_key)):raise HTTPException(401,'Enter the operator key.')
def get(c,id):
 row=c.execute(select(store.plans).where(store.plans.c.id==id)).mappings().first()
 if row is None:raise HTTPException(404,'Service case not found.')
 return row
app=FastAPI(title='Transit Service Control Desk',version='1.0.0')
@app.exception_handler(RequestValidationError)
async def invalid(req,exc):return JSONResponse(status_code=422,content={'detail':[{'loc':list(e['loc']),'msg':e['msg']} for e in exc.errors()]})
@app.exception_handler(IntegrityError)
async def conflict(req,exc):return JSONResponse(status_code=409,content={'detail':'A concurrent or duplicate active case conflicted. Refresh; no partial change was saved.'})
@app.exception_handler(DBAPIError)
async def unavailable(req,exc):return JSONResponse(status_code=503,content={'detail':'Database unavailable; retry after recovery.'})
@app.get('/health')
def health():
 with store.connection() as c:c.execute(select(1))
 return dict(status='ok',product='transit-control-desk')
r=APIRouter(prefix='/api',dependencies=[Depends(access)])
@r.post('/demo')
def demo(p:Actor):return domain.save_snapshot(domain.bundled())
@r.post('/refresh')
def refresh(p:Actor):
 if not refresh_lock.acquire(blocking=False):raise HTTPException(409,'A provider refresh is already running.')
 try:
  def fetch(url,cap):
   response=requests.get(url,timeout=120);response.raise_for_status()
   if len(response.content)>cap:raise ValueError('Provider response exceeds the supported feed size.')
   return response.content
  trips=fetch('https://cdn.mbta.com/realtime/TripUpdates.pb',15000000);vehicles=fetch('https://cdn.mbta.com/realtime/VehiclePositions.pb',5000000)
  cache=domain.ROOT/'state';cache.mkdir(exist_ok=True);file=cache/'static-gtfs.zip'
  if not file.exists() or time.time()-file.stat().st_mtime>24*3600:
   raw=fetch('https://cdn.mbta.com/MBTA_GTFS.zip',100000000);
   if zipfile.ZipFile(io.BytesIO(raw)).testzip() is not None:raise zipfile.BadZipFile('Invalid CRC')
   temp=file.with_suffix('.tmp');temp.write_bytes(raw);temp.replace(file)
  payload=derive(trips,vehicles,file.read_bytes())
  if payload['meta']['trip_feed_timestamp']>int(time.time())+300:raise ValueError('Provider timestamp is in the future.')
  return domain.save_snapshot(payload)
 except (requests.RequestException,ValueError,KeyError,zipfile.BadZipFile,DecodeError) as e:raise HTTPException(503,'Provider refresh failed validation or is unavailable. The previous workspace snapshot is preserved.') from e
 finally:refresh_lock.release()
@r.get('/overview')
def overview(route_id:str|None=None,review_only:bool=False):return domain.overview(route_id,review_only)
@r.get('/trips/{id}')
def trip(id:str):return domain.trip(id)
@r.get('/snapshots')
def snapshots():
 with store.connection() as c:return [dict(x) for x in c.execute(select(store.snapshots.c.id,store.snapshots.c.feed_timestamp,store.snapshots.c.received_utc).order_by(store.snapshots.c.feed_timestamp.desc())).mappings()]
@r.get('/cases')
def cases():
 with store.connection() as c:return [store.decoded(x) for x in c.execute(select(store.plans).order_by(store.plans.c.created_utc.desc(),store.plans.c.id)).mappings()]
@r.post('/cases',status_code=201)
def create(p:Create):
 if p.intervention not in INTERVENTIONS:raise HTTPException(422,'Choose a supported review intervention.')
 details=domain.trip(p.trip_id);sid=details['snapshot_id'];snapshot=domain.snapshot(sid);events=details['events'];service_date=events[0]['service_date'];stamp=store.now();row=dict(id=uuid4().hex,name='Trip '+p.trip_id,trip_id=p.trip_id,service_date=service_date,snapshot_id=sid,intervention=p.intervention,outcome=None,owner=p.owner,status='open',version=1,payload=json.dumps(dict(trip=details,source=snapshot['meta'])),created_utc=stamp,updated_utc=stamp)
 with store.connection(write=True) as c:
  if c.execute(select(store.plans.c.id).where(store.plans.c.trip_id==p.trip_id,store.plans.c.service_date==service_date,store.plans.c.status.in_(['open','assigned','in_progress']))).first():raise HTTPException(409,'This service-day trip already has an active case.')
  c.execute(insert(store.plans).values(**row));store.log(c,row['id'],'created',p.actor,p.note,None,store.decoded(row))
 return store.decoded(row)
@r.patch('/cases/{id}')
def change(id:str,p:Decision):
 with store.connection(write=True) as c:
  old=get(c,id)
  if old['version']!=p.expected_version:raise HTTPException(409,'Case changed; refresh before saving.')
  allowed={'open':{'assigned','cancelled'},'assigned':{'in_progress','cancelled'},'in_progress':{'resolved','cancelled'},'resolved':set(),'cancelled':set()}
  if p.status not in allowed[old['status']]:raise HTTPException(409,'That case status transition is not allowed.')
  row=dict(old)
  if p.owner:row['owner']=p.owner
  if p.status in ['assigned','in_progress'] and row['owner']=='unassigned':raise HTTPException(422,'Assign an owner first.')
  if p.intervention:
   if p.intervention not in INTERVENTIONS:raise HTTPException(422,'Unsupported intervention.')
   row['intervention']=p.intervention
  if p.status=='resolved':
   if p.outcome not in OUTCOMES:raise HTTPException(422,'Record a supported outcome before resolving the review.')
   row['outcome']=p.outcome
  row.update(status=p.status,version=old['version']+1,updated_utc=store.now());result=c.execute(update(store.plans).where(store.plans.c.id==id,store.plans.c.version==old['version']).values(**row))
  if result.rowcount!=1:raise HTTPException(409,'Case changed concurrently; refresh.')
  store.log(c,id,'updated',p.actor,p.note,store.decoded(old),store.decoded(row));return store.decoded(row)
@r.get('/cases/{id}/audit')
def audit(id:str):
 with store.connection() as c:
  get(c,id);return [dict(x) for x in c.execute(select(store.audit).where(store.audit.c.plan_id==id).order_by(store.audit.c.time_utc,store.audit.c.id)).mappings()]
@r.get('/cases/{id}/export')
def report(id:str):
 with store.connection() as c:p=store.decoded(get(c,id))
 return dict(case=p,audit=audit(id),exported_utc=store.now(),note='Recorded review actions are not proof of a change to transit service or a passenger notification.')
@r.get('/export/cases.csv')
def manifest():
 rows=cases();columns=['id','trip_id','service_date','status','owner','intervention','outcome','version'];out=io.StringIO();w=csv.writer(out);w.writerow(columns)
 for row in rows:w.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')) else v for v in [row[k] for k in columns]])
 return Response(out.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=transit-service-cases.csv'})
app.include_router(r)
@app.get('/',response_class=HTMLResponse)
def index():return (domain.ROOT/'web/index.html').read_text()
app.mount('/static',StaticFiles(directory=domain.ROOT/'web'),name='static')
