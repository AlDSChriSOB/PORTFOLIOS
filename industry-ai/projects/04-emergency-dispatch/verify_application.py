import argparse,asyncio,json,os,shutil,time
from pathlib import Path
import httpx
from playwright.async_api import async_playwright
BASE=os.getenv('APP_URL','http://127.0.0.1:8004');KEY=os.getenv('APP_TOKEN','verification-key');OUT=Path(__file__).parent/'evidence';OUT.mkdir(exist_ok=True)
def http_check(restart=False):
    with httpx.Client(base_url=BASE,headers={'X-Operator-Key':KEY},timeout=90,trust_env=False) as c:
        for _ in range(60):
            try:
                if c.get('/health').status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(1)
        else:raise RuntimeError('Application unhealthy')
        assert httpx.get(BASE+'/api/overview',trust_env=False).status_code==401
        d=c.get('/api/overview').json();assert d['calls']==29373 and d['zones']==24
        assert c.post('/api/scenario',json={'day':'2025-12-01'}).status_code==422
        v=c.get('/api/validation').json();assert v['zone_hours']==8064
        if restart:
            plans=c.get('/api/plans').json();assert any(p['status']=='approved' for p in plans);p=next(p for p in plans if p['status']=='approved');assert c.get('/api/plans/'+p['id']+'/manifest.csv').status_code==200
        receipt=dict(status='passed',real_calls=d['calls'],auth=True,forecast_validation=v,persistence_after_restart=restart);(OUT/('restart.json' if restart else 'http.json')).write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt))
async def browser_check():
    async with async_playwright() as p:
        browser=await p.chromium.launch(executable_path=os.getenv('CHROME_PATH') or shutil.which('google-chrome') or shutil.which('chromium'),args=['--no-sandbox']);page=await browser.new_page(viewport={'width':1440,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        await page.goto(BASE,wait_until='networkidle');await page.locator('#operatorKey').fill(KEY);await page.locator('#refresh').click();await page.wait_for_function('document.querySelector("#calls").textContent==="29,373"')
        await page.locator('#calculate').click();await page.get_by_text('Scenario calculated. Review assumptions and zone allocations before saving.',exact=True).wait_for();assert await page.locator('#allocation tr').count()==24
        await page.locator('#check').click();await page.get_by_text('Forward-only demand check completed.',exact=True).wait_for()
        await page.locator('#note').fill('Compare roster capacity against observed workload. Service duration is an explicit planning assumption.');await page.locator('#save').click();await page.get_by_text('Draft saved with its forecast, assumptions and audit record.',exact=True).wait_for()
        await page.locator('#review').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("review · version 2")');await page.locator('#note').fill('Reviewed shift budget and assumptions. This historical demonstration is not a live dispatch plan.');await page.locator('#approve').click();await page.wait_for_function('document.querySelector("#selected").textContent.includes("approved · version 3")')
        async with page.expect_download() as download:await page.locator('#manifest').click()
        await (await download.value).save_as(OUT/'staffing-manifest.csv')
        async with page.expect_download() as download:await page.locator('#report').click()
        await (await download.value).save_as(OUT/'plan-audit.json');report=json.loads((OUT/'plan-audit.json').read_text());assert report['plan']['status']=='approved' and len(report['audit'])==3
        await page.screenshot(path=str(OUT/'desktop.png'),full_page=True);await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(OUT/'mobile.png'),full_page=True);assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert not errors,errors
        receipt=dict(status='passed',real_demand_dashboard=True,forecast_check=True,capacity_scenario=True,draft_review_approval=True,manifest_and_audit_download=True,desktop_and_mobile=True,browser_errors=errors);(OUT/'browser.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt));await browser.close()
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--browser',action='store_true');a.add_argument('--restart',action='store_true');args=a.parse_args()
    if args.browser:asyncio.run(browser_check())
    else:http_check(args.restart)
