"""Optional periodic provider refresh; does not control transit service or send notifications."""
import argparse,os,time,json
import requests
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--once',action='store_true');p.add_argument('--interval',type=int,default=120);a=p.parse_args()
 if a.interval<60:raise SystemExit('Use an interval of at least 60 seconds.')
 base=os.getenv('APP_URL','http://127.0.0.1:8006');headers={'X-Operator-Key':os.environ['APP_TOKEN']}
 while True:
  try:
   r=requests.post(base+'/api/refresh',headers=headers,json={'actor':'scheduled-provider-ingestion'},timeout=400);r.raise_for_status();print(json.dumps(r.json()),flush=True)
  except requests.RequestException as e:print(json.dumps({'status':'refresh_failed','message':'Provider or application unavailable; previous snapshot preserved.'}),flush=True)
  if a.once:break
  time.sleep(a.interval)
