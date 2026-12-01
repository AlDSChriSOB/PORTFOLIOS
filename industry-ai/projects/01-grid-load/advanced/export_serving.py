"""Export the validation-selected final rolling fold without using test labels."""
from pathlib import Path
import json,hashlib
import numpy as np
import pandas as pd
from grid_forecast.annual_data import annual_panel
from grid_forecast.rolling import partitions,fit_models
from grid_forecast.experiment import QUANTILES,conformal
from grid_forecast.data import FEATURES
ROOT=Path(__file__).resolve().parent

def run():
    base=ROOT/'annual';out=base/'serving';out.mkdir(exist_ok=True)
    df=annual_panel(base,True);masks=partitions(df,pd.Timestamp('2026-10-01',tz='UTC'));cases=[];config={'series':{},'correction':{},'forecast_horizon_hours':24};compact={}
    selected=[x for x in json.loads((base/'rolling/selection.json').read_text()) if x['fold'].startswith('2026-10')]
    def tree(node):
        if 'leaf_value' in node:return node['leaf_value']
        if node['decision_type']!='<=':raise ValueError('Unsupported categorical tree')
        return [node['split_feature'],node['threshold'],tree(node['left_child']),tree(node['right_child'])]
    for choice in selected:
        s=choice['series'];g=df[df.series==s];parts={k:g.loc[v.loc[g.index]] for k,v in masks.items()};tr,va,ca,te=[parts[k] for k in ['train','validation','calibration','test']]
        residual=choice['selected']=='lightgbm_residual'
        if choice['selected']=='weekly_seasonal':raise ValueError('Seasonal serving export must be explicitly implemented before promotion')
        predict,search,models=fit_models(tr,va,residual)
        config['series'][s]={'features':FEATURES,'mode':'residual' if residual else 'level','selected':choice['selected']};config['correction'][s]=conformal(ca.y.to_numpy(),predict(ca))
        compact[s]=[[tree(t['tree_structure']) for t in m.booster_.dump_model()['tree_info']] for m in models]
        for q,m in zip(QUANTILES,models):m.booster_.save_model(str(out/f'{s}-q{q}.txt'))
        saved=pd.read_csv(base/'rolling/predictions.csv.gz');saved=saved[(saved.series==s)&(saved.model=='validation_selected')&saved.fold.str.startswith('2026-10')]
        p=predict(te);p[:,0]=np.maximum(0,p[:,0]-config['correction'][s]);p[:,2]+=config['correction'][s]
        assert np.allclose(p[:,1],saved.p50.to_numpy(),rtol=0,atol=1e-6),'Export changed rolling forecasts'
        for _,row in te.iloc[::max(1,len(te)//20)].iterrows():
            t=row.time
            request={'region':row.region,'target':row.target,'origin':row.origin.isoformat(),'target_time':t.isoformat(),
                'lag49':{'value':row.lag_49,'observed_at':(t-pd.Timedelta(hours=49)).isoformat(),'available_at':(t-pd.Timedelta(hours=25)).isoformat()},
                'lag168':{'value':row.lag_168,'observed_at':(t-pd.Timedelta(hours=168)).isoformat(),'available_at':(t-pd.Timedelta(hours=144)).isoformat()},
                'weather':{'valid_at':t.isoformat(),'issued_at':row.weather_available_at.isoformat(),'temperature':row.temperature,'wind_speed':row.wind_speed,'radiation':row.radiation}}
            cases.append(request)
    config['trained_through']=df.loc[masks['train'],'time'].max().isoformat();config['calibrated_through']=df.loc[masks['calibration'],'time'].max().isoformat()
    (out/'config.json').write_text(json.dumps(config,indent=2));(out/'edge_models.json').write_text(json.dumps({'config':config,'trees':compact},separators=(',',':')))
    (out/'examples.json').write_text(json.dumps(cases,indent=2))
    (out/'checksums.json').write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file() and (p.suffix=='.txt' or p.name in ['config.json','edge_models.json','examples.json'])},indent=2))
    from grid_forecast.api import Bundle,ForecastRequest
    bundle=Bundle(out)
    (out/'python_predictions.json').write_text(json.dumps([bundle.predict(ForecastRequest.model_validate(p)).model_dump(mode='json') for p in cases],indent=2))
    print('Exported',len(cases),'evaluation-parity cases and',len(config['series']),'series')

if __name__=='__main__':run()
