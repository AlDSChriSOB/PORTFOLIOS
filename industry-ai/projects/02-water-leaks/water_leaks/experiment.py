import argparse
import hashlib
import json
import platform
import gzip
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from .data import ROOT,DATA,verify,panel,topology,events,ingest
from .model import fit_scaler,fit_lstm,reconstruct,seasonal_fit,seasonal_residual,score,LSTMAutoencoder
from .evaluate import alerts,evaluate

RESULTS=ROOT/'results'
MODELS=ROOT/'models'

def save_json(path,obj):
    path.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n')

def run(epochs=18):
    verify(); RESULTS.mkdir(exist_ok=True); MODELS.mkdir(exist_ok=True)
    frame,quality=panel()
    train=frame.loc[frame.index<'2018-10-01']
    validation=frame.loc[(frame.index>='2018-10-01')&(frame.index<'2019-01-01')]
    center,scale=fit_scaler(train)
    z=((frame.to_numpy()-center)/scale).astype(np.float32)
    model,loss=fit_lstm(z[:len(train)],train.index,epochs)
    template=seasonal_fit(train)
    residuals={'seasonal_median':seasonal_residual(frame,template,scale),
               'lstm_autoencoder':reconstruct(model,z,frame.index)}
    pressure_indices=[i for i,c in enumerate(frame.columns) if c.startswith('pressure:')]
    config=dict(columns=list(frame.columns),center=center.tolist(),scale=scale.tolist(),
                seasonal_template=template.tolist(),window=24,thresholds={},
                units={'pressure':'m','flow':'m3/h','level':'m'},
                fit_end=str(train.index[-1]),calibration_start=str(validation.index[0]),
                calibration_end=str(validation.index[-1]),epochs=epochs,seed=42,
                calibration_quantile=.995,persistence_hours=3,cooldown_hours=24,
                source='BattLeDIM simulated hydraulic benchmark; not field validation')
    all_scores=pd.DataFrame(index=frame.index); metrics={}; alert_output=[]; coords,pipes=topology()
    testmask=frame.index>='2019-01-01'
    valmask=(frame.index>='2018-10-01')&(frame.index<'2019-01-01')
    for name,r in residuals.items():
        s=score(r)
        threshold=float(np.nanquantile(s[valmask],.995))
        config['thresholds'][name]=threshold
        # Largest pressure reconstruction residual is a sensor triage heuristic.
        rp=np.nan_to_num(r[:,pressure_indices],nan=-1.)
        sensors=np.array([frame.columns[pressure_indices[i]].split(':')[1] for i in rp.argmax(axis=1)])
        all_scores[name]=s; all_scores[name+'_sensor']=sensors
        aa=alerts(s[testmask],threshold,sensors[testmask],frame.index[testmask])
        temporal=evaluate(aa,events(2019),coords,pipes)
        spatial=evaluate(aa,events(2019),coords,pipes,spatial_limit=300)
        monthly=[]
        for month in range(1,13):
            subset=[a for a in aa if a['time'].month==month]
            monthly.append(dict(month=month,alerts=len(subset)))
        metrics[name]=dict(threshold=threshold,temporal_onset=temporal,spatial_300m_onset=spatial,
                           false_alerts_per_30_days=temporal['false_alerts']/365*30,
                           monthly_alerts=monthly)
        alert_output += [dict(model=name,**{k:str(v) if k=='time' else v for k,v in a.items()}) for a in aa]
    torch.save(model.state_dict(),MODELS/'lstm.pt')
    save_json(MODELS/'config.json',config)
    save_json(RESULTS/'metrics.json',metrics)
    save_json(RESULTS/'quality.json',quality)
    save_json(RESULTS/'alerts.json',alert_output)
    save_json(RESULTS/'training.json',dict(loss=loss,train_rows=len(train),validation_rows=len(validation),
                                        test_rows=int(testmask.sum()),torch=torch.__version__,python=platform.python_version()))
    all_scores.index.name='time'
    all_scores.to_csv(RESULTS/'scores.csv.gz',compression={'method':'gzip','mtime':0},float_format='%.8g')
    # API parity example uses observed inputs; it contains no labels.
    end=frame.index.get_indexer([pd.Timestamp('2019-02-15 12:00')])[0]
    sample=frame.iloc[end-23:end+1]
    save_json(RESULTS/'request.json',dict(timestamps=[str(t) for t in sample.index],
                                       sensors=list(frame.columns),values=sample.to_numpy().tolist()))
    plots(all_scores,metrics,coords,pipes)
    report(metrics,config)
    checksums={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
               for p in list(MODELS.glob('*'))+list(RESULTS.glob('*')) if p.is_file() and p.name!='checksums.json'}
    save_json(RESULTS/'checksums.json',checksums)
    print(json.dumps({k:{'precision':v['temporal_onset']['event_precision'],
                          'recall':v['temporal_onset']['event_recall'],
                          'spatial_recall':v['spatial_300m_onset']['event_recall']} for k,v in metrics.items()},indent=2))


def plots(scores,metrics,coords,pipes):
    import matplotlib
    matplotlib.use('Agg')
    matplotlib.rcParams['svg.hashsalt']='water-network-project02'
    import matplotlib.pyplot as plt
    test=scores.loc['2019']
    fig,axes=plt.subplots(2,1,figsize=(12,7),sharex=True)
    for ax,(name,m) in zip(axes,metrics.items()):
        ax.plot(test.index,test[name],lw=.6,label=name)
        ax.axhline(m['threshold'],color='red',ls='--',label='2018 calibration threshold')
        for e in events(2019): ax.axvline(e['start'],color='gray',alpha=.3,lw=.6)
        ax.set_ylabel('Anomaly score');ax.legend(loc='upper left')
    fig.suptitle('2019 held-out benchmark: leak onsets (grey); hourly anomaly scores')
    fig.tight_layout();fig.savefig(RESULTS/'scores.svg',metadata={'Date':None});plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,7))
    for p in pipes.values():
        if p['a'] in coords and p['b'] in coords:
            a,b=coords[p['a']],coords[p['b']];ax.plot([a[0],b[0]],[a[1],b[1]],color='#cbd5e1',lw=.5)
    sensors=sorted(set(scores['lstm_autoencoder_sensor']))
    for n in sensors:
        x,y=coords[n];ax.scatter(x,y,s=15,color='#2563eb');ax.annotate(n,(x,y),fontsize=5)
    for e in events(2019):
        p=pipes[e['pipe']];a,b=coords[p['a']],coords[p['b']]
        ax.scatter((a[0]+b[0])/2,(a[1]+b[1])/2,color='#dc2626',marker='x',s=18)
    ax.set(xlabel='Network X (m; local coordinates)',ylabel='Network Y (m; local coordinates)',
           title='Held-out leak positions (red) and sensors selected by LSTM triage (blue)')
    ax.set_aspect('equal');fig.tight_layout();fig.savefig(RESULTS/'network.svg',metadata={'Date':None});plt.close(fig)


def report(metrics,config):
    rows=[]
    for name,m in metrics.items():
        a=m['temporal_onset'];b=m['spatial_300m_onset']
        rows.append(f"| {name} | {a['alerts']} | {a['matched']}/{a['events']} | {a['event_precision']:.3f} | {a['event_recall']:.3f} | {a['median_delay_hours']} | {a['median_path_error_m']} | {b['matched']}/{b['events']} |")
    text='''# Executed benchmark report

This experiment uses the publisher's **simulated BattLeDIM hydraulic benchmark** (CC BY 4.0), not real utility field measurements. No observations or leak labels were fabricated by this project. Real UCI plant observations and the USGS adapter are separate tasks and do not establish leak-detection accuracy.

## Locked chronological protocol

Fit scaler, seasonal template and LSTM on January–September 2018. Calibrate a fixed 99.5th-percentile threshold on October–December 2018, without leak labels. Freeze all settings before evaluating 2019. Fixed seed 42, 18 epochs, 24 hourly inputs, hidden size 24, latent size 8, Adam 0.002, Huber reconstruction loss. Training is **contaminated unsupervised training**: persistent background leaks are present; do not describe it as normal-only data. Raw five-minute observations become right-closed hourly means. Reject incomplete hours; never interpolate across gaps or use a future sample. Windows spanning the year boundary gap are rejected. This loses five-minute temporal resolution.

The largest absolute standardised endpoint residual across all features is the detection score. The pressure sensor with the largest residual is a triage location, not a predicted pipe or a causal hydraulic localisation. Three consecutive exceedances trigger an alert at the third timestamp. A 24-hour cooldown limits repeats, including during persistent exceedances.

## Held-out results

| Detector | Alerts | Temporal matches | Precision | Recall | Median delay (h) | Median path error (m) | Matches within 300 m |
|---|---:|---:|---:|---:|---:|---:|---:|
'''+ '\n'.join(rows)+'''

Temporal matches use maximum-cardinality one-to-one matching of alerts to **new 2019 leak onsets**, between onset and min(repair, onset+7 days). Ties favour shorter delay. Every unmatched alert is charged as false; every unmatched new onset is missed. Leaks carried over from 2018 are not new test events. An unmatched alert can reflect an old persistent leak; our conservative onset metric still charges it. A second evaluation requires network path distance to the leaking pipe midpoint <=300 m. Pipe lengths supply distance; pumps and valves remain graph connections with zero additional pipe length. This measures pipe-route distance, not travel time or hydraulic isolation distance. Local XY positions are not latitude/longitude. This is not the official competition economic score. Temporal matching alone can reward coincidental alerts; assess the spatial-constrained metric and false-alert count alongside it. Detection delay is conditional on detected leaks and cannot represent misses.

## Interpretation and limits

Retain both baseline and LSTM outcomes even when the baseline wins. There is no evidence of deployment-grade sensitivity or superiority from a single simulated network. No prospective field validation, independent utility holdout, official economic scoring or savings claim is made. Event matching windows and alert budgets are fixed engineering choices rather than an operating optimum. Persistent leaks, changing demands and high background pressure variability complicate unsupervised thresholding. The research implementation is reproducible; operational leak detection remains unvalidated.

## Reproduction and evidence

Run `python -m water_leaks.experiment` to verify source hashes, fit both models, and regenerate metrics, alert records and figures. `results/training.json` records the executed runtime and sample counts; `results/checksums.json` binds model and evidence files. `pytest -q` verifies causality, matching, API parity and input rejection. `python verify_deployment.py` verifies the running TimescaleDB/API/Grafana stack. Integration tests require the real TimescaleDB extension; ordinary PostgreSQL is not accepted as a substitute.

Source: Vrachimis et al., Dataset of BattLeDIM, https://doi.org/10.5281/zenodo.4017659 . Publisher README and configuration are retained with checksummed measurements.
'''
    (RESULTS/'REPORT.md').write_text(text)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--ingest',action='store_true');parser.add_argument('--epochs',type=int,default=18)
    args=parser.parse_args()
    if args.ingest: ingest()
    run(args.epochs)
