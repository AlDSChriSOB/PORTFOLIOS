"""Audit a newly located real-utility-derived release without overstating validation."""
from datetime import datetime,timezone
import argparse
import hashlib
import json
import pandas as pd
import numpy as np
from .data import ROOT
from .http import get_public

DIR=ROOT/'data/field-derived'
CSV='input_model_potenc_predXfault7_A.csv'

def fetch():
    record=get_public('https://zenodo.org/api/records/15096167',timeout=60).json()
    DIR.mkdir(exist_ok=True)
    manifest=[]
    for f in record['files']:
        payload=get_public(f['links']['self'],timeout=90).content
        checksum=f['checksum'].split(':',1)
        if checksum[0]!='md5' or hashlib.md5(payload).hexdigest()!=checksum[1]:raise ValueError('Publisher checksum mismatch')
        (DIR/f['key']).write_bytes(payload)
        manifest.append(dict(file=f['key'],url=f['links']['self'],sha256=hashlib.sha256(payload).hexdigest(),
                             publisher_checksum=f['checksum'],bytes=len(payload),retrieved_utc=datetime.now(timezone.utc).isoformat()))
    (DIR/'provenance.json').write_text(json.dumps(manifest,indent=2)+'\n')

def run():
    manifest=json.loads((DIR/'provenance.json').read_text())
    for row in manifest:
        payload=(DIR/row['file']).read_bytes()
        if hashlib.sha256(payload).hexdigest()!=row['sha256']:raise ValueError('Field-source SHA256 mismatch')
        if hashlib.md5(payload).hexdigest()!=row['publisher_checksum'].split(':')[1]:raise ValueError('Field-source MD5 mismatch')
    df=pd.read_csv(DIR/CSV,na_values=['NULL'])
    clock=pd.to_datetime(df['timestamp'],format='%d-%m-%Y %H:%M')
    features=df.drop(columns=['timestamp','fault_d7'])
    labels=df['fault_d7']
    if not labels.isin([0,1]).all():raise ValueError('Unexpected proximity labels')
    observed=features.to_numpy().ravel();observed=observed[np.isfinite(observed)]
    if (observed<0).any() or (observed>100).any():raise ValueError('Anomaly scores outside publisher range')
    ordered=pd.Series(labels.to_numpy(),index=clock).sort_index()
    breaks=ordered.index.to_series().diff().gt(pd.Timedelta(hours=1)).to_numpy()
    contiguous_positives=int(((ordered==1)&((ordered.shift(1,fill_value=0)==0)|breaks)).sum())
    result=dict(doi='10.5281/zenodo.15096167',paper='https://doi.org/10.1038/s41597-026-07203-5',license='CC BY 4.0',
        kind='Real-utility-derived precomputed anomaly scores; not raw sensor data',rows=len(df),features=features.shape[1],
        first_source_clock=str(clock.min()),last_source_clock=str(clock.max()),
        duplicate_source_clock_rows=int(clock.duplicated().sum()),source_clock_monotonic=bool(clock.is_monotonic_increasing),
        clock_timezone='Europe/Bratislava per paper; CSV wall-clock values carry no offset',
        missing_values=int(features.isna().sum().sum()),missing_fraction=float(features.isna().sum().sum()/features.size),
        missing_by_feature=features.isna().sum().to_dict(),positive_proximity_rows=int(labels.sum()),
        contiguous_positive_runs_after_sort=contiguous_positives,
        missing_hour_steps=int(clock.sort_values().diff().gt(pd.Timedelta(hours=1)).sum()),
        eligible_for_independent_raw_pressure_validation=False,
        reasons=['The released features are already transformed anomaly scores rather than raw pressures/flows.',
                 'Publisher feature selection used association with the leak label across the dataset; downstream holdouts cannot undo it.',
                 'fault_d7 means within plus/minus seven days of a recorded leak; it is not a precise onset or prospective outcome.',
                 'The public release does not supply network topology or exact event/repair coordinates for this detector.',
                 'The pressure/flow-based detector cannot be transferred to unrelated score columns without pretending a schema equivalence.'],
        validation_claim='None. This release supports data/label audits and exploratory analysis, not independent validation of the deployed pressure detector.')
    out=ROOT/'results/revision/field_data_audit.json'
    out.write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='missing_by_feature'},indent=2))
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--fetch',action='store_true');a=p.parse_args()
    if a.fetch:fetch()
    run()
