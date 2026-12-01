"""Idempotent replay into actual Timescale hypertables; timezone is explicitly unspecified."""
import argparse
import json
import os
import numpy as np
import psycopg
from .data import ROOT,panel,topology

SCHEMA='''
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE TABLE IF NOT EXISTS measurements (
 time timestamp NOT NULL, sensor text NOT NULL, value double precision NOT NULL,
 unit text NOT NULL, source text NOT NULL, PRIMARY KEY(time,sensor)
);
SELECT create_hypertable('measurements','time',if_not_exists=>TRUE);
CREATE TABLE IF NOT EXISTS alerts (
 time timestamp NOT NULL, model text NOT NULL, sensor text NOT NULL,
 score double precision NOT NULL, x_m double precision NOT NULL, y_m double precision NOT NULL,
 source text NOT NULL, PRIMARY KEY(time,model,sensor)
);
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='alerts'::regclass AND contype='p' AND cardinality(conkey)=2) THEN
   ALTER TABLE alerts DROP CONSTRAINT alerts_pkey;
   ALTER TABLE alerts ADD PRIMARY KEY(time,model,sensor);
 END IF;
END $$;
SELECT create_hypertable('alerts','time',if_not_exists=>TRUE);
'''

def load(url=None):
    url=url or os.environ['DATABASE_URL']
    frame,_=panel(); coords,_=topology()
    alerts=json.loads((ROOT/'results/alerts.json').read_text())
    revised=json.loads((ROOT/'results/revision/alerts.json').read_text())
    alerts += [dict(model='topology_change_detector',**row) for row in revised]
    with psycopg.connect(url) as conn:
        conn.execute(SCHEMA)
        # Stage and UPSERT so replay is safe to repeat, without truncating another user's records.
        conn.execute('CREATE TEMP TABLE incoming_measurements (LIKE measurements INCLUDING DEFAULTS) ON COMMIT DROP')
        with conn.cursor().copy('COPY incoming_measurements (time,sensor,value,unit,source) FROM STDIN') as copy:
            for time,row in frame.iterrows():
                for sensor,value in row.items():
                    copy.write_row((time.to_pydatetime(),sensor,float(value),'m3/h' if sensor.startswith('flow:') else 'm','BattLeDIM simulated benchmark'))
        conn.execute('''INSERT INTO measurements SELECT * FROM incoming_measurements
                    ON CONFLICT(time,sensor) DO UPDATE SET value=excluded.value,unit=excluded.unit,source=excluded.source''')
        for a in alerts:
            x,y=coords[a['sensor']]
            conn.execute('''INSERT INTO alerts VALUES (%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT(time,model,sensor) DO UPDATE SET sensor=excluded.sensor, score=excluded.score,
                        x_m=excluded.x_m,y_m=excluded.y_m,source=excluded.source''',
                        (a['time'],a['model'],a['sensor'],a['score'],x,y,'BattLeDIM simulated benchmark'))
        counts={name:conn.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in ['measurements','alerts']}
        counts['hypertables']=sorted(r[0] for r in conn.execute('SELECT hypertable_name FROM timescaledb_information.hypertables'))
    return counts

if __name__=='__main__': print(json.dumps(load(),indent=2))
