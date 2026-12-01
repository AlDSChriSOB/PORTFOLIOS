import fs from 'node:fs';
import assert from 'node:assert/strict';
import {forecast,handler} from './runtime.js';
const root=new URL('../annual/',import.meta.url);
const models=JSON.parse(fs.readFileSync(new URL('serving/edge_models.json',root)));
const cases=JSON.parse(fs.readFileSync(new URL('serving/examples.json',root)));
const expected=JSON.parse(fs.readFileSync(new URL('serving/python_predictions.json',root)));
let maxError=0;
for(let i=0;i<cases.length;i++){
 const result=forecast(cases[i],models);
 for(const k of ['p05','p50','p95']){maxError=Math.max(maxError,Math.abs(result[k]-expected[i][k]));assert.ok(Math.abs(result[k]-expected[i][k])<1e-5,'Tree evaluator differs from Python')}
}
const service=handler(models,{tested:true},'<html>Grid</html>');
assert.equal((await service.fetch(new Request('http://test/health'))).status,200);
assert.equal((await service.fetch(new Request('http://test/'))).status,200);
for(const mutate of [p=>p.region='unknown',p=>p.lag49.available_at=p.target_time,p=>p.weather.issued_at=p.target_time,p=>p.extra=true,p=>p.lag49.value=-1,p=>p.origin='2026-10-01']){
 const p=structuredClone(cases[0]);mutate(p);const r=await service.fetch(new Request('http://test/v1/forecast',{method:'POST',body:JSON.stringify(p)}));assert.equal(r.status,422);
}
assert.equal((await service.fetch(new Request('http://test/v1/forecast'))).status,405);
assert.equal((await service.fetch(new Request('http://test/v1/forecast',{method:'POST',body:JSON.stringify(cases[0])}))).status,200);
const result={status:'passed',parity_cases:cases.length,max_absolute_difference_mw:maxError,invalid_request_checks:6,transport:'Worker Fetch API evaluated in Node, plus separate Python HTTP service test'};
fs.writeFileSync(new URL('serving/edge_validation.json',root),JSON.stringify(result,null,2));console.log(result);
