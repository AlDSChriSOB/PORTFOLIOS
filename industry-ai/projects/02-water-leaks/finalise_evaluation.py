"""Recompute evaluation from frozen scores without fitting or changing thresholds."""
import hashlib
import json
import pandas as pd
from water_leaks.data import ROOT,topology,events
from water_leaks.evaluate import alerts,evaluate
from water_leaks.experiment import plots,report,save_json

scores=pd.read_csv(ROOT/'results/scores.csv.gz',index_col=0,parse_dates=True)
config=json.loads((ROOT/'models/config.json').read_text())
metrics=json.loads((ROOT/'results/metrics.json').read_text())
test=scores.loc['2019'];coords,pipes=topology()
for name,m in metrics.items():
    aa=alerts(test[name],m['threshold'],test[name+'_sensor'],test.index)
    m['temporal_onset']=evaluate(aa,events(2019),coords,pipes)
    m['spatial_300m_onset']=evaluate(aa,events(2019),coords,pipes,spatial_limit=300)
save_json(ROOT/'results/metrics.json',metrics)
plots(scores,metrics,coords,pipes);report(metrics,config)
checksums={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
           for p in list((ROOT/'models').glob('*'))+list((ROOT/'results').glob('*'))
           if p.is_file() and p.name not in ['checksums.json','deployment.json','browser.json','tests.xml'] and p.suffix!='.png'}
save_json(ROOT/'results/checksums.json',checksums)
