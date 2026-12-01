"""Independently regenerate the revision in a disposable copy, preserving release evidence."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import numpy as np
import pandas as pd
from water_leaks.data import ROOT


def run():
    with tempfile.TemporaryDirectory(prefix='water-reproduction-') as directory:
        copy=Path(directory)/'project'
        shutil.copytree(ROOT,copy,ignore=shutil.ignore_patterns('state','__pycache__','.pytest_cache','.env','tests.xml','deployment.json','browser.json','*.png'))
        result=subprocess.run([sys.executable,'-m','water_leaks.revision'],cwd=copy,text=True,capture_output=True)
        if result.returncode:raise RuntimeError(result.stderr[-5000:])
        expected=json.loads((ROOT/'models/revision.json').read_text());actual=json.loads((copy/'models/revision.json').read_text())
        for key in ['method','threshold','persistence_hours','noise_fit_end','selection_period']:
            assert expected[key]==actual[key],key
        for key in ['noise_scale','neighbour_weights','distances_m']:
            np.testing.assert_allclose(expected[key],actual[key],rtol=1e-12,atol=1e-12)
        expected_metrics=json.loads((ROOT/'results/revision/metrics.json').read_text())['topology_change_detector']
        actual_metrics=json.loads((copy/'results/revision/metrics.json').read_text())['topology_change_detector']
        for kind in ['temporal_onset','spatial_300m_onset']:
            e,a=expected_metrics[kind],actual_metrics[kind]
            for key in ['events','alerts','matched','missed','false_alerts']:assert e[key]==a[key],(kind,key)
            for key in ['event_precision','event_recall','median_delay_hours','median_path_error_m']:
                np.testing.assert_allclose(e[key],a[key],rtol=1e-10,atol=1e-10)
            assert [(x['pipe'],x['alert'],x['sensor']) for x in e['matches']]==[(x['pipe'],x['alert'],x['sensor']) for x in a['matches']]
        expected_scores=pd.read_csv(ROOT/'results/revision/sensor_scores.csv.gz',index_col=0)
        actual_scores=pd.read_csv(copy/'results/revision/sensor_scores.csv.gz',index_col=0)
        assert expected_scores.index.equals(actual_scores.index) and expected_scores.columns.equals(actual_scores.columns)
        np.testing.assert_allclose(expected_scores,actual_scores,rtol=1e-7,atol=1e-8,equal_nan=True)
    receipt=dict(status='passed',selected_configuration=True,all_2019_sensor_scores=True,
                 event_assignments_and_metrics=True,source_evidence_preserved=True,
                 scope='Reproduction of frozen retrospective evidence, not a new independent test')
    (ROOT/'results/revision-reproduction.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))

if __name__=='__main__':run()
