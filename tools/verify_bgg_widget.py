"""Verify live-source links and cover-first stored ranking in normal and display portal."""
import io
import os
import pathlib
import sys
from collections import Counter
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
root=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from meteo_sk import constants as c, portal
from meteo_sk.services import boardgames as b
from meteo_sk.state import AppState

s=AppState()
for tab,n in [(0,50),(1,25)]:
    games=[b.Game(1000+i+tab*100,'Ukážka hry '+str(i+1),2026,rating=7.8,players='2–4',duration='30 min',description='Opis ukážkovej hry.',detailed=True) for i in range(n)]
    b.apply_import(s,tab,games,1798896000)
for i in s.bgg_lists[0]+s.bgg_lists[1]:s.bgg_covers[i]=Image.new('RGB',(90,130),'#745135')
fixture={'menu':{'pages':c.app_pages(c.DEFAULT_ORDER),'names':c.VIEW_NAMES,'place':s.place_name,'favorites':c.DEFAULT_FAVORITES},'view':portal.overview(s,c.VIEW_BGG,c.DEFAULT_ORDER)}
img=Image.new('RGB',(90,130),'#745135');ImageDraw.Draw(img).text((7,40),'DEMO',fill='white');buf=io.BytesIO();img.save(buf,'PNG');png=buf.getvalue()
html=(root/'meteo_sk/portal.html').read_text();js=(root/'meteo_sk/portal.js').read_text().rsplit('start();',1)[0]
BASE='https://dashboard.meteosk.invalid'
with sync_playwright() as pw:
    br=pw.chromium.launch(executable_path=os.environ.get('CHROME_EXECUTABLE'),args=['--no-sandbox'])
    for w,h,display in [(390,844,False),(800,360,False),(480,320,True),(720,320,True),(800,360,True),(960,432,True)]:
        pg=br.new_page(viewport={'width':w,'height':h},device_scale_factor=1,has_touch=True,is_mobile=True)
        errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
        def route(r):
            u=r.request.url
            if u==BASE+'/portal':r.fulfill(body=html,content_type='text/html')
            elif u==BASE+'/portal.js':r.fulfill(body=js,content_type='application/javascript')
            elif u.startswith(BASE+'/api/portal/25/image?'):r.fulfill(body=png,content_type='image/png')
            else:errs.append('Unexpected '+u);r.abort()
        pg.route('**/*',route)
        pg.add_init_script('window.MeteoNative={displayMode:()=>'+str(display).lower()+',standaloneMode:()=>true,rememberView:()=>{}}')
        pg.goto(BASE+'/portal')
        pg.evaluate('f=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=25;data=f.view;}',fixture)
        for tab,n,source in [(0,50,b.HOT_URL),(1,25,b.BEST_URL)]:
            pg.evaluate('t=>{tab=t;bggFocus=null;displayPageKey="";shell();paint()}',tab)
            assert pg.locator('.bgg-chart-header').text_content().find('Uložený rebríček')!=-1
            assert pg.locator('.bgg-chart-header a').get_attribute('href')==source
            seen=[]
            for i in range(pg.evaluate('displayPages.length||1')):
                pg.evaluate('i=>{if(displayPages.length)displayPage=mountPage(content,displayPages,i,"display-pager")}',i)
                if display:assert not pg.evaluate('exceeds(content)')
                seen+=pg.locator('[data-game]').evaluate_all('(nodes)=>nodes.map(x=>+x.dataset.game)')
            assert seen==s.bgg_lists[tab],(w,h,tab,seen)
            # Exact game detail identity and direct BGG page retained.
            pg.evaluate('()=>{bggFocus=data.boardgames[tab][0].id;paint()}')
            detail=pg.evaluate('()=>render(data).value')
            assert 'https://boardgamegeek.com/thing/'+str(s.bgg_lists[tab][0]) in detail
        pg.evaluate('()=>{tab=1;bggFocus=null;data.boardgames[1]=[];data.bgg.best_at=0;displayPageKey="";shell();paint()}')
        html_unavailable=pg.evaluate('()=>render(data).value')
        assert 'Automatický rebríček nie je dostupný' in html_unavailable and b.BEST_URL in html_unavailable
        assert not errs,errs
        print(w,h,display,'both exact source charts and all ranking rows passed')
        pg.close()
    br.close()
