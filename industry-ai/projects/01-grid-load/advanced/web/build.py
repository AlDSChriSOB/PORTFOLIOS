"""Bundle a dependency-free hosted evaluator and dashboard from verified evidence."""
from pathlib import Path
import json
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]

def build(destination):
    annual=ROOT/'annual';models=json.loads((annual/'serving/edge_models.json').read_text());examples=json.loads((annual/'serving/examples.json').read_text())
    cases={}
    for p in examples:cases.setdefault(p['region']+'_'+p['target'],p)
    scores=pd.read_csv(annual/'rolling/aggregate.csv');dispatch=pd.read_csv(annual/'dispatch/sensitivity.csv')
    totals=dispatch.groupby(['region','model','policy','capacity_factor','ramp_fraction','reserve_price'],as_index=False)[['reserved_mwh','unserved_mwh','cost_units']].sum()
    pred=pd.read_csv(annual/'rolling/predictions.csv.gz');pred=pred[(pred.model=='validation_selected')&pred.fold.str.startswith('2026-10')]
    charts={s:g.head(168)[['time','actual','p50']].to_dict('records') for s,g in pred.groupby('series')}
    evidence={'metrics':scores.to_dict('records'),'dispatch':totals.to_dict('records'),'examples':cases,'charts':charts,
        'validation_summary':json.loads((annual/'rolling/summary.json').read_text()),'dispatch_summary':json.loads((annual/'dispatch/summary.json').read_text())}
    runtime=(ROOT/'web/runtime.js').read_text();html=(ROOT/'web/index.html').read_text()
    source=runtime+'\nconst MODELS='+json.dumps(models,separators=(',',':'))+';\nconst EVIDENCE='+json.dumps(evidence,separators=(',',':'))+';\nconst HTML='+json.dumps(html)+';\nexport default handler(MODELS,EVIDENCE,HTML);\n'
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True);destination.write_text(source)
    print('Built worker',destination,len(source.encode()),'bytes')

if __name__=='__main__':
    import sys
    build(sys.argv[1])
