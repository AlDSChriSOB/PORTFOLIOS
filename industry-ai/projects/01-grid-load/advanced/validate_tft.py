"""Assert that future target labels are not an input to the fitted TFT."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import torch
from pytorch_forecasting import TemporalFusionTransformer,TimeSeriesDataSet
ROOT=Path(__file__).resolve().parent

def main():
    torch.set_num_threads(2)
    model=TemporalFusionTransformer.load_from_checkpoint(ROOT/'artifacts/tft.ckpt',map_location='cpu',weights_only=False)
    df=pd.read_csv(ROOT/'results/panel.csv')
    cutoff=json.loads((ROOT/'results/summary.json').read_text())['metadata']['splits']['test_start']
    sample=df[(df.time_idx>=cutoff-24)&(df.time_idx<=cutoff+2)].copy()
    def predict(frame):
        ds=TimeSeriesDataSet.from_parameters(model.dataset_parameters,frame,min_prediction_idx=cutoff,stop_randomization=True)
        loader=ds.to_dataloader(train=False,batch_size=128,num_workers=0)
        return model.predict(loader,mode='quantiles',trainer_kwargs={'accelerator':'cpu','logger':False,'enable_progress_bar':False}).numpy()
    original=predict(sample)
    changed=sample.copy();changed['y']=changed.y*9+1_000_000
    altered=predict(changed)
    diff=float(np.max(np.abs(original-altered)))
    assert np.allclose(original,altered,rtol=0,atol=1e-5),f'TFT target leakage detected: {diff}'
    result={'status':'passed','predictions_checked':len(original),'max_absolute_prediction_change_mw':diff,
            'intervention':'Changed every encoder/decoder target label while retaining the forecast features and fitted normalizer',
            'meaning':'Targets are loss labels, not model covariates; does not certify upstream revision availability'}
    (ROOT/'results/tft_leakage_audit.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))

if __name__=='__main__':main()
