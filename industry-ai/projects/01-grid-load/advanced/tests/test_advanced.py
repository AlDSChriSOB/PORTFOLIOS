import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from grid_forecast.api import create_app,Bundle
from grid_forecast.data import cached_json,power_frame,weather_frame,panel
from grid_forecast.experiment import split_panel
ROOT=Path(__file__).resolve().parents[1]

class IngestionTests(unittest.TestCase):
    def test_checksum_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'test.json.gz';path.write_bytes(gzip.compress(b'{}'));path.with_suffix('.provenance.json').write_text(json.dumps({'sha256_uncompressed':'wrong'}))
            with self.assertRaisesRegex(ValueError,'checksum'):cached_json('',path,True)
    def test_missing_power_interval_rejected(self):
        raw=json.loads(gzip.decompress((ROOT/'data/power-de.json.gz').read_bytes()));raw['unix_seconds'].pop(40)
        for p in raw['production_types']:p['data'].pop(40)
        with self.assertRaisesRegex(ValueError,'Missing grid intervals'):power_frame(raw,'2026-09-01','2026-11-30')
    def test_partitions_purged_and_weather_historical(self):
        df=panel(ROOT/'data',offline=True);masks,_=split_panel(df)
        for a,b in [('train','validation'),('validation','calibration'),('calibration','test')]:
            self.assertLess(df.loc[masks[a],'time'].max(),df.loc[masks[b],'origin'].min())
        self.assertTrue((df.weather_available_at<=df.origin).all())
        self.assertTrue((df.time-df.weather_available_at==pd.Timedelta(hours=48)).all())
    def test_renewables_are_mw_not_carbon_or_shares(self):
        raw=json.loads(gzip.decompress((ROOT/'data/power-fr.json.gz').read_bytes()));df=power_frame(raw,'2026-09-01','2026-11-30')
        self.assertGreater(df.wind_solar.max(),1000);self.assertGreater(df.load.mean(),10000)

class APITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example=json.loads((ROOT/'results/example_request.json').read_text())
    def request(self,payload):
        with TestClient(create_app(ROOT/'artifacts')) as client:return client.post('/v1/forecast',json=payload)
    def test_health_and_openapi(self):
        with TestClient(create_app(ROOT/'artifacts')) as client:
            self.assertEqual(client.get('/health').status_code,200)
            self.assertIn('/v1/forecast',client.get('/openapi.json').json()['paths'])
    def test_prediction_matches_saved_evaluation(self):
        r=self.request(self.example);self.assertEqual(r.status_code,200,r.text);out=r.json()
        pred=pd.read_csv(ROOT/'results/predictions.csv');p=pred[(pred.series==self.example['region']+'_'+self.example['target'])&(pred.model=='lightgbm_weather')&(pred.target_time==self.example['target_time'])].iloc[0]
        for key,col in [('p05','p05_mw'),('p50','p50_mw'),('p95','p95_mw')]:self.assertAlmostEqual(out[key],p[col],places=5)
        self.assertLessEqual(out['p05'],out['p50']);self.assertLessEqual(out['p50'],out['p95'])
    def test_all_four_series_match_saved_predictions(self):
        panel_data=pd.read_csv(ROOT/'results/panel.csv');predictions=pd.read_csv(ROOT/'results/predictions.csv')
        for series,pp in predictions.query("model == 'lightgbm_weather'").groupby('series'):
            saved=pp.iloc[0];row=panel_data[(panel_data.series==series)&(pd.to_datetime(panel_data.time,utc=True)==pd.Timestamp(saved.target_time))].iloc[0]
            t=pd.Timestamp(saved.target_time);p=copy.deepcopy(self.example)
            p.update(region=row.region,target=row.target,origin=saved.origin,target_time=saved.target_time)
            for lag,name in [(49,'lag49'),(168,'lag168')]:
                p[name]={'value':float(row[f'lag_{lag}']),'observed_at':(t-pd.Timedelta(hours=lag)).isoformat(),'available_at':(t-pd.Timedelta(hours=lag-24)).isoformat()}
            p['weather']={'valid_at':t.isoformat(),'issued_at':(t-pd.Timedelta(hours=48)).isoformat(),'temperature':float(row.temperature),'wind_speed':float(row.wind_speed),'radiation':float(row.radiation)}
            response=self.request(p);self.assertEqual(response.status_code,200,response.text)
            self.assertAlmostEqual(response.json()['p50'],saved.p50_mw,places=5)

    def test_future_observation_rejected(self):
        p=copy.deepcopy(self.example);p['lag49']['available_at']=p['target_time'];self.assertEqual(self.request(p).status_code,422)
    def test_realised_weather_rejected(self):
        p=copy.deepcopy(self.example);p['weather']['issued_at']=p['target_time'];self.assertEqual(self.request(p).status_code,422)
    def test_wrong_horizon_region_and_extra_fields(self):
        for key,value in [('region','gb'),('target_time',self.example['origin']),('unexpected','yes')]:
            p=copy.deepcopy(self.example);p[key]=value;self.assertEqual(self.request(p).status_code,422)
    def test_non_finite_negative_and_naive_times_rejected(self):
        for value in [-1,'NaN','Infinity']:
            p=copy.deepcopy(self.example);p['lag49']['value']=value;self.assertEqual(self.request(p).status_code,422)
        p=copy.deepcopy(self.example);p['origin']=p['origin'][:19];self.assertEqual(self.request(p).status_code,422)
    def test_corrupt_artifact_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            import shutil
            dest=Path(d)/'artifacts';shutil.copytree(ROOT/'artifacts',dest)
            config=dest/'config.json';config.write_text(config.read_text()+' ')
            with self.assertRaisesRegex(ValueError,'checksum'):Bundle(dest)

if __name__=='__main__':unittest.main()
