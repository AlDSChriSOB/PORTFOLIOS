"""Independent full-year German TFT holdout; France has incomplete early telemetry."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from grid_forecast.annual_data import annual_panel
from grid_forecast.experiment import split_panel,tft_fit_predict,conformal,evaluate
ROOT=Path(__file__).resolve().parent/'annual'
if __name__=='__main__':
    df=annual_panel(ROOT,True);df=df[df.region=='de'].copy();df.time_idx-=df.time_idx.min()
    masks,splits=split_panel(df);r=ROOT/'tft';(r/'artifacts').mkdir(parents=True,exist_ok=True)
    pred,metadata=tft_fit_predict(df,masks,r,15);results=[]
    for series,g in df.groupby('series'):
        ca=g.loc[masks['calibration'].loc[g.index]];te=g.loc[masks['test'].loc[g.index]]
        def predictions(name,rows):
            p=pred[name].query('series == @series').set_index('time_idx').loc[rows.time_idx,['q0','q1','q2']].to_numpy()
            return np.maximum(0,np.sort(p,axis=1))
        for name in ['tft_weather','weekly_seasonal']:
            cp=predictions('calibration',ca) if name=='tft_weather' else np.repeat(ca.lag_168.to_numpy()[:,None],3,axis=1)
            tp=predictions('test',te) if name=='tft_weather' else np.repeat(te.lag_168.to_numpy()[:,None],3,axis=1)
            correction=conformal(ca.y.to_numpy(),cp);tp[:,0]=np.maximum(0,tp[:,0]-correction);tp[:,2]+=correction
            results.append({'series':series,'model':name,'n':len(te),**evaluate(te.y.to_numpy(),tp)})
    pd.DataFrame(results).to_csv(r/'metrics.csv',index=False)
    (r/'summary.json').write_text(json.dumps({'status':'executed','metadata':metadata,'splits':splits,'scope':'German load/wind-solar only, separate fixed holdout; not a monthly rolling TFT comparison. French early telemetry gaps are not imputed.'},indent=2))
    print(pd.DataFrame(results).to_string(index=False))
