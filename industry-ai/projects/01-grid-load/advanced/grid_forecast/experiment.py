"""Chronological model comparisons; no test-driven tuning or fabricated metrics."""
import hashlib
import importlib.metadata
import json
import platform
import time
from pathlib import Path
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error,mean_pinball_loss
from .data import FEATURES,panel

QUANTILES=[.05,.5,.95]


def split_panel(df):
    n=df.time_idx.nunique();a,b,c=[int(n*p) for p in [.5,.65,.8]]
    # 48-hour purge leaves training/calibration labels before the next issuance.
    masks={'train':df.time_idx<a-48,'validation':(df.time_idx>=a)&(df.time_idx<b-48),
           'calibration':(df.time_idx>=b)&(df.time_idx<c-48),'test':df.time_idx>=c}
    if any(int(m.sum())<100 for m in masks.values()):raise ValueError('Insufficient partition')
    return masks,{'train_end_exclusive':a-48,'validation_start':a,'validation_end_exclusive':b-48,'calibration_start':b,'calibration_end_exclusive':c-48,'test_start':c,'n_hours':n,'purge_hours':48}


def conformal(y,p):
    score=np.maximum(p[:,0]-y,y-p[:,2]);rank=min(len(score),int(np.ceil((len(score)+1)*.9)))
    return max(0,float(np.sort(score)[rank-1]))


def evaluate(y,p):
    return {'mae_mw':float(mean_absolute_error(y,p[:,1])),
        'pinball_mw':float(np.mean([mean_pinball_loss(y,p[:,i],alpha=q) for i,q in enumerate(QUANTILES)])),
        'coverage_90':float(np.mean((y>=p[:,0])&(y<=p[:,2]))),'width_mw':float(np.mean(p[:,2]-p[:,0]))}


def tft_fit_predict(df,masks,root,epochs):
    import torch
    import lightning.pytorch as pl
    from lightning.pytorch.callbacks import EarlyStopping,ModelCheckpoint
    from pytorch_forecasting import TemporalFusionTransformer,TimeSeriesDataSet
    from pytorch_forecasting.data import GroupNormalizer
    from pytorch_forecasting.metrics import QuantileLoss
    torch.set_num_threads(2);pl.seed_everything(42,workers=True)
    # Target y is intentionally absent from input variables. It is a label only.
    # All decoder/encoder inputs are origin-available lags, forecasts and calendar.
    train=TimeSeriesDataSet(df.loc[masks['train']],time_idx='time_idx',target='y',group_ids=['series'],
        max_encoder_length=24,min_encoder_length=24,max_prediction_length=1,min_prediction_length=1,
        static_categoricals=['series'],time_varying_known_reals=FEATURES,
        time_varying_unknown_reals=[],target_normalizer=GroupNormalizer(groups=['series']),
        add_relative_time_idx=True,add_target_scales=True,add_encoder_length=True)
    def make_loader(mask):
        # Include 24 hours of context; filter decoder timestamps explicitly.
        minimum=int(df.loc[mask,'time_idx'].min());maximum=int(df.loc[mask,'time_idx'].max())
        subset=df[(df.time_idx>=minimum-24)&(df.time_idx<=maximum)]
        ds=TimeSeriesDataSet.from_dataset(train,subset,min_prediction_idx=minimum,stop_randomization=True)
        return ds.to_dataloader(train=False,batch_size=128,num_workers=0)
    val_loader=make_loader(masks['validation'])
    model=TemporalFusionTransformer.from_dataset(train,hidden_size=16,attention_head_size=2,
        dropout=.1,hidden_continuous_size=8,learning_rate=.003,loss=QuantileLoss(quantiles=QUANTILES),
        output_size=3,reduce_on_plateau_patience=3,log_interval=-1)
    ckpt=ModelCheckpoint(dirpath=root/'artifacts',filename='tft',monitor='val_loss',mode='min',save_top_k=1)
    trainer=pl.Trainer(max_epochs=epochs,accelerator='cpu',devices=1,logger=False,
        enable_progress_bar=False,enable_model_summary=False,deterministic=True,
        callbacks=[ckpt,EarlyStopping(monitor='val_loss',patience=4)],gradient_clip_val=.1,
        num_sanity_val_steps=0)
    start=time.perf_counter();trainer.fit(model,train_dataloaders=train.to_dataloader(train=True,batch_size=128,num_workers=0),val_dataloaders=val_loader)
    best=TemporalFusionTransformer.load_from_checkpoint(ckpt.best_model_path,map_location='cpu',weights_only=False)
    predictions={}
    for name in ['validation','calibration','test']:
        loader=make_loader(masks[name]);result=best.predict(loader,mode='quantiles',return_index=True,return_decoder_lengths=True,trainer_kwargs={'accelerator':'cpu','logger':False,'enable_progress_bar':False})
        values=result.output.detach().cpu().numpy()[:,0,:]
        index=result.index.copy()
        if 'time_idx' not in index:raise ValueError('TFT returned no forecast time index')
        for j in range(3):index[f'q{j}']=values[:,j]
        predictions[name]=index
    return predictions,{'training_seconds':time.perf_counter()-start,'epochs_run':trainer.current_epoch,'best_validation_loss':float(ckpt.best_model_score),'checkpoint':Path(ckpt.best_model_path).name,
       'architecture':'pytorch-forecasting TemporalFusionTransformer; hidden=16, heads=2, encoder=24, decoder=1, quantile loss',
       'interpretation':'Direct 24-hour-ahead prediction; no future actual target is supplied to the encoder or decoder.'}


def run(root,offline=False,epochs=15,start='2026-09-01',end='2026-11-30'):
    root=Path(root);out=root/'results';art=root/'artifacts';out.mkdir(exist_ok=True);art.mkdir(exist_ok=True)
    df=panel(root/'data',start=start,end=end,offline=offline);df.to_csv(out/'panel.csv',index=False)
    import duckdb
    db=duckdb.connect(str(out/'grid.duckdb'));db.register('frame',df);db.execute('CREATE OR REPLACE TABLE grid_hourly AS SELECT * FROM frame');db.close()
    masks,splits=split_panel(df);all_preds={};metadata={'splits':splits,'tuning':{},'training_seconds':{}}
    tft_preds,tft_metadata=tft_fit_predict(df,masks,root,epochs);metadata['tft']=tft_metadata
    records=[];metrics=[];calibrators={};best_configs={}
    for series,group in df.groupby('series',sort=True):
        region,target=series.split('_',1);idx=group.index
        partition={k:group.loc[m.loc[idx]] for k,m in masks.items()}
        tr,va,ca,te=[partition[k] for k in ['train','validation','calibration','test']]
        predictions={}
        predictions['weekly_seasonal']={name:np.repeat(part.lag_168.to_numpy()[:,None],3,axis=1) for name,part in partition.items() if name!='train'}
        t=time.perf_counter()
        for model_name,weather in [('lightgbm_no_weather',False),('lightgbm_weather',True)]:
            columns=FEATURES if weather else FEATURES[:5]
            candidates=[]
            for leaves in [7,15]:
                model=LGBMRegressor(objective='quantile',alpha=.5,n_estimators=160,num_leaves=leaves,min_child_samples=30,learning_rate=.05,random_state=42,n_jobs=2,verbosity=-1)
                model.fit(tr[columns],tr.y)
                candidates.append((float(mean_absolute_error(va.y,model.predict(va[columns]))),leaves))
            score,leaves=min(candidates);metadata['tuning'][series+'_'+model_name]={'candidates':candidates,'chosen_leaves':leaves,'selection':'validation MAE only'}
            models=[]
            for q in QUANTILES:
                m=LGBMRegressor(objective='quantile',alpha=q,n_estimators=160,num_leaves=leaves,min_child_samples=30,learning_rate=.05,random_state=42,n_jobs=2,verbosity=-1)
                m.fit(tr[columns],tr.y);models.append(m)
                if weather:m.booster_.save_model(str(art/f'{series}-q{q}.txt'))
            predictions[model_name]={name:np.sort(np.column_stack([m.predict(part[columns]) for m in models]),axis=1) for name,part in partition.items() if name!='train'}
            if weather:best_configs[series]={'features':columns,'leaves':leaves}
        skmodels=[]
        for q in QUANTILES:
            m=GradientBoostingRegressor(loss='quantile',alpha=q,n_estimators=120,max_depth=2,random_state=42)
            m.fit(tr[FEATURES[:5]],tr.y);skmodels.append(m)
        predictions['sklearn_quantile']={name:np.sort(np.column_stack([m.predict(part[FEATURES[:5]]) for m in skmodels]),axis=1) for name,part in partition.items() if name!='train'}
        predictions['tft_weather']={}
        for name in ['validation','calibration','test']:
            part=partition[name]
            pred=tft_preds[name].query('series == @series').set_index('time_idx')
            if not set(part.time_idx).issubset(pred.index):raise ValueError('Missing TFT predictions')
            predictions['tft_weather'][name]=np.sort(pred.loc[part.time_idx,['q0','q1','q2']].to_numpy(),axis=1)
        metadata['training_seconds'][series]=time.perf_counter()-t
        calibrators[series]={}
        for model_name,preds in predictions.items():
            correction=conformal(ca.y.to_numpy(),preds['calibration']);calibrators[series][model_name]=correction
            p=preds['test'].copy();p[:,0]=np.maximum(0,p[:,0]-correction);p[:,1]=np.maximum(0,p[:,1]);p[:,2]=np.maximum(p[:,1],p[:,2]+correction)
            y=te.y.to_numpy();measure=evaluate(y,p)
            metrics.append({'series':series,'region':region,'target':target,'model':model_name,'n_test':len(y),**measure})
            for i,(_,row) in enumerate(te.iterrows()):
                records.append({'series':series,'region':region,'target':target,'model':model_name,'target_time':row.time.isoformat(),'origin':row.origin.isoformat(),'actual_mw':float(y[i]),'p05_mw':float(p[i,0]),'p50_mw':float(p[i,1]),'p95_mw':float(p[i,2])})
    pred=pd.DataFrame(records);pred.to_csv(out/'predictions.csv',index=False)
    score=pd.DataFrame(metrics);score.to_csv(out/'metrics.csv',index=False)
    # Paired daily block bootstrap for MAE differences. Negative favours weather LGBM.
    rng=np.random.default_rng(42);comparisons=[]
    for series in df.series.unique():
        pp=pred[pred.series==series].copy();pp['day']=pd.to_datetime(pp.target_time,utc=True).dt.floor('D')
        daily=pp.assign(error=np.abs(pp.actual_mw-pp.p50_mw)).groupby(['day','model']).error.mean().unstack()
        for other in ['weekly_seasonal','lightgbm_no_weather','sklearn_quantile','tft_weather']:
            delta=(daily.lightgbm_weather-daily[other]).to_numpy();samples=rng.choice(delta,size=(2000,len(delta)),replace=True).mean(axis=1)
            comparisons.append({'series':series,'comparison':'lightgbm_weather minus '+other,'mean_daily_mae_difference_mw':float(delta.mean()),'ci_025':float(np.quantile(samples,.025)),'ci_975':float(np.quantile(samples,.975)),'test_days':len(delta)})
    (out/'comparisons.json').write_text(json.dumps(comparisons,indent=2))
    summary={'status':'Executed regional research benchmark; not production validated',
      'regions':{'de':'Germany','fr':'France'},'targets':{'load':'country system load, MW','wind_solar':'onshore wind + offshore wind + solar generation, MW'},
      'start':df.time.min().isoformat(),'end':df.time.max().isoformat(),'hourly_rows':len(df),'forecast_horizon_hours':24,
      'weather_lead_hours':48,'weather_stations':{'de':['Berlin','Hamburg'],'fr':['Paris','Lyon']},'models':list(pred.model.unique()),
      'metadata':metadata,'environment':{p:importlib.metadata.version(p) for p in ['numpy','pandas','scikit-learn','lightgbm','torch','lightning','pytorch-forecasting','duckdb','fastapi']},
      'python':platform.python_version(),'hardware':platform.processor() or platform.machine(),
      'limitations':['Country-level markets, not subnational UK DMAs or GSP areas','Retrospective revised electricity series: no as-of revision/publication ledger; historical operational availability is not certified','Weather fixed-lead archive uses model lead times; dissemination/ingestion latency is not recorded','Two weather sites per country are proxies, not capacity-weighted national weather','A single roughly three-month season with one chronological holdout; no annual or independent prospective validation','Small CPU TFT budget and limited LightGBM validation search; not exhaustive tuning','Nominal conformal coverage is not guaranteed for dependent drifting time series','No real grid dispatch or reserve savings claimed']}
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    (art/'config.json').write_text(json.dumps({'series':best_configs,'correction':{s:v['lightgbm_weather'] for s,v in calibrators.items()},'trained_through':str(df.loc[masks['train'],'time'].max()),'calibrated_through':str(df.loc[masks['calibration'],'time'].max()),'forecast_horizon_hours':24},indent=2))
    demo=next(iter(df.loc[masks['test']].groupby('series')))[1].iloc[0]
    payload={'region':demo.region,'target':demo.target,'origin':demo.origin.isoformat(),'target_time':demo.time.isoformat(),
      'lag49':{'value':float(demo.lag_49),'observed_at':(demo.time-pd.Timedelta(hours=49)).isoformat(),'available_at':(demo.time-pd.Timedelta(hours=25)).isoformat()},
      'lag168':{'value':float(demo.lag_168),'observed_at':(demo.time-pd.Timedelta(hours=168)).isoformat(),'available_at':(demo.time-pd.Timedelta(hours=144)).isoformat()},
      'weather':{'valid_at':demo.time.isoformat(),'issued_at':demo.weather_available_at.isoformat(),'temperature':float(demo.temperature),'wind_speed':float(demo.wind_speed),'radiation':float(demo.radiation)}}
    (out/'example_request.json').write_text(json.dumps(payload,indent=2))
    # Plot directly from the saved predictions, preserving adverse model results.
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(4,1,figsize=(12,12),constrained_layout=True)
    for ax,(series,pp) in zip(axes,pred.query("model == 'lightgbm_weather'").groupby('series')):
        ts=pd.to_datetime(pp.target_time);ax.plot(ts,pp.actual_mw,label='Actual',color='black',linewidth=1);ax.plot(ts,pp.p50_mw,label='LightGBM median',linewidth=1)
        ax.fill_between(ts,pp.p05_mw,pp.p95_mw,alpha=.2,label='Calibrated nominal 90% interval');ax.set_title(series);ax.set_ylabel('MW');ax.legend(loc='upper left',ncol=3)
    fig.savefig(out/'forecast_comparison.svg');plt.close(fig)
    hashes={str(p.relative_to(art)):hashlib.sha256(p.read_bytes()).hexdigest() for p in art.iterdir() if p.is_file() and p.name!='checksums.json'}
    (art/'checksums.json').write_text(json.dumps(hashes,indent=2))
    print(score.to_string(index=False));print('Evidence saved:',out)
