"""Full-year inputs and monthly rolling evaluation with validation-only policy choice."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from .data import FEATURES
from .annual_data import annual_panel
from .experiment import QUANTILES,conformal,evaluate


def partitions(df,origin):
    origin=pd.Timestamp(origin)
    cal_start=origin-pd.Timedelta(days=30);val_start=cal_start-pd.Timedelta(days=30)
    masks={'train':df.time<val_start-pd.Timedelta(hours=48),
           'validation':(df.time>=val_start)&(df.time<cal_start-pd.Timedelta(hours=48)),
           'calibration':(df.time>=cal_start)&(df.time<origin-pd.Timedelta(hours=48)),
           'test':(df.time>=origin)&(df.time<origin+pd.offsets.MonthBegin(1))}
    for a,b in [('train','validation'),('validation','calibration'),('calibration','test')]:
        if df.loc[masks[a],'time'].max()>=df.loc[masks[b],'time'].min()-pd.Timedelta(hours=24):raise ValueError('Split leakage')
    return masks


def fit_models(train,val,residual):
    y=train.y.to_numpy()-(train.lag_168.to_numpy() if residual else 0)
    candidates=[]
    for leaves in [7,15]:
        m=LGBMRegressor(objective='quantile',alpha=.5,num_leaves=leaves,n_estimators=160,learning_rate=.05,min_child_samples=40,n_jobs=2,verbosity=-1,random_state=42)
        m.fit(train[FEATURES],y)
        pred=m.predict(val[FEATURES])+(val.lag_168.to_numpy() if residual else 0)
        candidates.append((float(np.mean(np.abs(val.y-pred))),leaves))
    _,leaves=min(candidates);models=[]
    for q in QUANTILES:
        m=LGBMRegressor(objective='quantile',alpha=q,num_leaves=leaves,n_estimators=160,learning_rate=.05,min_child_samples=40,n_jobs=2,verbosity=-1,random_state=42)
        m.fit(train[FEATURES],y);models.append(m)
    def predict(frame):
        p=np.column_stack([m.predict(frame[FEATURES]) for m in models])
        if residual:p+=frame.lag_168.to_numpy()[:,None]
        return np.maximum(0,np.sort(p,axis=1))
    return predict,candidates,models


def run(root,offline=True):
    root=Path(root);out=root/'rolling';out.mkdir(exist_ok=True)
    df=annual_panel(root,offline=offline)
    predictions=[];metrics=[];choices=[];constraints=[]
    for month in range(4,11):
        origin=pd.Timestamp(f'2026-{month:02d}-01',tz='UTC');masks=partitions(df,origin)
        for series,g in df.groupby('series'):
            parts={name:g.loc[mask.loc[g.index]] for name,mask in masks.items()};tr,va,ca,te=[parts[k] for k in ['train','validation','calibration','test']]
            if min(len(x) for x in [tr,va,ca,te])<100:raise ValueError('Too little fold data')
            functions={'weekly_seasonal':lambda x:np.repeat(x.lag_168.to_numpy()[:,None],3,axis=1)};search={}
            for name,residual in [('lightgbm_level',False),('lightgbm_residual',True)]:
                functions[name],search[name],_=fit_models(tr,va,residual)
            val_scores={name:float(np.mean(np.abs(va.y.to_numpy()-fn(va)[:,1]))) for name,fn in functions.items()}
            chosen=min(val_scores,key=val_scores.get)
            choices.append({'fold':origin.isoformat(),'series':series,'selected':chosen,'validation_mae_mw':val_scores,'lightgbm_search':search,
                'train_end':tr.time.max().isoformat(),'validation_end':va.time.max().isoformat(),'calibration_end':ca.time.max().isoformat(),'test_start':te.time.min().isoformat(),'test_end':te.time.max().isoformat()})
            functions['validation_selected']=functions[chosen]
            for name,fn in functions.items():
                correction=conformal(ca.y.to_numpy(),fn(ca));p=fn(te);p[:,0]=np.maximum(0,p[:,0]-correction);p[:,2]+=correction
                metrics.append({'fold':origin.isoformat(),'series':series,'model':name,'n':len(te),**evaluate(te.y.to_numpy(),p)})
                for i,(_,row) in enumerate(te.iterrows()):
                    predictions.append({'fold':origin.isoformat(),'series':series,'region':row.region,'target':row.target,'model':name,'time':row.time.isoformat(),'origin':row.origin.isoformat(),'actual':float(row.y),'p05':float(p[i,0]),'p50':float(p[i,1]),'p95':float(p[i,2])})
        # Installed thermal fleet assumptions are derived exclusively from training net load.
        training=df.loc[masks['train']].pivot(index=['region','time'],columns='target',values='y')
        for region,g in training.groupby(level='region'):
            net=np.maximum(0,g.load-g.wind_solar)
            constraints.append({'fold':origin.isoformat(),'region':region,'reference_capacity_mw':float(np.quantile(net,.995)*1.15),'source':'training net load 99.5th percentile x 1.15; hypothetical fleet, not observed capacity'})
    pred=pd.DataFrame(predictions);score=pd.DataFrame(metrics)
    pred.to_csv(out/'predictions.csv.gz',index=False,compression={'method':'gzip','mtime':0});score.to_csv(out/'metrics.csv',index=False)
    (out/'selection.json').write_text(json.dumps(choices,indent=2));(out/'fleet_assumptions.json').write_text(json.dumps(constraints,indent=2))
    aggregate=[]
    for (series,model),g in pred.groupby(['series','model']):
        p=g[['p05','p50','p95']].to_numpy();aggregate.append({'series':series,'model':model,'n':len(g),**evaluate(g.actual.to_numpy(),p)})
    agg=pd.DataFrame(aggregate);agg.to_csv(out/'aggregate.csv',index=False)
    rng=np.random.default_rng(42);intervals=[]
    pred['day']=pd.to_datetime(pred.time,utc=True).dt.floor('D');pred['error']=np.abs(pred.actual-pred.p50)
    for series,g in pred.groupby('series'):
        daily=g.groupby(['day','model']).error.mean().unstack();d=(daily.validation_selected-daily.weekly_seasonal).to_numpy()
        # Seven-day moving blocks preserve some serial dependence; exploratory intervals.
        if len(d)<7:raise ValueError('Too few test days')
        draws=[]
        for _ in range(2000):
            starts=rng.integers(0,len(d)-6,size=int(np.ceil(len(d)/7)))
            sample=np.concatenate([d[s:s+7] for s in starts])[:len(d)];draws.append(float(sample.mean()))
        intervals.append({'series':series,'contrast':'validation_selected minus weekly_seasonal MAE','difference_mw':float(d.mean()),'ci025':float(np.quantile(draws,.025)),'ci975':float(np.quantile(draws,.975)),'block_days':7,'test_days':len(d)})
    (out/'paired_uncertainty.json').write_text(json.dumps(intervals,indent=2))
    summary={'input_start':'2025-11-01','input_end':'2026-10-31','feature_start':df.time.min().isoformat(),'feature_end':df.time.max().isoformat(),'feature_rows':len(df),
             'folds':7,'test_months':'April–October 2026','forecast_horizon_hours':24,'label_purge_hours':48,'input_weather_lead_hours':48,
             'test_rows_per_series':{s:int(len(g)/4) for s,g in pred.groupby('series')},
             'selection':'Model family and leaf count selected on prior validation block only; calibration is later and still before test issuance.',
             'scope':'A full year of inputs; seven monthly test folds, not twelve months of out-of-sample evidence.',
             'limitations':['Retrospective electricity revisions lack an as-of ledger','Nominal interval coverage not guaranteed under drift','No observed UK subnational load in this benchmark','Two weather proxies per country','TFT full-year comparison is separate from these LightGBM/seasonal rolling folds']}
    (out/'summary.json').write_text(json.dumps(summary,indent=2));print(agg.to_string(index=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]/'annual');p.add_argument('--refresh',action='store_true');a=p.parse_args();run(a.root,not a.refresh)
