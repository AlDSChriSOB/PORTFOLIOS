"""Exercise rendered dashboard controls on desktop/mobile against actual HTTP."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import httpx
from playwright.async_api import async_playwright
from water_leaks.data import ROOT

async def run():
    executable=os.getenv('CHROME_PATH') or shutil.which('google-chrome') or shutil.which('chromium')
    if not executable: raise RuntimeError('A working Chromium/Chrome executable is required')
    base=os.getenv('API_URL','http://127.0.0.1:8000')
    server=None
    try:
        httpx.get(base+'/health',timeout=2,trust_env=False).raise_for_status()
    except httpx.HTTPError:
        base='http://127.0.0.1:8010'
        server=subprocess.Popen(['python','-m','uvicorn','water_leaks.api:app','--host','127.0.0.1','--port','8010'],cwd=ROOT)
    try:
        for attempt in range(100):
            try:
                if httpx.get(base+'/health',trust_env=False).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(.2)
        else:raise RuntimeError('API did not start')
        async with async_playwright() as playwright:
            browser=await playwright.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'])
            page=await browser.new_page(viewport={'width':1440,'height':1000})
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            await page.goto(base+'/',wait_until='networkidle')
            assert await page.locator('#recall').inner_text()=='94.7%'
            assert await page.locator('#false').inner_text()=='229'
            await page.select_option('#detector','seasonal_median')
            assert await page.locator('#rows tr').count()==272
            await page.select_option('#detector','lstm_autoencoder')
            assert await page.locator('#rows tr').count()==247
            assert await page.locator('img').evaluate_all('(images)=>images.every(i=>i.complete && i.naturalWidth>0)')
            await page.screenshot(path=str(ROOT/'results/dashboard-desktop.png'),full_page=True)
            await page.set_viewport_size({'width':390,'height':844})
            await page.screenshot(path=str(ROOT/'results/dashboard-mobile.png'),full_page=True)
            assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            assert not errors,errors
            receipt=dict(status='project_dashboard_passed',desktop=[1440,1000],mobile=[390,844],
                         detector_switch=True,images_loaded=True,horizontal_overflow=False,browser_errors=errors)
            (ROOT/'results/browser.json').write_text(json.dumps(receipt,indent=2)+'\n')
            print(json.dumps(receipt,indent=2))
            await page.set_viewport_size({'width':1440,'height':1000})
            await page.goto(base+'/operations',wait_until='networkidle')
            if os.getenv('OPERATOR_TOKEN'):
                await page.locator('#key').fill(os.environ['OPERATOR_TOKEN'])
            await page.locator('#loadDemo').click()
            await page.wait_for_function('document.querySelectorAll("#incidentRows tr").length===153')
            rows=page.locator('#incidentRows tr')
            chosen=rows.filter(has=page.get_by_text('new',exact=True)).first
            await chosen.click()
            await page.locator('#nextStatus').select_option('acknowledged')
            await page.locator('#note').fill('Browser verification: reviewed candidate; no physical leak confirmation.')
            await page.locator('#save').click()
            await page.get_by_text('Decision saved with an audit record.',exact=True).wait_for()
            assert 'acknowledged' in await page.locator('#description').inner_text()
            assert 'Browser verification' in await page.locator('#audit').inner_text()
            async with page.expect_download() as download_info:
                await page.locator('#export').click()
            downloaded=await download_info.value
            export_path=ROOT/'results/operations-export.json'
            await downloaded.save_as(export_path)
            exported=json.loads(export_path.read_text())
            assert len(exported['incidents'])==153
            await page.locator('#example').click()
            await page.wait_for_function('document.querySelector("#reading").value.length>100')
            await page.locator('#ingest').click()
            await page.get_by_text('Reading accepted. No confirmed leak is inferred.',exact=True).wait_for()
            assert 'warming_up' in await page.locator('#ingestResult').inner_text()
            await page.screenshot(path=str(ROOT/'results/operations-desktop.png'),full_page=True)
            await page.set_viewport_size({'width':390,'height':844})
            await page.screenshot(path=str(ROOT/'results/operations-mobile.png'),full_page=True)
            assert await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            assert not errors,errors
            receipt['operations_lifecycle_export_and_ingestion']=True
            grafana=os.getenv('GRAFANA_URL','http://127.0.0.1:3000')
            login=await page.request.post(grafana+'/login',data={'user':'admin','password':os.environ['GRAFANA_ADMIN_PASSWORD']})
            assert login.ok,await login.text()
            await page.set_viewport_size({'width':1440,'height':1100})
            await page.goto(grafana+'/d/water-leaks',wait_until='domcontentloaded')
            await page.get_by_text('Spatial triage — local network X/Y in metres, not latitude/longitude',exact=True).wait_for(timeout=60000)
            try:
                # uPlot renders one canvas per chart in this Grafana version.
                await page.wait_for_function('document.querySelectorAll("canvas").length >= 2',timeout=60000)
            finally:
                await page.screenshot(path=str(ROOT/'results/grafana-desktop.png'),full_page=True)
                diagnostic={'canvas_count':await page.locator('canvas').count(),'text':await page.locator('body').inner_text(),'page_errors':errors}
                (ROOT/'results/grafana-diagnostic.json').write_text(json.dumps(diagnostic,indent=2)+'\n')
            body=await page.locator('body').inner_text()
            assert 'No data' not in body and 'An unexpected error happened' not in body and '\nErr\n' not in body,body[-3000:]
            receipt['status']='passed'
            receipt['grafana_login_and_charts']=True
            (ROOT/'results/browser.json').write_text(json.dumps(receipt,indent=2)+'\n')
            await browser.close()
    finally:
        if server is not None:
            server.terminate();server.wait(timeout=10)

if __name__=='__main__':asyncio.run(run())
