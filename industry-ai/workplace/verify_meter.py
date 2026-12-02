"""Actual HTTP and browser verification of the meter operations application."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import time
import httpx
from playwright.async_api import async_playwright

BASE=os.getenv('APP_URL','http://127.0.0.1:8003')
ROOT=Path(os.getenv('TEST_PROJECT_ROOT',str(Path(__file__).resolve().parents[1]/'projects/03-meter-loss')))
OUT=ROOT/'evidence';OUT.mkdir(exist_ok=True)
KEY=os.getenv('APP_TOKEN','verification-key')

def client():return httpx.Client(base_url=BASE,headers={'X-Operator-Key':KEY},trust_env=False,timeout=60)
def http_check(after_restart=False):
    with client() as c:
        for i in range(60):
            try:
                if c.get('/health').status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(1)
        else:raise RuntimeError('Service did not become healthy')
        assert httpx.get(BASE+'/api/overview',trust_env=False).status_code==401
        if not after_restart:
            r=c.post('/api/demo',json={'actor':'verification-operator'});r.raise_for_status()
            assert c.post('/api/demo',json={'actor':'verification-operator'}).json()['duplicate_import'] is True
        summary=c.get('/api/overview');summary.raise_for_status();d=summary.json()
        assert d['readings']==31872 and d['meters']==12
        assert len(c.get('/api/meters/MAC000002').json()['daily'])==59
        assert c.post('/api/imports',json={'csv_text':'wrong','source':'bad file','actor':'operator'}).status_code==422
        if after_restart:
            orders=c.get('/api/workorders').json();assert any(o['status']=='completed' and o['outcome']=='data_issue' for o in orders)
        result=dict(status='passed',http_authentication=True,real_readings=d['readings'],meters=d['meters'],idempotent_import=True,persistence_after_restart=after_restart)
        (OUT/('restart.json' if after_restart else 'http.json')).write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))

async def browser_check():
    async with async_playwright() as p:
        executable=os.getenv('CHROME_PATH') or shutil.which('google-chrome') or shutil.which('chromium')
        browser=await p.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'])
        page=await browser.new_page(viewport={'width':1440,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        await page.goto(BASE,wait_until='networkidle');await page.locator('#operatorKey').fill(KEY);await page.locator('#refresh').click()
        await page.wait_for_function('document.querySelector("#meterCount").textContent==="12"')
        await page.locator('#meters tr').first.click();await page.locator('#meterDetail').wait_for()
        await page.locator('#newOwner').fill('inspection-team');await page.locator('#reason').fill('Check incomplete source extract coverage before inferring any meter issue.')
        await page.locator('#create').click();await page.get_by_text('Inspection created and recorded in the audit log.',exact=True).wait_for()
        await page.locator('#status').select_option('in_progress');await page.locator('#decision').fill('Reviewing import receipt and source history.');await page.locator('#save').click()
        await page.get_by_text('Inspection updated; decision history preserved.',exact=True).wait_for()
        await page.locator('#status').select_option('completed');await page.locator('#outcome').select_option('data_issue');await page.locator('#decision').fill('Historical sample ends at a publisher partition boundary; request complete source coverage. No physical meter fault is asserted.');await page.locator('#save').click()
        await page.wait_for_function('document.querySelector("#orderTitle").textContent.includes("completed")')
        assert 'partition boundary' in await page.locator('#audit').inner_text()
        await page.locator('#capacity').fill('2');await page.locator('#ruleNote').fill('Two inspection slots available for the shift.');await page.locator('#saveRules').click()
        await page.get_by_text('Review policy updated with an audit record.',exact=True).wait_for()
        async with page.expect_download() as download:
            await page.locator('#exportOrders').click()
        d=await download.value;await d.save_as(OUT/'inspection-orders.csv')
        async with page.expect_download() as download:
            await page.locator('#exportAudit').click()
        d=await download.value;await d.save_as(OUT/'inspection-audit.json')
        exported=json.loads((OUT/'inspection-audit.json').read_text());assert exported['workorders'][0]['outcome']=='data_issue'
        await page.screenshot(path=str(OUT/'desktop.png'),full_page=True)
        await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(OUT/'mobile.png'),full_page=True)
        assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        assert not errors,errors
        receipt=dict(status='passed',real_meter_drilldown=True,assigned_to_completed_workflow=True,audit_export=True,rule_changes=True,desktop_and_mobile=True,browser_errors=errors)
        (OUT/'browser.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps(receipt));await browser.close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--browser',action='store_true');p.add_argument('--restart',action='store_true');a=p.parse_args()
    if a.browser:asyncio.run(browser_check())
    else:http_check(a.restart)
