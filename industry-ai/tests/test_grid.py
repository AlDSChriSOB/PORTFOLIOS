import importlib.util
import json
from pathlib import Path
import unittest
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('grid',ROOT/'projects/01-grid-load/pipeline.py')
grid=importlib.util.module_from_spec(spec);spec.loader.exec_module(grid)

class DataContract(unittest.TestCase):
    def setUp(self):
        self.payload=json.loads((ROOT/'projects/01-grid-load/results/source.json').read_text())
    def test_missing_interval_rejected(self):
        self.payload['data'].pop(4)
        with self.assertRaisesRegex(ValueError,'Missing'):grid.clean(self.payload)
    def test_duplicate_rejected(self):
        self.payload['data'].append(self.payload['data'][0])
        with self.assertRaisesRegex(ValueError,'Duplicate'):grid.clean(self.payload)
    def test_late_publication_rejected(self):
        df=grid.clean(self.payload)
        df['published']=df.index+pd.Timedelta(days=20)
        with self.assertRaisesRegex(ValueError,'Unavailable'):grid.features(df)
    def test_lags_never_use_target(self):
        df=grid.clean(self.payload);x,y=grid.features(df)
        changed=df.copy();t=x.index[-1];changed.loc[t,'load_mw']*=2
        xx,yy=grid.features(changed)
        pd.testing.assert_series_equal(x.loc[t],xx.loc[t])
        self.assertNotEqual(y.loc[t],yy.loc[t])
    def test_all_twenty_have_acceptance_criteria(self):
        data=json.loads((ROOT/'programme.json').read_text())
        self.assertEqual([d['id'] for d in data],list(range(1,21)))
        for d in data:
            self.assertTrue((ROOT/d['path']/'README.md').is_file())
            self.assertTrue(d['data_contract'] and d['evaluation'])

if __name__=='__main__':unittest.main()
