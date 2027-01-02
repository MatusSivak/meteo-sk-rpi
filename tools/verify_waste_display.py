"""Optional Playwright test: regular yard hours and all collections fit on one screen."""
import sys, pathlib, os
root=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from PIL import Image
from playwright.sync_api import sync_playwright
from meteo_sk import constants as c, portal
from meteo_sk.services.waste import rebuild_waste_offline
from meteo_sk.state import AppState
from meteo_sk.ui.views.waste_view import render_waste
s=AppState();rebuild_waste_offline(s)
print('events',len(s.waste.events))
f={"menu":{"pages":c.app_pages(c.DEFAULT_ORDER),"names":c.VIEW_NAMES,"place":s.place_name,"favorites":c.DEFAULT_FAVORITES},"data":portal.overview(s,7,c.DEFAULT_ORDER)}
canvas=Image.new('RGBA',(480,320));render_waste(canvas,s,[])
html=(root/'meteo_sk/portal.html').read_text();js=(root/'meteo_sk/portal.js').read_text().rsplit('start();',1)[0]
with sync_playwright() as pw:
    br=pw.chromium.launch(executable_path=os.environ.get('CHROME_EXECUTABLE'),args=['--no-sandbox'])
    for w,h in [(390,844),(480,320),(800,360),(720,320),(960,432)]:
        for display in (False,True):
            if w<h and display:continue
            p=br.new_page(viewport={'width':w,'height':h},device_scale_factor=1,has_touch=True,is_mobile=True)
            errs=[];p.on('pageerror',lambda e:errs.append(str(e)))
            p.route('https://dashboard.meteosk.invalid/**',lambda r:r.fulfill(body=js,content_type='application/javascript') if r.request.url.endswith('/portal.js') else r.fulfill(body=html,content_type='text/html'))
            if display:p.add_init_script('window.MeteoNative={displayMode:()=>true,standaloneMode:()=>false,rememberView:()=>{}}')
            p.goto('https://dashboard.meteosk.invalid/portal')
            p.evaluate('f=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=7;tab=0;data=f.data;shell();paint()}',f)
            info=p.evaluate('()=>{const r=document.querySelector(".waste-board").getBoundingClientRect();const footer=document.querySelector("footer").getBoundingClientRect();const main=document.querySelector("main").getBoundingClientRect();return {waste:[r.x,r.y,r.width,r.height,r.bottom], footer:[footer.x,footer.y,footer.width,footer.height],main:[main.x,main.y,main.width,main.height],entries:document.querySelectorAll(".waste-entry").length,scroll:document.body.scrollHeight,pages:displayPages.length||1,exceeds:exceeds(content)}}')
            print((w,h,display),info,errs)
            assert info['entries']==len(s.waste.events) and not errs
            assert info['pages']==1
            # Waste content must stay above the browser footer, or within
            # native/kiosk main content, on the same initial page.
            assert info['waste'][-1] <= (h if display else info['footer'][1])+1
            assert p.locator('.waste-yard').count()==1
            assert p.locator('.waste-yard a').get_attribute('href')==f['data']['yard']['source']
            p.close()
    br.close()
