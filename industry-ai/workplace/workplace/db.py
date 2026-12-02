from contextlib import contextmanager
from functools import lru_cache
import json
from uuid import uuid4
from datetime import datetime,timezone
from sqlalchemy import MetaData,Table,Column,String,Integer,Float,Text,create_engine,event,select,Index,insert,update
from .config import database_url,kind

metadata=MetaData()
readings=Table('meter_readings',metadata,Column('meter_id',String(64),primary_key=True),Column('timestamp',String(32),primary_key=True),Column('kwh',Float,nullable=True))
imports=Table('workspace_imports',metadata,Column('domain',String(20),primary_key=True),Column('id',String(64),primary_key=True),Column('source',String(160)),Column('timezone',String(64)),Column('sha256',String(64)),Column('rows',Integer),Column('inserted',Integer),Column('duplicates',Integer),Column('created_utc',String(40)))
orders=Table('work_orders',metadata,Column('id',String(32),primary_key=True),Column('domain',String(20),nullable=False,index=True),Column('asset_id',String(64)),Column('reason',Text),Column('priority',Integer),Column('status',String(24)),Column('assignee',String(80)),Column('due_date',String(10),nullable=True),Column('outcome',String(40),nullable=True),Column('version',Integer),Column('created_utc',String(40)),Column('updated_utc',String(40)))
Index('uq_active_work_order',orders.c.domain,orders.c.asset_id,unique=True,sqlite_where=orders.c.status.in_(['open','assigned','in_progress']),postgresql_where=orders.c.status.in_(['open','assigned','in_progress']))
audit=Table('workspace_audit',metadata,Column('id',String(32),primary_key=True),Column('domain',String(20),nullable=False,index=True),Column('entity_type',String(24)),Column('entity_id',String(64)),Column('action',String(40)),Column('before',Text),Column('after',Text),Column('actor',String(80)),Column('note',Text),Column('time_utc',String(40)))
settings=Table('workspace_settings',metadata,Column('domain',String(20),primary_key=True),Column('payload',Text),Column('version',Integer))

@lru_cache(maxsize=8)
def engine_for(url):
    e=create_engine(url,connect_args={'check_same_thread':False,'timeout':30} if url.startswith('sqlite') else {},pool_pre_ping=True)
    if url.startswith('sqlite'):
        @event.listens_for(e,'connect')
        def sqlite_setup(conn,_):
            cursor=conn.cursor();cursor.execute('PRAGMA foreign_keys=ON');cursor.execute('PRAGMA busy_timeout=30000');cursor.close()
    metadata.create_all(e)
    return e

@contextmanager
def connection(write=False):
    e=engine_for(database_url())
    if write:
        with e.begin() as conn:
            if e.dialect.name=='sqlite':conn.exec_driver_sql('BEGIN IMMEDIATE')
            yield conn
    else:
        with e.connect() as conn:yield conn

def utc_now():return datetime.now(timezone.utc).isoformat()
def log(conn,entity_type,entity_id,action,actor,note,before=None,after=None):
    conn.execute(insert(audit).values(id=uuid4().hex,domain=kind(),entity_type=entity_type,entity_id=entity_id,action=action,before=json.dumps(before,default=str),after=json.dumps(after,default=str),actor=actor,note=note,time_utc=utc_now()))

def list_audit(entity_id=None):
    with connection() as c:
        q=select(audit).where(audit.c.domain==kind())
        if entity_id:q=q.where(audit.c.entity_id==entity_id)
        return [dict(r) for r in c.execute(q.order_by(audit.c.time_utc,audit.c.id)).mappings()]
