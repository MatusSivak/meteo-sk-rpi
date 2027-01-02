"""Actual Chromium touch/portal integration using a real local game session."""
from datetime import date
import os
from pathlib import Path
import sys
from aiohttp import web
from playwright.sync_api import sync_playwright
repo=Path(__file__).resolve().parents[1];sys.path.insert(0,str(repo))
from meteo_sk import constants as c,portal
from meteo_sk.services.nonogram import Session
from meteo_sk.state import AppState
html=(repo/"meteo_sk/portal.html").read_text();js=(repo/"meteo_sk/portal.js").read_text().rsplit("start();",1)[0]
BASE="https://dashboard.meteosk.invalid"
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_EXECUTABLE"),args=["--no-sandbox"])
    for w,h,kiosk in ((390,844,False),(800,360,False),(480,320,True),(720,320,True),(960,432,True)):
        s=AppState();s.nonogram=Session(lambda:date(2027,1,6));s.nonogram.ensure_today()
        fixture={"menu":{"pages":c.app_pages(c.DEFAULT_ORDER),"names":c.VIEW_NAMES,"place":s.place_name,"favorites":c.DEFAULT_FAVORITES},"view":portal.overview(s,c.VIEW_NONOGRAM,c.DEFAULT_ORDER)}
        page=browser.new_page(viewport={"width":w,"height":h},device_scale_factor=1,has_touch=True,is_mobile=True)
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        def route(r):
            if r.request.url==BASE+"/portal":r.fulfill(body=html,content_type="text/html")
            elif r.request.url==BASE+"/portal.js":r.fulfill(body=js,content_type="application/javascript")
            elif r.request.url==BASE+f"/api/portal/{c.VIEW_NONOGRAM}":
                try:
                    if r.request.method=="POST":portal.command(s,c.VIEW_NONOGRAM,r.request.post_data_json);r.fulfill(json={})
                    else:r.fulfill(json=portal.overview(s,c.VIEW_NONOGRAM,c.DEFAULT_ORDER))
                except web.HTTPException as e:r.fulfill(status=e.status,json={})
            else:r.abort();errors.append(r.request.url)
        page.route("**/*",route)
        if kiosk:page.add_init_script('window.MeteoNative={displayMode:()=>true,standaloneMode:()=>false,rememberView:()=>{},post:(seq,url,body)=>{fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Meteo":"1"},body}).then(async r=>window.meteoNativeResponse(seq,r.status,await r.text()))}}')
        page.goto(BASE+"/portal")
        page.evaluate("([f,v])=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=v;data=f.view;tab=0;shell();paint()}",[fixture,c.VIEW_NONOGRAM])
        assert page.locator(".nono-cell").count()==25
        if kiosk:assert page.evaluate("!exceeds(content) && displayPages.length===0"),(w,h)
        def click(selector):
            rev=s.nonogram.rev;page.locator(selector).click()
            page.wait_for_function("rev=>data.nonogram.revision!==rev && !nonoBusy",arg=rev)
        click('[data-nono=mode][data-value="2"]')
        empty=next(i for i in range(25) if not s.nonogram.puzzle>>i&1)
        click(f'[data-nono=cell][data-value="{empty}"]')
        assert s.nonogram.cells[empty]==2
        click('[data-nono=mode][data-value="1"]')
        for i in range(25):
            if s.nonogram.puzzle>>i&1:
                click(f'[data-nono=cell][data-value="{i}"]')
                if s.nonogram.mask.bit_count()==5 and w==480:page.screenshot(path="/tmp/nonogram-portal-preview.png")
        assert s.nonogram.done and "Vyriešené" in page.locator(".nono-panel .chess-message").inner_text()
        click('[data-nono=undo]');assert not s.nonogram.done
        click('[data-nono=reset]');assert not any(s.nonogram.cells)
        assert not errors,errors
        print(w,h,"kiosk",kiosk,"full solution, modes, undo, reset, no overflow passed");page.close()
    browser.close()
