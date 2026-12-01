"""Start a real Uvicorn process and measure local HTTP forecast calls."""
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent

def main():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    process=subprocess.Popen([sys.executable,'-m','uvicorn','grid_forecast.api:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    try:
        base=f'http://127.0.0.1:{port}'
        for _ in range(100):
            if process.poll() is not None:raise RuntimeError(process.stderr.read().decode())
            try:
                with urllib.request.urlopen(base+'/health',timeout=1) as response:
                    assert response.status==200;break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('Service failed to become ready')
        payload=(ROOT/'results/example_request.json').read_bytes();times=[]
        for i in range(105):
            start=time.perf_counter()
            req=urllib.request.Request(base+'/v1/forecast',data=payload,headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=10) as response:
                result=json.load(response)
                assert response.status==200 and 0<=result['p05']<=result['p50']<=result['p95']
            if i>=5:times.append((time.perf_counter()-start)*1000)
        report={'status':'passed','transport':'real loopback HTTP to Uvicorn CPU process','requests':100,'warmup_requests':5,'concurrency':1,
                'median_ms':float(np.median(times)),'p95_ms':float(np.quantile(times,.95)),
                'scope':'Local development smoke benchmark including HTTP, validation, feature creation and model scoring; not a production SLA or load test'}
        (ROOT/'results/http_smoke.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))
    finally:
        process.terminate()
        try:process.wait(timeout=10)
        except subprocess.TimeoutExpired:process.kill();process.wait()

if __name__=='__main__':main()
