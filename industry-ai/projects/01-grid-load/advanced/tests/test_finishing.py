from pathlib import Path
import json
import unittest
import numpy as np
import pandas as pd
from grid_forecast.dispatch import simulate
from grid_forecast.annual_data import annual_panel
from grid_forecast.rolling import partitions
ROOT=Path(__file__).resolve().parents[1]

class RollingEvidence(unittest.TestCase):
    def test_monthly_selection_precedes_every_test_origin(self):
        rows=json.loads((ROOT/'annual/rolling/selection.json').read_text())
        self.assertEqual(len(rows),28)
        for r in rows:
            self.assertEqual(r['selected'],min(r['validation_mae_mw'],key=r['validation_mae_mw'].get))
            self.assertLess(pd.Timestamp(r['calibration_end']),pd.Timestamp(r['test_start'])-pd.Timedelta(hours=24))
    def test_quantile_order_and_nonoverlapping_folds(self):
        df=pd.read_csv(ROOT/'annual/rolling/predictions.csv.gz')
        self.assertTrue((df.p05<=df.p50).all() and (df.p50<=df.p95).all())
        self.assertFalse(df.duplicated(['series','model','time']).any())
        self.assertEqual(df.fold.nunique(),7)
    def test_missing_annual_values_not_filled(self):
        df=annual_panel(ROOT/'annual',True)
        for _,g in df.groupby('series'):
            self.assertTrue(np.isfinite(g[['y','lag_49','lag_168']]).all().all())
            raw=g.set_index('time')
            for lag in [49,168]:
                earlier=raw.index-pd.Timedelta(hours=lag);have=earlier.isin(raw.index)
                self.assertTrue(np.allclose(raw.loc[have,f'lag_{lag}'].to_numpy(),raw.reindex(earlier[have]).y.to_numpy()))
        audit=json.loads((ROOT/'annual/quality.json').read_text())
        self.assertGreater(sum(r['excluded_after_warmup'] for r in audit),0)

class ServingParity(unittest.TestCase):
    def test_latest_registry_matches_python_reference(self):
        from grid_forecast.api import Bundle,ForecastRequest
        root=ROOT/'annual/serving';bundle=Bundle(root)
        cases=json.loads((root/'examples.json').read_text());expected=json.loads((root/'python_predictions.json').read_text())
        self.assertEqual(len(cases),84)
        for case,ref in zip(cases,expected):
            got=bundle.predict(ForecastRequest.model_validate(case))
            for key in ['p05','p50','p95']:self.assertAlmostEqual(getattr(got,key),ref[key],places=5)

class DispatchPhysics(unittest.TestCase):
    def test_capacity_ramp_and_costs(self):
        frame=pd.DataFrame({'time':pd.date_range('2026-01-01',periods=4,freq='h',tz='UTC').astype(str),
            'load_p50':[0,300,0,300],'renew_p50':[0]*4,'load_p95':[100,400,100,400],'renew_p05':[0]*4,
            'load_actual':[0,500,0,500],'renew_actual':[0]*4})
        r=simulate(frame,100,.1)
        self.assertTrue((r.thermal_mw<=100).all())
        self.assertLessEqual(abs(r.thermal_mw.iloc[0]-50),10)
        self.assertTrue((r.thermal_mw.diff().dropna().abs()<=10+1e-6).all())
        self.assertTrue((r.reserved_mw<=20).all());self.assertGreater(r.unserved_mwh.sum(),0)
        expected=r.thermal_mw*70+r.reserved_mw*10+r.unserved_mwh*6000
        self.assertTrue(np.allclose(expected,r.cost_units))
    def test_bad_constraints_rejected(self):
        with self.assertRaises(ValueError):simulate(pd.DataFrame(),-1,.1)
    def test_scenarios_matched(self):
        d=pd.read_csv(ROOT/'annual/dispatch/sensitivity.csv')
        grouped=d.groupby(['fold','region','capacity_factor','ramp_fraction','reserve_price'])
        self.assertTrue((grouped.size()==4).all());self.assertTrue((grouped.hours.nunique()==1).all())

if __name__=='__main__':unittest.main()
