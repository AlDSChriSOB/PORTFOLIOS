"""Causal seasonal change detection with topology and incident-level hysteresis."""
from collections import deque
from dataclasses import dataclass
import hashlib
import json
import numpy as np
import pandas as pd
from scipy.sparse.csgraph import dijkstra
from .data import ROOT,panel,topology,events
from .evaluate import network_distances,evaluate

OUT=ROOT/'results/revision'
MODEL=ROOT/'models/revision.json'
METHODS=['seasonal_drop','peer_contrast','flow_supported']


def features(frame,scale):
    """Every value at t uses only measurements with timestamp <=t."""
    # Explicit calendar reindexing prevents positional shifts from bridging missing hours.
    full=frame.reindex(pd.date_range(frame.index.min(),frame.index.max(),freq='h'))
    reference=pd.concat([full.shift(168*k) for k in range(1,5)],keys=range(4))
    reference=reference.groupby(level=1).median()
    coverage=sum(full.shift(168*k).notna().astype(int) for k in range(1,5))
    residual=(reference-full).where(coverage>=3)
    # Causal slow background removal. Exclude latest twelve hours from the reference.
    background=residual.shift(12).rolling(168,min_periods=120).median()
    change=(residual-background).rolling(6,min_periods=6).median()
    values=change.to_numpy()/np.asarray(scale)
    return pd.DataFrame(values,index=full.index,columns=full.columns).reindex(frame.index)


def sensor_geometry(columns):
    coords,pipes=topology();lookup,graph=network_distances(coords,pipes)
    names=[c.split(':')[1] for c in columns if c.startswith('pressure:')]
    distances=dijkstra(graph,directed=False,indices=[lookup[n] for n in names])[:,[lookup[n] for n in names]]
    weights=np.zeros_like(distances)
    for i in range(len(names)):
        nearest=np.argsort(distances[i])[1:4]
        w=1/np.maximum(distances[i,nearest],1.)
        weights[i,i]=.5;weights[i,nearest]=.5*w/w.sum()
    return names,distances,weights


def fit_config(frame):
    train=frame.loc[:'2018-03-31 23:00']
    # Differences at one-week lag estimate noise; no future validation/test rows enter.
    d=train.diff(168)
    med=d.median()
    scale=(d.sub(med).abs().median()*1.4826).clip(lower=.1)
    names,distances,weights=sensor_geometry(frame.columns)
    return dict(columns=list(frame.columns),noise_scale=scale.to_list(),pressure_sensors=names,
                distances_m=distances.tolist(),neighbour_weights=weights.tolist(),
                noise_fit_end=str(train.index[-1]),clear_hours=12,clear_fraction=.5,
                deduplicate_hours=72,deduplicate_radius_m=600,
                source='BattLeDIM publisher-simulated benchmark; candidate inspection alerts only',
                evaluation_status='2019 retrospective; previously inspected',version=2)


def scores(change,config,method):
    pressure=change[[c for c in change if c.startswith('pressure:')]].to_numpy()
    if method=='peer_contrast':
        valid=np.isfinite(pressure).all(axis=1)
        common=np.full(len(pressure),np.nan)
        common[valid]=np.median(pressure[valid],axis=1)
        pressure=pressure-.5*common[:,None]
    pressure=np.maximum(pressure,0)
    score=pressure@np.asarray(config['neighbour_weights']).T
    if method=='flow_supported':
        # Increasing measured flow supports a pressure-drop candidate. This is not a mass balance.
        flow=change[[c for c in change if c.startswith('flow:')]].to_numpy()
        support=np.maximum(-flow,0)
        valid=np.isfinite(support).all(axis=1)
        gain=np.full(len(support),np.nan);gain[valid]=np.max(support[valid],axis=1)
        score=np.minimum(score,gain[:,None])
    return score


class Episodes:
    """One activation per sensor episode; nearby duplicate reports are suppressed."""
    def __init__(self,config):
        self.config=config;self.high=np.zeros(33,int);self.low=np.zeros(33,int)
        self.active=np.zeros(33,bool);self.last_time=None;self.recent=deque()
    def step(self,time,row):
        time=pd.Timestamp(time);row=np.asarray(row,float);c=self.config
        if self.last_time is not None and time-self.last_time!=pd.Timedelta(hours=1):
            self.high[:]=0;self.low[:]=0;self.active[:]=False
        self.last_time=time
        finite=np.isfinite(row)
        self.high=np.where(finite&(row>c['threshold']),self.high+1,0)
        self.low=np.where(finite&(row<c['threshold']*c['clear_fraction']),self.low+1,0)
        self.active=np.where(self.low>=c['clear_hours'],False,self.active)
        eligible=np.flatnonzero((self.high>=c['persistence_hours'])&~self.active)
        # Mark all simultaneous activations; duplicate neighbours remain in the same episode.
        self.active[eligible]=True
        while self.recent and time-self.recent[0][0]>pd.Timedelta(hours=c['deduplicate_hours']):self.recent.popleft()
        out=[];dist=np.asarray(c['distances_m'])
        for i in sorted(eligible,key=lambda i:-row[i]):
            if any(dist[i,j]<=c['deduplicate_radius_m'] for _,j in self.recent):continue
            self.recent.append((time,int(i)))
            out.append(dict(time=time,sensor=c['pressure_sensors'][i],score=float(row[i])))
        return out


def detect(values,index,config):
    state=Episodes(config);out=[]
    for t,row in zip(index,values):out+=state.step(t,row)
    return out


def fscore(m):
    p,r=m['event_precision'],m['event_recall']
    return 1.25*p*r/(.25*p+r) if p+r else 0.


def serialise(rows):
    return [{**a,'time':str(a['time'])} for a in rows]


def bootstrap(metrics,alerts_by_model,draws=2000):
    """Calendar-month cluster resampling, conditional on frozen matching assignments."""
    rng=np.random.default_rng(42);result={}
    event_rows=events(2019)
    for name,m in metrics.items():
        aa=alerts_by_model[name];matched_times={(a['alert'],a['sensor']) for a in m['temporal_onset']['matches']}
        matched_events={a['pipe'] for a in m['temporal_onset']['matches']}
        blocks=[]
        for month in range(1,13):
            month_alerts=[a for a in aa if pd.Timestamp(a['time']).month==month]
            month_events=[e for e in event_rows if e['start'].month==month]
            blocks.append([len(month_alerts),sum((str(a['time']),a['sensor']) in matched_times for a in month_alerts),
                           len(month_events),sum(e['pipe'] in matched_events for e in month_events)])
        b=np.array(blocks);sample=b[rng.integers(0,12,size=(draws,12))].sum(axis=1)
        precision=np.divide(sample[:,1],sample[:,0],out=np.zeros(draws),where=sample[:,0]>0)
        recall=np.divide(sample[:,3],sample[:,2],out=np.zeros(draws),where=sample[:,2]>0)
        result[name]=dict(precision_95pct=np.quantile(precision,[.025,.975]).tolist(),
                          recall_95pct=np.quantile(recall,[.025,.975]).tolist(),draws=draws,
                          interpretation='Descriptive monthly cluster bootstrap conditional on fixed matching; not field uncertainty')
    return result


def run():
    OUT.mkdir(parents=True,exist_ok=True)
    frame,_=panel();c=fit_config(frame)
    historical=frame.loc['2018'];change=features(historical,c['noise_scale'])
    coords,pipes=topology();selection=[]
    for method in METHODS:
        s=scores(change,c,method)
        for threshold in [2.,3.,4.]:
            for persistence in [3,6]:
                candidate={**c,'method':method,'threshold':threshold,'persistence_hours':persistence}
                aa=detect(s,historical.index,candidate);folds=[]
                for start,end in [('2018-04-01','2018-07-01'),('2018-07-01','2018-10-01'),('2018-10-01','2019-01-01')]:
                    lo,hi=pd.Timestamp(start),pd.Timestamp(end)
                    subset=[a for a in aa if lo<=a['time']<hi]
                    ee=[e for e in events(2018) if lo<=e['start']<hi]
                    temporal=evaluate(subset,ee,coords,pipes);spatial=evaluate(subset,ee,coords,pipes,spatial_limit=300)
                    folds.append(dict(start=start,end_exclusive=end,temporal=temporal,spatial=spatial,
                                      objective=fscore(temporal)+.1*spatial['event_recall']))
                selection.append(dict(method=method,threshold=threshold,persistence_hours=persistence,
                                      objective=float(np.mean([f['objective'] for f in folds])),
                                      alerts=sum(f['temporal']['alerts'] for f in folds),folds=folds))
    chosen=max(selection,key=lambda r:(r['objective'],-r['alerts'],-selection.index(r)))
    c.update({k:chosen[k] for k in ['method','threshold','persistence_hours']})
    c['selection_period']='2018-04-01 through 2018-12-31';c['selection_objective']=chosen['objective']
    payload=json.dumps(c,indent=2,allow_nan=False)+'\n';MODEL.write_text(payload)
    digest=hashlib.sha256(payload.encode()).hexdigest()
    (OUT/'selection.json').write_text(json.dumps(dict(candidates=selection,chosen=chosen,config_sha256=digest),indent=2)+'\n')
    # Only now touch the previously inspected 2019 measurements for this revision.
    all_changes=features(frame,c['noise_scale']);s=scores(all_changes,c,c['method'])
    all_alerts=detect(s,frame.index,c)
    aa=[a for a in all_alerts if a['time'].year==2019]
    revised=dict(temporal_onset=evaluate(aa,events(2019),coords,pipes),
                 spatial_300m_onset=evaluate(aa,events(2019),coords,pipes,spatial_limit=300))
    original=json.loads((ROOT/'results/metrics.json').read_text())
    original['topology_change_detector']=revised
    old=json.loads((ROOT/'results/alerts.json').read_text())
    alerts_by_model={name:[{**a,'time':pd.Timestamp(a['time'])} for a in old if a['model']==name] for name in ['lstm_autoencoder','seasonal_median']}
    alerts_by_model['topology_change_detector']=aa
    (OUT/'metrics.json').write_text(json.dumps(original,indent=2)+'\n')
    (OUT/'alerts.json').write_text(json.dumps(serialise(aa),indent=2)+'\n')
    (OUT/'uncertainty.json').write_text(json.dumps(bootstrap(original,alerts_by_model),indent=2)+'\n')
    scored=pd.DataFrame(s,index=frame.index,columns=c['pressure_sensors']);scored.index.name='time'
    scored.to_csv(OUT/'sensor_scores.csv.gz',compression={'method':'gzip','mtime':0},float_format='%.8g')
    diagnose(frame,old)
    print(json.dumps(dict(chosen={k:c[k] for k in ['method','threshold','persistence_hours']},config_sha256=digest,metrics=revised),indent=2))


def diagnose(frame,old):
    out={}
    for name in ['lstm_autoencoder','seasonal_median']:
        aa=sorted([a for a in old if a['model']==name],key=lambda a:a['time'])
        repeat=0
        for previous,current in zip(aa,aa[1:]):
            if current['sensor']==previous['sensor'] and pd.Timestamp(current['time'])-pd.Timestamp(previous['time'])<=pd.Timedelta(hours=25):repeat+=1
        out[name]=dict(alerts=len(aa),consecutive_same_sensor_daily_repeats=repeat,
                       repeat_fraction=repeat/max(len(aa),1),
                       defect='The original policy repeats every 24h while continuously above threshold, without requiring recovery.')
    (OUT/'false_alert_diagnosis.json').write_text(json.dumps(out,indent=2)+'\n')

if __name__=='__main__':run()
