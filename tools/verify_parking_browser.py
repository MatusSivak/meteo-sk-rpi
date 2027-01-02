"""Actual responsive Chromium + native/shared session parking control regression."""
import datetime as dt
import os
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo))
from meteo_sk import constants as c, portal
from meteo_sk.services import parking as pk
from meteo_sk.state import AppState

html=(repo/"meteo_sk/portal.html").read_text()
js=(repo/"meteo_sk/portal.js").read_text().rsplit("start();",1)[0]
BASE="https://dashboard.meteosk.invalid"
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_EXECUTABLE"),args=["--no-sandbox"])
    for w,h,display in [(390,844,False),(800,360,False),(480,320,True),(720,320,True),(800,360,True),(960,432,True)]:
        s=AppState();s.parking=pk.Session(lambda:dt.date(2027,1,4));s.parking.ensure_today()
        menu={"pages":c.app_pages(c.DEFAULT_ORDER),"names":c.VIEW_NAMES,"place":s.place_name,"favorites":c.DEFAULT_FAVORITES}
        page=browser.new_page(viewport={"width":w,"height":h},device_scale_factor=1,has_touch=True,is_mobile=True)
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        def route(r):
            u=r.request.url
            if u==BASE+"/portal":r.fulfill(body=html,content_type="text/html")
            elif u==BASE+"/portal.js":r.fulfill(body=js,content_type="application/javascript")
            elif u.startswith(BASE+"/api/portal/32"):
                if r.request.method=="POST":
                    portal.command(s,c.VIEW_PARKING,r.request.post_data_json)
                    r.fulfill(json={})
                else:r.fulfill(json=portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER))
            else:r.abort();errors.append("unexpected "+u)
        page.route("**/*",route)
        if display:page.add_init_script('window.MeteoNative={displayMode:()=>true,standaloneMode:()=>false,rememberView:()=>{},post:(seq,url,body)=>fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body}).then(async r=>window.meteoNativeResponse(seq,r.status,await r.text()))}')
        page.goto(BASE+"/portal")
        page.evaluate("f=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=32;data=f.view;tab=0;shell();paint()}",{"menu":menu,"view":portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER)})
        assert page.locator(".park-cell").count()==36
        if display:
            assert page.evaluate("()=>!exceeds(content) && displayPages.length<=1")
        assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+2")
        if w==480:page.screenshot(path="/tmp/parking-web-kiosk.png")
        for i,dest in pk.solve(s.parking.specs,s.parking.positions):
            cell=pk.cells(s.parking.specs[i],s.parking.positions[i])[0]
            prev=s.parking.rev
            page.locator(f'[data-park="cell"][data-value="{cell}"]').click()
            page.wait_for_function("old=>data.parking.revision!==old",arg=prev)
            target=next(cell for cell,offset in s.parking.targets().items() if offset==dest)
            prev=s.parking.rev
            page.locator(f'[data-park="cell"][data-value="{target}"]').click()
            page.wait_for_function("old=>data.parking.revision!==old",arg=prev)
        assert s.parking.done
        assert page.locator(".park-score").inner_text()==str(s.parking.optimal)+" ťahov"
        page.locator('[data-park="undo"]').click()
        page.wait_for_function("()=>!data.parking.done")
        page.locator('[data-park="reset"]').click()
        page.wait_for_function("()=>data.parking.moves===0")
        assert not errors,errors
        print(w,h,display,"complete daily puzzle, undo, reset, no overflow passed",flush=True)
        page.close()
    browser.close()
