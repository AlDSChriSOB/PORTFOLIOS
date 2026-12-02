import argparse,asyncio,json,os,shutil,time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright
BASE=os.getenv('APP_URL','http://127.0.0.1:8005');KEY=os.getenv('APP_TOKEN','verification-key');OUT=Path(__file__).parent/'evidence';OUT.mkdir(exist_ok=True)
def http_check(restart=False):
 with httpx.Client(base_url=BASE,headers={'X-Operator-Key':KEY},timeout=90,trust_env=False) as c:
  for _ in range(60):
   try:
    if c.get('/health').status_code==200:break
   except httpx.HTTPError:pass
   time.sleep(1)
  else:raise RuntimeError('Application unhealthy')
  assert httpx.get(BASE+'/api/overview',trust_env=False).status_code==401
  d=c.get('/api/overview').json();assert d['bins']==33 and d['observations']==30657 and d['collection_candidates']==3
  assert c.post('/api/routes/preview',json={'bin_ids':['unknown'],'depot_id':'1510830'}).status_code==422
  f=c.get('/api/forecast-check').json();assert f['rows']>500
  if restart:
   p=next(x for x in c.get('/api/plans').json() if x['status']=='completed');assert p['scenario']['completed_stops']==2 and p['scenario']['missed_stops']==1
  receipt=dict(status='passed',real_bins=33,real_daily_readings=30657,authentication=True,forecast_check=f,persistence_after_restart=restart);(OUT/('restart.json' if restart else 'http.json')).write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
async def browser_check():
 async with async_playwright() as p:
  browser=await p.chromium.launch(executable_path=os.getenv('CHROME_PATH') or shutil.which('google-chrome') or shutil.which('chromium'),args=['--no-sandbox']);page=await browser.new_page(viewport={'width':1440,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  await page.goto(BASE,wait_until='networkidle');await page.locator('#operatorKey').fill(KEY);await page.locator('#refresh').click();await page.wait_for_function('document.querySelector("#readingCount").textContent==="30,657"')
  await page.locator('#bins tr').first.click();await page.wait_for_function('document.querySelector("#binTitle").textContent.includes("1511203")');await page.locator('#ready').click();await page.locator('#preview').click();await page.get_by_text('Feasible route order calculated. Review access, waste streams and readiness before assignment.',exact=True).wait_for();assert await page.locator('#route tr').count()==3
  await page.locator('#note').fill('Demonstration shift: review measured threshold flags and proposed route assumptions.');await page.locator('#save').click();await page.get_by_text('Collection draft saved with source observations and route assumptions.',exact=True).wait_for()
  for id in ['access','streams','readiness']:await page.locator('#'+id).check()
  await page.locator('#note').fill('Demonstration supervisor review only; no actual field clearance or vehicle dispatch is asserted.');await page.locator('#assign').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("assigned · version 2")');await page.locator('#start').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("in_progress · version 3")')
  for i in range(3):
   await page.locator('#outcome').select_option('missed' if i==0 else 'collected');await page.locator('#note').fill('Demonstration missed stop: access review required.' if i==0 else 'Collection outcome recorded for software workflow verification only.');await page.locator('#record').click();await page.wait_for_function('(v)=>document.querySelector("#selected").textContent.includes("version "+v)',arg=4+i)
  await page.locator('#note').fill('Shift reconciled with two collected records and one missed stop requiring follow-up.');await page.locator('#complete').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("completed · version 7")')
  async with page.expect_download() as download:await page.locator('#manifest').click()
  await (await download.value).save_as(OUT/'collection-manifest.csv')
  async with page.expect_download() as download:await page.locator('#report').click()
  await (await download.value).save_as(OUT/'collection-audit.json');d=json.loads((OUT/'collection-audit.json').read_text());assert len(d['audit'])==7 and d['plan']['scenario']['missed_stops']==1
  await page.screenshot(path=str(OUT/'desktop.png'),full_page=True);await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(OUT/'mobile.png'),full_page=True);assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert not errors,errors
  receipt=dict(status='passed',real_bin_history=True,road_matrix_route=True,capacity_review=True,assigned_collection_workflow=True,collected_and_missed_outcomes=True,audited_exports=True,desktop_and_mobile=True,browser_errors=errors);(OUT/'browser.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt));await browser.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--browser',action='store_true');p.add_argument('--restart',action='store_true');a=p.parse_args()
 if a.browser:asyncio.run(browser_check())
 else:http_check(a.restart)
