"""Optional real-browser regression: a persistent profile, HTTPS and two server
restarts; actual web camera entry and exit. Synthetic frames, no external data.
Requires playwright, CHROME_EXECUTABLE for an existing Chrome installation.
"""
import asyncio
import os
from pathlib import Path
import ssl
import sys
import tempfile
import time
from unittest.mock import patch
from aiohttp import web
from PIL import Image
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import _populate_demo_state
from meteo_sk import admin
from meteo_sk.config import load_config
from meteo_sk.state import AppState


async def test():
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / 'config.json'
        with patch('getpass.getpass', return_value='example-test-password'), patch('builtins.print'):
            admin.setup(path)
        state = AppState()
        _populate_demo_state(state)
        # Synthetic frames are intentionally known fresh for the UI test.
        state.demo = False
        for cam in (state.camera, state.printer_camera):
            cam.frame_img = Image.new('RGB',(800,480),'green')
            cam.last_frame_ts = time.monotonic()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(path.parent / '.meteo-admin/tls.pem')
        async def server(port=0):
            runner = web.AppRunner(admin.application(path,state,load_config(path).display))
            await runner.setup()
            site = web.TCPSite(runner,'127.0.0.1',port,ssl_context=ctx)
            await site.start()
            return runner, runner.addresses[0][1]
        runner, port = await server()
        url=f'https://127.0.0.1:{port}'
        async def browser(pw):
            return await pw.chromium.launch_persistent_context(str(Path(root)/'profile'),
                executable_path=os.getenv('CHROME_EXECUTABLE'), args=['--no-sandbox'],
                ignore_https_errors=True, viewport={'width':390,'height':844}, has_touch=True)
        async with async_playwright() as pw:
            br = await browser(pw)
            page = br.pages[0]
            await page.goto(url+'/portal#0')
            await page.locator('#password').fill('example-test-password')
            assert await page.locator('input[name=remember]').is_checked()
            await page.get_by_role('button',name='Prihlásiť sa').click()
            await page.wait_for_url('**/portal#0')
            await page.locator('.camera-stage').wait_for()
            cookies = await br.cookies()
            cookie = next(c for c in cookies if c['name']==admin.COOKIE)
            assert cookie['secure'] and cookie['httpOnly'] and cookie['expires'] > time.time()+89*86400
            await br.close()
            await runner.cleanup()
            runner,_ = await server(port)
            br=await browser(pw)
            page=br.pages[0]
            for i,cam in enumerate((state.camera,state.printer_camera)):
                cam.last_frame_ts=time.monotonic()
                await page.goto(url+f'/portal#{i}')
                await page.locator('.camera-stage').wait_for()
                assert '/portal#' in page.url
                assert not await page.locator('.camera-stage .freshness').count()
                await page.get_by_role('button',name='⛶ Celá plocha').click()
                stage = page.locator('.camera-full')
                await stage.wait_for()
                assert not await stage.locator('button').count()
                assert not await stage.locator('.freshness').count()
                box=await stage.bounding_box()
                assert abs(box['width']-390)<2 and abs(box['height']-844)<2, box
                await stage.click(position={'x':170,'y':60})
                assert not await page.locator('.camera-full').count()
                assert await page.get_by_role('button',name='⛶ Celá plocha').is_visible()
                cam.last_frame_ts-=40
                await page.reload()
                await page.locator('.camera-stage .freshness.warning').wait_for()
                await page.get_by_role('button',name='⛶ Celá plocha').click()
                assert not await page.locator('.camera-full button').count()
                await page.locator('.camera-full .camera-warning').wait_for()
                await page.keyboard.press('Escape')
                assert not await page.locator('.camera-full').count()
            await page.evaluate("async()=>{const r=await fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json','X-Meteo':'1'},body:'{}'});if(!r.ok)throw Error('logout failed')}")
            await br.close()
            await runner.cleanup()
            runner,_ = await server(port)
            br=await browser(pw)
            page=br.pages[0]
            await page.goto(url+'/portal#0')
            await page.locator('#password').wait_for()
            assert '/?portal=1' in page.url
            await br.close()
            await runner.cleanup()
    print('Browser profile + server restart persisted login; logout revoked; both camera views fullscreen/stale/tap/Escape passed.')

if __name__=='__main__':
    asyncio.run(test())
