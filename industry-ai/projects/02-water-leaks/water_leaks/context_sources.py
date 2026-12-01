"""Real observations for separate context/anomaly tasks, NEVER leak ground truth."""
import argparse
import hashlib
import io
import json
from datetime import datetime,timezone
import zipfile
import numpy as np
import pandas as pd
from .http import get_public
from .data import ROOT,DATA

def receipt(name,url,payload):
    (DATA/name).write_bytes(payload)
    (DATA/(name+'.provenance.json')).write_text(json.dumps(dict(url=url,bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),retrieved_utc=datetime.now(timezone.utc).isoformat(),
        role='Real context observations; not distribution-network leak labels'),indent=2)+'\n')

def fetch_uci():
    url='https://archive.ics.uci.edu/static/public/106/water+treatment+plant.zip'
    r=get_public(url,timeout=90);r.raise_for_status();receipt('uci-water.zip',url,r.content)

def uci_audit():
    p=DATA/'uci-water.zip'; provenance=json.loads((DATA/'uci-water.zip.provenance.json').read_text())
    if hashlib.sha256(p.read_bytes()).hexdigest()!=provenance['sha256']: raise ValueError('UCI snapshot hash mismatch')
    with zipfile.ZipFile(p) as z:
        frame=pd.read_csv(io.BytesIO(z.read('water-treatment.data')),header=None,na_values='?')
        dates=pd.to_datetime(frame.pop(0).str.removeprefix('D-'),format='%d/%m/%y')
        frame.index=dates;frame=frame.sort_index()
        if not frame.index.is_unique: raise ValueError('Duplicate UCI dates')
    # Conservative unlabelled real-data anomaly baseline, fit only earlier 60%.
    cut=int(len(frame)*.6);train=frame.iloc[:cut];test=frame.iloc[cut:]
    center=train.median();scale=((train.quantile(.75)-train.quantile(.25))/1.349).clip(lower=.05)
    train_scores=((train.fillna(center)-center)/scale).abs().max(axis=1)
    test_scores=((test.fillna(center)-center)/scale).abs().max(axis=1)
    threshold=float(train_scores.quantile(.995))
    result=dict(source='UCI Water Treatment Plant, real daily plant observations; DOI 10.24432/C5W03G',
        rows=len(frame),features=frame.shape[1],missing_values=int(frame.isna().sum().sum()),
        train_end=str(train.index[-1]),test_start=str(test.index[0]),test_rows=len(test),
        flagged_test_observations=int((test_scores>threshold).sum()),threshold=threshold,
        imputation='Training medians only; missingness counts retained',
        leak_detection_metrics=None,limitation='No leak labels or distribution-network topology; anomaly flags are unvalidated')
    (ROOT/'results/uci_audit.json').write_text(json.dumps(result,indent=2)+'\n')
    test_scores.rename('unvalidated_anomaly_score').to_csv(ROOT/'results/uci_scores.csv')
    return result

def fetch_usgs(site='01646500',start='2024-01-01',end='2024-01-07'):
    # Modern USGS OGC continuous API. Real river context, never a leak label.
    if not site.isdigit() or not 8<=len(site)<=15: raise ValueError('Invalid USGS site identifier')
    url='https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items'
    params=dict(f='json',monitoring_location_id='USGS-'+site,parameter_code='00060',
                time=start+'T00:00:00Z/'+end+'T23:59:59Z',limit=10000)
    r=get_public(url,params=params,timeout=90);r.raise_for_status();obj=r.json()
    if not obj.get('features'): raise ValueError('No USGS observations returned')
    if any(link.get('rel')=='next' for link in obj.get('links',[])):
        raise ValueError('Truncated USGS response: request a shorter interval')
    receipt('usgs-context.json',r.url,r.content)
    summary=dict(source='USGS real river observations; not network leak labels',
                 monitoring_location_id='USGS-'+site,observations=len(obj['features']),
                 units=sorted({f['properties'].get('unit_of_measure','unknown') for f in obj['features']}),
                 fields=sorted(obj['features'][0]['properties']),leak_detection_metrics=None)
    (ROOT/'results/usgs_audit.json').write_text(json.dumps(summary,indent=2)+'\n')
    return obj

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--fetch',action='store_true');p.add_argument('--usgs',action='store_true');a=p.parse_args()
    if a.fetch: fetch_uci()
    print(json.dumps(uci_audit(),indent=2))
    if a.usgs: fetch_usgs()
