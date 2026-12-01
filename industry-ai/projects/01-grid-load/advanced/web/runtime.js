export function forecast(p,bundle){
 const fail=m=>{throw new Error(m)};
 const obj=(v,keys)=>{if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).length!==keys.length||keys.some(k=>!(k in v)))fail('Missing or unknown fields')};
 const number=(v,min,max)=>{if(typeof v!=='number'||!Number.isFinite(v)||v<min||v>max)fail('Invalid numeric value');return v};
 const date=v=>{if(typeof v!=='string'||!/(Z|[+-]\d\d:\d\d)$/.test(v)||!Number.isFinite(Date.parse(v)))fail('Timezone-aware timestamp required');return Date.parse(v)};
 obj(p,['region','target','origin','target_time','lag49','lag168','weather']);
 const series=p.region+'_'+p.target;const cfg=bundle.config;
 if(!Object.hasOwn(cfg.series,series))fail('Unsupported region or target');
 const t=date(p.target_time),origin=date(p.origin),hour=3600000;
 if(t-origin!==24*hour||t%hour!==0)fail('Only an exact-hour, 24-hour horizon is supported');
 if(origin<Date.parse(cfg.calibrated_through))fail('Origin precedes calibration');
 for(const [lag,obs] of [[49,p.lag49],[168,p.lag168]]){
  obj(obs,['value','observed_at','available_at']);number(obs.value,0,1e6);
  if(date(obs.observed_at)!==t-lag*hour||date(obs.available_at)>origin||date(obs.available_at)<date(obs.observed_at))fail('Observation is unavailable or misaligned');
 }
 obj(p.weather,['valid_at','issued_at','temperature','wind_speed','radiation']);
 if(date(p.weather.valid_at)!==t||date(p.weather.issued_at)!==t-48*hour)fail('A fixed 48-hour-lead weather forecast is required');
 const d=new Date(t);const features=[p.lag49.value,p.lag168.value,Math.sin(2*Math.PI*d.getUTCHours()/24),Math.cos(2*Math.PI*d.getUTCHours()/24),(d.getUTCDay()+6)%7,
   number(p.weather.temperature,-100,70),number(p.weather.wind_speed,0,300),number(p.weather.radiation,0,1600)];
 const score=trees=>trees.reduce((sum,tree)=>{let n=tree;while(Array.isArray(n))n=features[n[0]]<=n[1]?n[2]:n[3];return sum+n},0);
 const values=bundle.trees[series].map(score).sort((a,b)=>a-b);
 if(cfg.series[series].mode==='residual')for(let i=0;i<3;i++)values[i]+=p.lag168.value;
 return {region:p.region,target:p.target,origin:p.origin,target_time:p.target_time,unit:'MW',model:cfg.series[series].selected,
   p05:Math.max(0,values[0]-cfg.correction[series]),p50:Math.max(0,values[1]),p95:Math.max(0,values[1],values[2]+cfg.correction[series]),
   nominal_coverage:.9,trained_through:cfg.trained_through,calibrated_through:cfg.calibrated_through,status:'Research model; not operationally validated'};
}

export function handler(models,evidence,html){
 const json=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'content-type':'application/json','cache-control':'no-store','x-content-type-options':'nosniff'}});
 return {async fetch(request){
  const path=new URL(request.url).pathname;
  if(path==='/health')return json({status:'ready',series:Object.keys(models.config.series),runtime:'LightGBM tree evaluator; parity-tested against Python reference',horizon_hours:24});
  if(path==='/evidence'&&request.method==='GET')return json(evidence);
  if(path==='/v1/forecast'){
   if(request.method!=='POST')return json({detail:'Use POST'},405);
   if(Number(request.headers.get('content-length'))>16384)return json({detail:'Request too large'},413);
   try{const body=await request.text();if(body.length>16384)return json({detail:'Request too large'},413);return json(forecast(JSON.parse(body),models))}catch(e){return json({detail:e.message},422)}
  }
  if(path==='/'&&request.method==='GET')return new Response(html,{headers:{'content-type':'text/html;charset=utf-8','x-content-type-options':'nosniff','referrer-policy':'same-origin'}});
  return json({detail:'Not found'},404);
 }};
}
