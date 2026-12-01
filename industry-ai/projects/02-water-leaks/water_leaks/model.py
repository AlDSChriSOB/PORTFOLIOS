import numpy as np
import pandas as pd
import torch
from torch import nn

WINDOW=24
class LSTMAutoencoder(nn.Module):
    def __init__(self,features,hidden=24,latent=8):
        super().__init__()
        self.encoder=nn.LSTM(features,hidden,batch_first=True)
        self.bottleneck=nn.Linear(hidden,latent)
        self.decoder=nn.LSTM(latent,hidden,batch_first=True)
        self.output=nn.Linear(hidden,features)
    def forward(self,x):
        _,(hidden,_)=self.encoder(x)
        z=self.bottleneck(hidden[-1])
        decoded,_=self.decoder(z[:,None,:].expand(-1,x.shape[1],-1))
        return self.output(decoded)

def fit_scaler(frame):
    center=frame.median().to_numpy()
    scale=(frame.quantile(.75)-frame.quantile(.25)).to_numpy()/1.349
    return center,np.maximum(scale,0.05)

def windows(values,index,stride=1):
    indices=np.arange(WINDOW-1,len(values),stride)
    indices=np.array([i for i in indices if index[i]-index[i-WINDOW+1]==pd.Timedelta(hours=WINDOW-1)],dtype=int)
    if not len(indices): return np.empty((0,WINDOW,values.shape[1]),np.float32),indices
    return np.stack([values[i-WINDOW+1:i+1] for i in indices]).astype(np.float32),indices

def fit_lstm(z,index,epochs=18):
    torch.manual_seed(42); torch.set_num_threads(2); torch.use_deterministic_algorithms(True)
    model=LSTMAutoencoder(z.shape[1]); optimizer=torch.optim.Adam(model.parameters(),lr=.002)
    x,_=windows(z,index,stride=3)
    generator=torch.Generator().manual_seed(42)
    loader=torch.utils.data.DataLoader(torch.from_numpy(x),batch_size=128,shuffle=True,generator=generator)
    losses=[]
    for epoch in range(epochs):
        total=0.; n=0
        for batch in loader:
            optimizer.zero_grad(); prediction=model(batch)
            loss=nn.functional.smooth_l1_loss(prediction,batch)
            loss.backward(); nn.utils.clip_grad_norm_(model.parameters(),1.)
            optimizer.step(); total+=loss.item()*len(batch); n+=len(batch)
        losses.append(total/n)
    model.eval()
    return model,losses

def reconstruct(model,z,index):
    x,indices=windows(z,index)
    residual=np.full_like(z,np.nan,dtype=float)
    with torch.no_grad():
        for offset in range(0,len(x),256):
            b=torch.from_numpy(x[offset:offset+256]); predicted=model(b).numpy()
            # Endpoint reconstruction uses only the current hour and the past 23 full hours.
            residual[indices[offset:offset+256]]=np.abs(predicted[:,-1]-b.numpy()[:,-1])
    return residual

def seasonal_fit(train):
    keys=train.index.dayofweek*24+train.index.hour
    template=train.groupby(keys).median().reindex(range(168))
    if template.isna().any().any(): raise ValueError('Training data do not cover a full week')
    return template.to_numpy()

def seasonal_residual(frame,template,scale):
    keys=frame.index.dayofweek*24+frame.index.hour
    return np.abs((frame.to_numpy()-template[keys])/scale)

def score(residual):
    # All features detect anomalies; only pressure sensors support spatial triage.
    valid=np.isfinite(residual).all(axis=1)
    result=np.full(len(residual),np.nan)
    result[valid]=np.max(residual[valid],axis=1)
    return result
