"""Execute against real local services; emits a machine-readable receipt, no mocks."""
import json
import os
import time
from pathlib import Path
import httpx
import psycopg
from water_leaks.data import ROOT,panel,topology
from water_leaks.db import load


def wait_http(url,auth=None):
    for attempt in range(60):
        try:
            r=httpx.get(url,auth=auth,timeout=5,trust_env=False)
            r.raise_for_status(); return r
        except httpx.HTTPError:
            time.sleep(2)
    raise RuntimeError('Service did not become healthy: '+url)


def run():
    api=os.getenv('API_URL','http://127.0.0.1:8000')
    grafana=os.getenv('GRAFANA_URL','http://127.0.0.1:3000')
    auth=('admin',os.environ['GRAFANA_ADMIN_PASSWORD'])
    # Exercise upgrade from the original two-column alert key, including an existing chunk.
    with psycopg.connect(os.environ['DATABASE_URL']) as conn:
        conn.execute('''CREATE EXTENSION IF NOT EXISTS timescaledb;
        CREATE TABLE IF NOT EXISTS alerts (time timestamp NOT NULL,model text NOT NULL,sensor text NOT NULL,
        score double precision NOT NULL,x_m double precision NOT NULL,y_m double precision NOT NULL,
        source text NOT NULL,PRIMARY KEY(time,model));
        SELECT create_hypertable('alerts','time',if_not_exists=>TRUE);''')
        a=json.loads((ROOT/'results/alerts.json').read_text())[0];coords,_=topology();x,y=coords[a['sensor']]
        conn.execute('INSERT INTO alerts VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                     (a['time'],a['model'],a['sensor'],a['score'],x,y,'BattLeDIM simulated benchmark'))
    counts=load(); repeated=load()
    assert counts==repeated,'Replay must be idempotent'
    frame,_=panel()
    assert counts['measurements']==frame.size
    expected_alerts=len(json.loads((ROOT/'results/alerts.json').read_text()))+len(json.loads((ROOT/'results/revision/alerts.json').read_text()))
    assert counts['alerts']==expected_alerts
    assert {'measurements','alerts'}.issubset(counts['hypertables'])
    with psycopg.connect(os.environ['DATABASE_URL']) as conn:
        primary_key_columns=conn.execute("SELECT cardinality(conkey) FROM pg_constraint WHERE conrelid='alerts'::regclass AND contype='p'").fetchone()[0]
        assert primary_key_columns==3
        extension=conn.execute("SELECT extversion FROM pg_extension WHERE extname='timescaledb'").fetchone()[0]
        stored=conn.execute("SELECT time,sensor,value,unit FROM measurements WHERE sensor='pressure:n1' ORDER BY time LIMIT 1").fetchone()
        assert stored[0]==frame.index[0].to_pydatetime()
        assert abs(stored[2]-frame.iloc[0]['pressure:n1'])<1e-8 and stored[3]=='m'
    health=wait_http(api+'/health').json()
    with httpx.Client(timeout=30,trust_env=False) as client:
        request=json.loads((ROOT/'results/request.json').read_text())
        score=client.post(api+'/score',json=request);score.raise_for_status()
        alerts=client.get(api+'/alerts?limit=10');alerts.raise_for_status()
        assert len(alerts.json())==10
        invalid=client.post(api+'/score',json={});assert invalid.status_code==422
        headers={'X-Operator-Key':os.environ['OPERATOR_TOKEN']} if os.getenv('OPERATOR_TOKEN') else {}
        first=client.post(api+'/operations/demo',headers=headers);first.raise_for_status()
        second=client.post(api+'/operations/demo',headers=headers);second.raise_for_status()
        assert second.json()['created']==0
        revised=json.loads((ROOT/'results/revision/alerts.json').read_text())
        assert first.json()['replayed']==len(revised)
        observation=dict(source_id='verification-observed',timestamp=request['timestamps'][-1],sensors=request['sensors'],values=request['values'][-1])
        ingested=client.post(api+'/operations/ingest',json=observation,headers=headers);ingested.raise_for_status()
        assert ingested.json()['status']=='warming_up'
        duplicate=client.post(api+'/operations/ingest',json=observation,headers=headers);duplicate.raise_for_status()
        assert duplicate.json()['duplicate'] is True
        with psycopg.connect(os.environ['DATABASE_URL']) as conn:
            live_count=conn.execute("SELECT count(*) FROM live_measurements WHERE source_id='verification-observed'").fetchone()[0]
            assert live_count==37
        operational_receipt=dict(revised_replay_incidents=len(revised),idempotent_demo=True,hourly_ingestion=True,live_measurements=live_count)
    grafana_health=wait_http(grafana+'/api/health').json()
    dashboard=wait_http(grafana+'/api/dashboards/uid/water-leaks',auth).json()
    assert dashboard['dashboard']['uid']=='water-leaks'
    # Exercise Grafana's datasource proxy, not just its dashboard JSON.
    query={'from':'1546300800000','to':'1577836800000','queries':[{
        'refId':'A','datasource':{'type':'postgres','uid':'water-timescale'},'format':'table',
        'rawSql':'SELECT count(*) AS alert_count FROM alerts','rawQuery':True}]}
    r=httpx.post(grafana+'/api/ds/query',auth=auth,json=query,timeout=30,trust_env=False);r.raise_for_status()
    result=r.json()['results']['A']; assert not result.get('error'),result
    assert result['frames'][0]['data']['values'][0][0]==counts['alerts']
    receipt=dict(status='passed',extension_version=extension,counts=counts,replay_idempotent=True,alert_primary_key_columns=primary_key_columns,
                 api_health=health,grafana_health=grafana_health,grafana_datasource_query=True,
                 dashboard_uid='water-leaks',invalid_request_status=invalid.status_code,operations=operational_receipt)
    (ROOT/'results/deployment.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))

if __name__=='__main__':run()
