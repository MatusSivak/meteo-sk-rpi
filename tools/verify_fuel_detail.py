"""Exercise all four price cards through Chromium, including dated weekly fuel charts."""
import datetime as dt
import os
from pathlib import Path
import sys
import time

from playwright.sync_api import sync_playwright
repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo))
from meteo_sk import constants as c, portal
from meteo_sk.services import markets, fuel
from meteo_sk.state import AppState

s=AppState()
today=dt.date.today()
s.fuel_data=[(today-dt.timedelta(days=i*7),1.534+i*.002,1.642+i*.001) for i in reversed(range(52))]
s.market_history={key:[markets.Quote(100+i,(today-dt.timedelta(days=i)).isoformat()) for i in reversed(range(20))]
                  for key in ("brent","gold")}
s.market_prices={"brent":markets.Quote(100,today.isoformat()),
                 "gold":markets.Quote(3000,dt.datetime.now(dt.timezone.utc).isoformat())}
fixture={'menu':{'pages':c.app_pages(c.DEFAULT_ORDER),'names':c.VIEW_NAMES,'place':s.place_name,
                 'favorites':c.DEFAULT_FAVORITES},'view':portal.overview(s,c.VIEW_FUEL,c.DEFAULT_ORDER)}
html=(repo/'meteo_sk/portal.html').read_text()
js=(repo/'meteo_sk/portal.js').read_text().rsplit('start();',1)[0]
BASE='https://dashboard.meteosk.invalid'
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE'),args=['--no-sandbox'])
    for w,h in ((390,844),(800,360)):
        page=browser.new_page(viewport={'width':w,'height':h},device_scale_factor=1,has_touch=True,is_mobile=True)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def route(r):
            if r.request.url==BASE+'/portal':r.fulfill(body=html,content_type='text/html')
            elif r.request.url==BASE+'/portal.js':r.fulfill(body=js,content_type='application/javascript')
            else:r.abort();errors.append(r.request.url)
        page.route('**/*',route);page.goto(BASE+'/portal')
        page.evaluate('f=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=18;data=f.view;tab=0;shell();paint()}',fixture)
        for key,label in (('petrol','Benzín 95'),('diesel','Nafta'),('brent','Ropa Brent'),('gold','Zlato')):
            page.locator(f'[data-market-focus="{key}"]').click()
            assert page.locator('.market-chart-head h2').inner_text()==label
            page.locator('[data-market-range="365"]').click()
            assert page.locator(f'[data-chart="market-{key}"]').count()==1
            if key in fuel.DETAILS:
                assert '52 údajov' in page.locator('.market-detail-stage').inner_text()
                assert '€/l' in page.locator('.market-chart-head').inner_text()
                page.locator('[data-market-range="30"]').click()
                assert '5 údajov' in page.locator('.market-detail-stage').inner_text()
                page.locator(f'[data-chart="market-{key}"]').click(position={'x':40,'y':40})
                assert '€/l' in page.locator('.chart-readout').inner_text()
                assert page.evaluate('()=>document.documentElement.scrollWidth<=innerWidth+2')
            page.locator('[data-market-back]').click()
        assert not errors,errors
        print(w,h,'all four detail cards, periods, cursor, back passed')
        page.close()
    browser.close()
