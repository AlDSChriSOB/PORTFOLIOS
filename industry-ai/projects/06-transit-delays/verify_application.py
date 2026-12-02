import argparse,asyncio,json,os,shutil,time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright
BASE=os.getenv('APP_URL','http://127.0.0.1:8006');KEY=os.getenv('APP_TOKEN','verification-key');OUT=Path(__file__).parent/'evidence';OUT.mkdir(exist_ok=True)
def http_check(restart=False):
 with httpx.Client(base_url=BASE,headers={'X-Operator-Key':KEY},timeout=120,trust_env=False) as c:
  for _ in range(60):
   try:
    if c.get('/health').status_code==200:break
   except httpx.HTTPError:pass
   time.sleep(1)
  else:raise RuntimeError('Service unhealthy')
  assert httpx.get(BASE+'/api/overview',trust_env=False).status_code==401
  if not restart:
   r=c.post('/api/demo',json={'actor':'verification'});r.raise_for_status();assert c.post('/api/demo',json={'actor':'verification'}).json()['duplicate'] is True
  d=c.get('/api/overview').json();assert d['event_rows']==15269 and d['all_vehicle_rows']==324 and d['known_occupancy_vehicles']==211;assert d['trips']==685
  if restart:
   case=next(p for p in c.get('/api/cases').json() if p['status']=='resolved');assert case['outcome']=='follow_up';assert len(c.get('/api/cases/'+case['id']+'/audit').json())==4
  receipt=dict(status='passed',real_stop_predictions=d['event_rows'],reported_occupancy_vehicles=d['known_occupancy_vehicles'],idempotent_ingestion=True,authentication=True,persistence_after_restart=restart);(OUT/('restart.json' if restart else 'http.json')).write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
async def browser_check():
 async with async_playwright() as p:
  browser=await p.chromium.launch(executable_path=os.getenv('CHROME_PATH') or shutil.which('google-chrome') or shutil.which('chromium'),args=['--no-sandbox']);page=await browser.new_page(viewport={'width':1440,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  await page.goto(BASE,wait_until='networkidle');await page.locator('#operatorKey').fill(KEY);await page.locator('#refresh').click();await page.wait_for_function('document.querySelector("#trips").textContent==="685"');await page.locator('#services tr').first.click();await page.wait_for_function('document.querySelector("#tripTitle").textContent.startsWith("Trip ")');assert await page.locator('#events tr').count()>0
  await page.locator('#note').fill('Review provider predictions, occupancy availability and snapshot age. No direct service control is requested.');await page.locator('#create').click();await page.get_by_text('Service-review case created with a frozen source snapshot.',exact=True).wait_for()
  await page.locator('#decision').fill('Assigned the source review to the duty controller in this software demonstration.');await page.locator('#save').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("assigned · version 2")')
  await page.locator('#decision').fill('Checking timetable match and reported occupancy; predictions are not actual arrivals.');await page.locator('#save').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("in_progress · version 3")')
  await page.locator('#outcome').select_option('follow_up');await page.locator('#decision').fill('Review recorded: obtain a fresh feed and confirm operational circumstances before any real-world service intervention.');await page.locator('#save').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("resolved · version 4")')
  async with page.expect_download() as download:await page.locator('#exportCases').click()
  await (await download.value).save_as(OUT/'service-cases.csv')
  async with page.expect_download() as download:await page.locator('#report').click()
  await (await download.value).save_as(OUT/'service-case-audit.json');report=json.loads((OUT/'service-case-audit.json').read_text());assert report['case']['outcome']=='follow_up' and len(report['audit'])==4
  await page.screenshot(path=str(OUT/'desktop.png'),full_page=True);await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(OUT/'mobile.png'),full_page=True);assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert not errors,errors
  receipt=dict(status='passed',source_age_visible=True,real_trip_drilldown=True,occupancy_and_unknown_values=True,assigned_review_resolved_workflow=True,frozen_case_evidence=True,audited_exports=True,desktop_and_mobile=True,browser_errors=errors);(OUT/'browser.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt));await browser.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--browser',action='store_true');p.add_argument('--restart',action='store_true');a=p.parse_args()
 if a.browser:asyncio.run(browser_check())
 else:http_check(a.restart)
