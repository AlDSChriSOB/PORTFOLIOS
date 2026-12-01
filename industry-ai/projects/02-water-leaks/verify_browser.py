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
    server=subprocess.Popen(['python','-m','uvicorn','water_leaks.api:app','--host','127.0.0.1','--port','8010'],cwd=ROOT)
    try:
        for attempt in range(100):
            try:
                if httpx.get('http://127.0.0.1:8010/health',trust_env=False).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(.2)
        else:raise RuntimeError('API did not start')
        async with async_playwright() as playwright:
            browser=await playwright.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'])
            page=await browser.new_page(viewport={'width':1440,'height':1000})
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            await page.goto('http://127.0.0.1:8010/',wait_until='networkidle')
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
            receipt=dict(status='passed',desktop=[1440,1000],mobile=[390,844],
                         detector_switch=True,images_loaded=True,horizontal_overflow=False,browser_errors=errors)
            (ROOT/'results/browser.json').write_text(json.dumps(receipt,indent=2)+'\n')
            print(json.dumps(receipt,indent=2));await browser.close()
    finally:
        server.terminate();server.wait(timeout=10)

if __name__=='__main__':asyncio.run(run())
