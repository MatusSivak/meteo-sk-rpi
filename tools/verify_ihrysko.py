"""Browser checks for the RPi replacement: no BGG UI and all exact product links."""
import io
import os
import pathlib
import sys
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
root=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
from meteo_sk import constants as c, portal
from meteo_sk.services import ihrysko as ih
from meteo_sk.state import AppState
s=AppState();s.ihrysko_items=[ih.Product(i,f'Ukážka hry {i}',f'https://www.ihrysko.sk/demo-p{i}','24,99 €','skladom' if i%2 else 'skladom posledné kusy',players='2–4',duration='30 min',age='8+') for i in range(1,21)];s.ihrysko_at=1798896000;s.ihrysko_status='OK'
for g in s.ihrysko_items:s.ihrysko_covers[g.id]=Image.new('RGB',(90,130),'#745135')
fixture={'menu':{'pages':c.app_pages(c.DEFAULT_ORDER),'names':c.VIEW_NAMES,'place':s.place_name,'favorites':c.DEFAULT_FAVORITES},'view':portal.overview(s,c.VIEW_BGG,c.DEFAULT_ORDER)}
img=Image.new('RGB',(90,130),'#745135');ImageDraw.Draw(img).text((7,40),'DEMO',fill='white');buf=io.BytesIO();img.save(buf,'PNG');png=buf.getvalue()
html=(root/'meteo_sk/portal.html').read_text();js=(root/'meteo_sk/portal.js').read_text().rsplit('start();',1)[0];BASE='https://dashboard.meteosk.invalid'
with sync_playwright() as pw:
    br=pw.chromium.launch(executable_path=os.environ.get('CHROME_EXECUTABLE'),args=['--no-sandbox'])
    for w,h,display in [(390,844,False),(800,360,False),(480,320,True),(720,320,True),(800,360,True),(960,432,True)]:
        pg=br.new_page(viewport={'width':w,'height':h},device_scale_factor=1,has_touch=True,is_mobile=True);errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
        def route(r):
            u=r.request.url
            if u==BASE+'/portal':r.fulfill(body=html,content_type='text/html')
            elif u==BASE+'/portal.js':r.fulfill(body=js,content_type='application/javascript')
            elif u.startswith(BASE+'/api/portal/25/ihrysko-cover?id='):r.fulfill(body=png,content_type='image/png')
            else:errs.append('Unexpected '+u);r.abort()
        pg.route('**/*',route)
        if display:pg.add_init_script('window.MeteoNative={displayMode:()=>true,standaloneMode:()=>false,rememberView:()=>{}}')
        pg.goto(BASE+'/portal');pg.evaluate('f=>{menu=f.menu;ids=menu.pages.flatMap(p=>p[1]);view=25;data=f.view;tab=0;shell();paint()}',fixture)
        assert 'Nové hry skladom' in pg.locator('.bgg-chart-header').text_content()
        expected=[g.url for g in s.ihrysko_items];seen=[]
        for i in range(pg.evaluate('displayPages.length||1')):
            pg.evaluate('i=>{if(displayPages.length)displayPage=mountPage(content,displayPages,i,"display-pager")}',i)
            if display:assert not pg.evaluate('exceeds(content)')
            seen+=pg.locator('.shop-list>a').evaluate_all('(nodes)=>nodes.map(x=>x.href)')
            assert pg.locator('[data-action="bgg-import"]').count()==0
            assert 'BoardGameGeek' not in pg.locator('#content').text_content()
        assert seen==expected,(w,h,seen)
        if not display:
            pg.evaluate('()=>{data.ihrysko.status="Zdroj nedostupný";paint()}')
            assert 'posledné overené ceny' in pg.locator('#content').text_content()
        assert not errs,errs
        print(w,h,display,'all 20 links, stock and Pi-only replacement passed');pg.close()
    br.close()
