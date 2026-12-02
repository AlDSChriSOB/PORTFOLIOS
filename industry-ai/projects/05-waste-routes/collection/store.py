from functools import lru_cache
from contextlib import contextmanager
from pathlib import Path
import os,json
from uuid import uuid4
from datetime import datetime,timezone
from sqlalchemy import create_engine,MetaData,Table,Column,String,Integer,Text,select,insert,event
root=Path(__file__).resolve().parents[1]
metadata=MetaData()
plans=Table('collection_plans',metadata,Column('id',String(32),primary_key=True),Column('name',String(120)),Column('day',String(10)),Column('owner',String(80)),Column('status',String(20)),Column('version',Integer),Column('payload',Text),Column('created_utc',String(40)),Column('updated_utc',String(40)))
audit=Table('collection_audit',metadata,Column('id',String(32),primary_key=True),Column('plan_id',String(32)),Column('action',String(40)),Column('actor',String(80)),Column('note',Text),Column('before',Text),Column('after',Text),Column('time_utc',String(40)))
def url():
    u=os.getenv('DATABASE_URL')
    if u:return u.replace('postgresql://','postgresql+psycopg://',1)
    p=root/'state';p.mkdir(exist_ok=True);return 'sqlite:///'+str(p/'collection.sqlite')
@lru_cache(maxsize=8)
def engine(u):
    e=create_engine(u,connect_args={'check_same_thread':False,'timeout':30} if u.startswith('sqlite') else {},pool_pre_ping=True);metadata.create_all(e);return e
@contextmanager
def connection(write=False):
    e=engine(url())
    if write:
        with e.begin() as c:
            if e.dialect.name=='sqlite':c.exec_driver_sql('BEGIN IMMEDIATE')
            yield c
    else:
        with e.connect() as c:yield c

def now():return datetime.now(timezone.utc).isoformat()
def decoded(row):
    r=dict(row);r['scenario']=json.loads(r.pop('payload'));return r

def log(c,id,action,actor,note,before,after):c.execute(insert(audit).values(id=uuid4().hex,plan_id=id,action=action,actor=actor,note=note,before=json.dumps(before),after=json.dumps(after),time_utc=now()))
