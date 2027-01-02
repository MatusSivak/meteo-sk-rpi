"""Chromium touch/portal integration, with real Python session and no remote calls."""
from datetime import date
import os
from pathlib import Path
import sys
from aiohttp import web
from playwright.sync_api import sync_playwright
repo=Path(__file__).resolve().parents[1];sys.path.insert(0,str(repo))
from meteo_sk import constants as c, portal
from meteo_sk.services.hashi import Session
from meteo_sk.state import AppState
from meteo_sk.config import DisplayConfig
from meteo_sk.ui.renderer import UIController
from tools.generate_hashi import solve

html=(repo/'meteo_sk/portal.html').read_text();js=(repo/'meteo_sk/portal.js').read_text().rsplit('start();',1)[0]
BASE='https://dashboard.meteosk.invalid'
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),args=['--no-sandbox'])
    for w,h,kiosk in ((480,320,True),(720,320,True),(960,432,True)) if os.getenv('HASHI_KIOSK_ONLY') else ((390,844,False),(800,360,False),(480,320,True),(720,320,True),(960,432,True)):
        state=AppState();state.hashi=Session(lambda:date(2027,1,6));state.hashi.ensure_today()
        fixture={'menu':{'pages':c.app_pages(c.DEFAULT_ORDER),'names':c.VIEW_NAMES,'place':state.place_name,'favorites':c.DEFAULT_FAVORITES},'view':portal.overview(state,c.VIEW_HASHI,c.DEFAULT_ORDER)}
        page=browser.new_page(viewport={'width':w,'height':h},device_scale_factor=1,has_touch=True,is_mobile=True)
        errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
        def route(r):
            if r.request.url==BASE+'/portal':r.fulfill(body=html,content_type='text/html')
            elif r.request.url==BASE+'/portal.js':r.fulfill(body=js,content_type='application/javascript')
            elif r.request.url==BASE+f'/api/portal/{c.VIEW_HASHI}':
                try:
                    if r.request.method=='POST':portal.command(state,c.VIEW_HASHI,r.request.post_data_json);r.fulfill(json={})
                    else:r.fulfill(json=portal.overview(state,c.VIEW_HASHI,c.DEFAULT_ORDER))
                except web.HTTPException as e:r.fulfill(status=e.status,json={})
            else:r.abort();errors.append(r.request.url)
        page.route('**/*',route)
        if kiosk:page.add_init_script('window.MeteoNative={displayMode:()=>true,standaloneMode:()=>false,rememberView:()=>{},post:(seq,url,body)=>{fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Meteo":"1"},body}).then(async r=>window.meteoNativeResponse(seq,r.status,await r.text()))}}')
        page.goto(BASE+'/portal');page.evaluate('([f,v])=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=v;data=f.view;tab=0;shell();paint()}',[fixture,c.VIEW_HASHI])
        assert page.locator('.hashi-island').count()==len(state.hashi.nodes)
        if kiosk:
            assert page.evaluate('!exceeds(content) && displayPages.length===0'),(w,h,page.evaluate('()=>[content.clientHeight,content.scrollHeight]'))
        wanted=solve(state.hashi.nodes,1)[0]
        # Play actual taps, waiting for the authoritative Python revision to repaint.
        for (a,b),count in zip(state.hashi.edges,wanted):
            for i in range(count):
                for cell in (a,b):
                    rev=state.hashi.rev
                    page.locator(f'[data-hashi=island][data-value="{cell}"]').click()
                    page.wait_for_function('rev=>data.hashi.revision!==rev && !hashiBusy',arg=rev)
                if sum(state.hashi.values)==5 and w==480:
                    page.screenshot(path='/tmp/hashi-portal-preview.png')
        assert state.hashi.done and 'Vyriešené' in page.locator('.hashi-message').inner_text()
        page.locator('[data-hashi=undo]').click();page.wait_for_function('()=>!data.hashi.done&&!hashiBusy')
        assert not state.hashi.done
        page.locator('[data-hashi=reset]').click();page.wait_for_function('()=>data.hashi.moves===0&&!hashiBusy')
        assert not errors,errors
        print(w,h,'kiosk',kiosk,'full solution, undo, reset, no overflow passed');page.close()
    browser.close()
