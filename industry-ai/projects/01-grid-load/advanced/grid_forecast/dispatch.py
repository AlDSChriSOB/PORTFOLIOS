"""Constrained hourly dispatch of a hypothetical thermal fleet; no real savings claims."""
import json
from pathlib import Path
import numpy as np
import pandas as pd


def simulate(frame,capacity,ramp_fraction,reserve_fraction=.2,policy='calibrated',reserve_price=10,energy_price=70,shortage_penalty=6000):
    if capacity<=0 or not 0<ramp_fraction<=1:raise ValueError('Invalid fleet constraints')
    if policy not in ['calibrated','fixed']:raise ValueError('Unknown reserve policy')
    rows=[];last=None;previous_time=None
    for row in frame.itertuples():
        point=max(0,row.load_p50-row.renew_p50)
        upper=max(0,row.load_p95-row.renew_p05)
        actual=max(0,row.load_actual-row.renew_actual)
        # Gaps create independent episodes, rather than pretending missing hours are contiguous.
        ts=pd.Timestamp(row.time)
        if last is None or ts-previous_time!=pd.Timedelta(hours=1):last=capacity*.5
        minimum=max(0,last-capacity*ramp_fraction);maximum=min(capacity,last+capacity*ramp_fraction)
        scheduled=float(np.clip(point,minimum,maximum))
        desired=max(0,upper-point) if policy=='calibrated' else .1*max(0,row.load_p50)
        reserved=min(desired,capacity*reserve_fraction,max(0,maximum-scheduled))
        delivered=float(np.clip(actual,minimum,scheduled+reserved))
        shortage=max(0,actual-delivered);surplus=max(0,delivered+row.renew_actual-row.load_actual)
        if delivered>capacity+1e-6 or abs(delivered-last)>capacity*ramp_fraction+1e-6:raise AssertionError('Dispatch infeasible')
        cost=delivered*energy_price+reserved*reserve_price+shortage*shortage_penalty
        rows.append({'time':row.time,'scheduled_mw':scheduled,'reserved_mw':reserved,'thermal_mw':delivered,'unserved_mwh':shortage,'surplus_mwh':surplus,'cost_units':cost})
        last=delivered;previous_time=ts
    return pd.DataFrame(rows)


def paired_frame(pred,fold,region,model):
    p=pred[(pred.fold==fold)&(pred.region==region)&(pred.model==model)]
    l=p[p.target=='load'].set_index('time');r=p[p.target=='wind_solar'].set_index('time');idx=l.index.intersection(r.index)
    l=l.loc[idx].sort_index();r=r.loc[l.index]
    return pd.DataFrame({'time':l.index,'load_actual':l.actual,'renew_actual':r.actual,'load_p50':l.p50,'renew_p50':r.p50,'load_p95':l.p95,'renew_p05':r.p05}).reset_index(drop=True)


def run(root):
    root=Path(root);out=root/'dispatch';out.mkdir(exist_ok=True)
    pred=pd.read_csv(root/'rolling/predictions.csv.gz');fleets=json.loads((root/'rolling/fleet_assumptions.json').read_text());scores=[];traces=[]
    for fleet in fleets:
        fold,region=fleet['fold'],fleet['region']
        for model in ['weekly_seasonal','validation_selected']:
            frame=paired_frame(pred,fold,region,model)
            for policy in ['fixed','calibrated']:
                for factor,ramp,price in [(f,r,p) for f in [.9,1.,1.2] for r in [.05,.1,.2] for p in [5,10,25]]:
                    dispatch=simulate(frame,fleet['reference_capacity_mw']*factor,ramp,policy=policy,reserve_price=price)
                    scores.append({'fold':fold,'region':region,'model':model,'policy':policy,'capacity_factor':factor,'ramp_fraction':ramp,'reserve_price':price,'hours':len(dispatch),
                        'reserved_mwh':float(dispatch.reserved_mw.sum()),'thermal_mwh':float(dispatch.thermal_mw.sum()),'unserved_mwh':float(dispatch.unserved_mwh.sum()),'shortage_hours':int((dispatch.unserved_mwh>0).sum()),'surplus_mwh':float(dispatch.surplus_mwh.sum()),'cost_units':float(dispatch.cost_units.sum())})
                    if factor==1 and ramp==.1 and price==10:
                        dispatch['fold']=fold;dispatch['region']=region;dispatch['model']=model;dispatch['policy']=policy;traces.append(dispatch)
    result=pd.DataFrame(scores);result.to_csv(out/'sensitivity.csv',index=False)
    trace=pd.concat(traces,ignore_index=True);trace.to_csv(out/'reference_traces.csv.gz',index=False,compression={'method':'gzip','mtime':0})
    reference=result.query('capacity_factor == 1 and ramp_fraction == .1 and reserve_price == 10')
    totals=reference.groupby(['region','model','policy'],as_index=False)[['hours','reserved_mwh','unserved_mwh','shortage_hours','surplus_mwh','cost_units']].sum();totals.to_csv(out/'reference_totals.csv',index=False)
    # Paired policy effects under identical weather, actuals and fleet scenarios.
    baseline=result.query("model == 'weekly_seasonal' and policy == 'fixed'").set_index(['fold','region','capacity_factor','ramp_fraction','reserve_price'])
    proposed=result.query("model == 'validation_selected' and policy == 'calibrated'").set_index(baseline.index.names)
    paired=pd.DataFrame({'cost_difference_units':proposed.cost_units-baseline.cost_units,'unserved_difference_mwh':proposed.unserved_mwh-baseline.unserved_mwh,'reserve_difference_mwh':proposed.reserved_mwh-baseline.reserved_mwh})
    paired.to_csv(out/'paired_effects.csv')
    summary={'status':'Executed hypothetical hourly dispatch study','scenario_count':27,'fold_region_pairs':len(fleets),'reference_fleet':'Training-only net-load 99.5th percentile x 1.15',
        'constraints':{'capacity_factors':[.9,1,1.2],'ramp_fraction_per_hour':[.05,.1,.2],'maximum_reserve_fraction':.2},
        'cost_assumptions':{'thermal_energy_units_per_mwh':70,'reserve_capacity_units_per_mw_hour':[5,10,25],'shortage_units_per_mwh':6000},
        'scenario_pairs_with_lower_cost_fraction':float((paired.cost_difference_units<0).mean()),'scenario_pairs_with_lower_unserved_fraction':float((paired.unserved_difference_mwh<0).mean()),
        'limitations':['Illustrative cost units, not measured monetary savings','A single aggregate thermal fleet, no unit commitment/network/power-flow/start-up/storage model',
          'Net-load upper envelope combines marginal load/renewable bounds; it is not a joint 90% interval','Hourly rolling physical response uses previous actual output and a 24-hour-ahead forecast; not a complete day-ahead market-clearing simulation',
          'Episodes start at the same 50% capacity output for all policies; missing hours restart matched episodes','Capacity/ramp/reserve assumptions are hypothetical and require operator validation']}
    (out/'summary.json').write_text(json.dumps(summary,indent=2));print(totals.to_string(index=False));print(json.dumps(summary,indent=2))

if __name__=='__main__':run(Path(__file__).resolve().parents[1]/'annual')
