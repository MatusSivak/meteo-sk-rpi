"""Optional real mobile-layout browser regression. Camera writes simulated only."""
import asyncio
import os
from pathlib import Path
import ssl
import sys
import tempfile
from unittest.mock import patch
from aiohttp import web
from playwright.async_api import async_playwright,expect
repo=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(repo),str(repo/'tests')]
from meteo_sk import admin
from meteo_sk.state import AppState
from meteo_sk.config import load_config
from meteo_sk.services.hikvision_nas import NasClient
from test_hikvision_nas import FakeCamera,LegacyCamera,OLD,NEW,ITEM,NAS

async def test(legacy=False):
    with tempfile.TemporaryDirectory() as root:
        path=Path(root)/'config.json'
        with patch('getpass.getpass',return_value='example-admin-password'),patch('builtins.print'):
            admin.setup(path)
        admin.merge(path,{'camera.ip':'192.168.50.123','camera.user':'admin','camera.password':'saved-camera-secret'})
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(path.parent/'.meteo-admin/tls.pem')
        fake=LegacyCamera() if legacy else FakeCamera()
        with patch.object(NasClient,'_exchange',lambda client,*a:fake.exchange(client,*a)):
            runner=web.AppRunner(admin.application(path,AppState(),load_config(path).display));await runner.setup()
            site=web.TCPSite(runner,'127.0.0.1',0,ssl_context=ctx);await site.start()
            url=f'https://127.0.0.1:{runner.addresses[0][1]}'
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),args=['--no-sandbox'])
                page=await browser.new_page(viewport={'width':390,'height':844},has_touch=True,ignore_https_errors=True)
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                await page.goto(url+'/#nas')
                await page.locator('#password').fill('example-admin-password')
                await page.get_by_role('button',name='Prihlásiť sa').click()
                await page.wait_for_url('**/#nas')
                await page.locator('#nas').wait_for()
                assert await page.locator('#nasSaved').is_checked()
                assert await page.locator('#nasCameraIP').input_value()=='192.168.50.123'
                assert 'saved-camera-secret' not in await page.content()
                await page.locator('#nasNewIP').fill(NEW)
                await page.locator('#nasPreview').click()
                await page.locator('#nasConfirm').wait_for()
                outcome=await page.locator('#nasResult').inner_text()
                assert OLD+' → '+NEW in outcome and 'SMB/CIFS' in outcome and '/example-share' in outcome
                assert ('Starší režim kamery' in outcome)==legacy
                assert all(c[0]=='GET' for c in fake.calls)
                await page.locator('#nasApply').click() # missing SMB password must not write
                assert all(c[0]=='GET' for c in fake.calls)
                await page.locator('#nasSharePassword').fill('example-share-password')
                await page.locator('#nasApply').click()
                await expect(page.locator("#nasResult")).to_contain_text("IP uložená a overená")
                assert len([c for c in fake.calls if c[0]=='PUT'])==1
                assert next(c[1] for c in fake.calls if c[0]=='PUT')==(NAS if legacy else ITEM)
                assert await page.locator('#nasSharePassword').input_value()==''
                assert 'example-share-password' not in await page.content()
                assert not errors,errors
                await browser.close()
            await runner.cleanup()
    print(('Legacy list' if legacy else 'Individual')+' mode: HTTPS direct NAS login, mobile preview, missing-password guard, explicit confirm, exactly one simulated PUT passed.')

if __name__=='__main__':
    asyncio.run(test())
    asyncio.run(test(legacy=True))
