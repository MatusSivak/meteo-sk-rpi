"""Optional browser regression: pip install playwright; set CHROME_EXECUTABLE
to a working Chromium/Chrome. Uses synthetic fixtures and no external network."""
import io, pathlib, os, sys, zipfile
from collections import Counter
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
repo=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo))
from main import _populate_demo_state
from meteo_sk.state import AppState
from meteo_sk import portal, constants as c
s=AppState();_populate_demo_state(s)
verify_order=[v for v in c.DEFAULT_ORDER if v not in (c.VIEW_TV,c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM) or not (os.environ.get('METEO_QUIET') or os.environ.get('METEO_APK'))]
verify_views=[i for i in range(c.VIEW_COUNT) if i in verify_order or i==c.VIEW_CLOCK]
fixture={'menu':{'pages':c.app_pages(verify_order),'names':c.VIEW_NAMES[:max(verify_views)+1],'place':s.place_name,'favorites':c.DEFAULT_FAVORITES},
         'views':{str(i):portal.overview(s,i,verify_order) for i in verify_views}}

f=fixture['views']
# Real markup using synthetic populated edge-case data.
lan=f['29']['lan'];lan.update(enabled=True,available=True,status='OK',network='demo',new=1)
lan['devices']=[dict(id=str(i),name='Zariadenie '+str(i),hostname='',ip='192.168.0.'+str(i+1),state=['online','unknown','missing'][i%3],new=i==0,ms=1,mac='',vendor='',first=1,last=1,events=[[1,'online']]*16,icon='device') for i in range(24)]
f['30']['comics'][2]['entries']=[dict(id=k*20, title='Ukážkový komiks '+k,url='https://example.com/comic',at=1798896000,ready=True, image=True, alt='Ukážkový popis komiksu',failed=False) for k in ('a','b')]
for i in range(0,5):
 if not f['30']['comics'][i]['entries']: f['30']['comics'][i]['entries']=f['30']['comics'][2]['entries']
f['20']['notices']*=10
f['24']['album'].update(ids=[1,2,3],current=1)
img=Image.new('RGB',(800,480),'#32445b');ImageDraw.Draw(img).text((40,200),'UKAZKOVE DATA',fill='white')
out=io.BytesIO();img.save(out,'JPEG');jpeg=out.getvalue()
if os.environ.get('METEO_APK'):
    with zipfile.ZipFile(os.environ['METEO_APK']) as apk:
        html=apk.read('assets/dashboard/portal.html').decode()
        js=apk.read('assets/dashboard/portal.js').decode().rsplit('start();',1)[0]
else:
    html=(repo/'meteo_sk/portal.html').read_text()
    js=(repo/'meteo_sk/portal.js').read_text().rsplit('start();',1)[0]
exe=os.environ.get('CHROME_EXECUTABLE')
preview=os.environ.get('METEO_PREVIEW_DIR')
if preview:pathlib.Path(preview).mkdir(parents=True,exist_ok=True)
with sync_playwright() as pw:
 br=pw.chromium.launch(executable_path=exe,args=['--no-sandbox'])
 for w,h in [(800,360),(720,320),(960,432)]:
  pg=br.new_page(viewport={'width':w,'height':h},device_scale_factor=2,has_touch=True,is_mobile=True)
  errors=[];pg.on('pageerror',lambda e: errors.append(str(e)))
  def route(r):
   u=r.request.url
   if u.endswith('/portal'):r.fulfill(body=html,content_type='text/html')
   elif u.endswith('/portal.js'):r.fulfill(body=js,content_type='application/javascript')
   else:r.fulfill(body=jpeg,content_type='image/jpeg')
  pg.route('https://dashboard.meteosk.invalid/**',route)
  legacy="delete Element.prototype.replaceChildren; delete String.prototype.replaceAll;" if os.getenv("METEO_LEGACY_WEBVIEW") else ""
  quiet='true' if os.getenv('METEO_QUIET') else 'false'
  pg.add_init_script(legacy+'window.MeteoNative={displayMode:()=>true,standaloneMode:()=>'+quiet+',rememberView:()=>{}}')
  pg.goto('https://dashboard.meteosk.invalid/portal');pg.evaluate('(fixture)=>{window.fixture=fixture;menu=fixture.menu;ids=menu.pages.flatMap(p=>p[1]);}',fixture)
  for v in [19,*[i for i in verify_views if i!=19],99]:
   for t in ([0,1] if v in [15,25,30] else [0]):
    expected=pg.evaluate('([v,t])=>{view=v;tab=t;data=fixture.views[v]||{};radarIndex=0;lightning=true;cameraFull=false;bggFocus=null;mediaWeek=v===15;displayPageKey="";shell();const e=document.createElement("div");e.innerHTML=render(data).value;const keys=[...e.querySelectorAll("button,a,input")].map(x=>x.outerHTML);paint();return keys}',[v,t])
    pg.wait_for_timeout(30)
    pages=pg.evaluate('displayPages.length||1')
    if pg.evaluate('quietDisplay()&&quietIsMedia(data)'):
     assert pg.evaluate('()=>{const r=document.querySelector(".quiet-media").getBoundingClientRect();return Math.abs(r.width-innerWidth)<2&&Math.abs(r.height-innerHeight)<2}')
     assert pg.evaluate('getComputedStyle(document.querySelector("header")).visibility')=='hidden'
     assert pg.evaluate('!document.querySelector(".quiet-dock")||getComputedStyle(document.querySelector(".quiet-dock")).visibility==="hidden"')
    bad=[];actual=[]
    for i in range(pages):
     info=pg.evaluate('i=>{if(displayPages.length)displayPage=mountPage(content,displayPages,i,"display-pager");const r=content.getBoundingClientRect();return {size:[content.clientWidth,content.clientHeight,content.scrollWidth,content.scrollHeight],root:[document.documentElement.clientWidth,document.documentElement.clientHeight,document.documentElement.scrollWidth,document.documentElement.scrollHeight],zoom:content.querySelector(".display-sheet")?.style.zoom||"",outside:[...content.querySelectorAll("button,a,input,p,h2,h3,.row,.chart,.lan-tile")].filter(e=>{let b=e.getBoundingClientRect();return b.width&&b.height&&(b.bottom>r.bottom+2||b.right>r.right+2||b.top<r.top-2)}).map(e=>[e.tagName,e.className?.baseVal||e.className,e.textContent.slice(0,50),Math.round(e.getBoundingClientRect().bottom-r.bottom)]).slice(0,5)}}',i)
     actual+=pg.evaluate('[...content.querySelectorAll("button,a,input")].map(x=>{const c=x.cloneNode(true);if(c.matches(".lan-tile"))c.removeAttribute("style");return c.outerHTML})')
     if info['outside'] or info['size'][2]>info['size'][0]+2 or info['size'][3]>info['size'][1]+2 or info['root'][2]>w+2 or info['root'][3]>h+2:bad.append([i,info])
     if preview and i==0 and t==0 and w==800 and v in [0,1,14,19,11,12,15,25,29,30,99]:pg.screenshot(path=str(pathlib.Path(preview)/f'view-{v}.png'))
    assert not bad,(w,h,v,t,bad)
    assert Counter(expected)==Counter(actual),(w,h,v,t,len(expected),len(actual),Counter(expected)-Counter(actual),Counter(actual)-Counter(expected))
    print(w,h,v,t,'pages',pages,flush=True)
  # Actual page button, not programmatic scroll. A periodic repaint retains the page.
  pg.evaluate('()=>{view=15;tab=0;data=fixture.views[15];mediaWeek=true;displayPageKey="";shell();paint()}')
  assert pg.evaluate('displayPages.length')>1
  if pg.evaluate('quietDisplay()'):pg.evaluate('quietChrome(true)')
  pg.locator('#display-pager [data-page-turn="1"]').click()
  assert pg.evaluate('displayPage')==1
  pg.evaluate('paint()')
  assert pg.evaluate('displayPage')==1
  assert pg.evaluate('content.scrollTop===0 && window.scrollY===0')
  # Large network inventory remains on a single screen and opens a real editable detail.
  pg.evaluate('()=>{view=29;tab=0;data=fixture.views[29];shell();paint()}')
  assert pg.locator('.lan-tile').count()==24
  pg.locator('.lan-tile').first.click()
  assert pg.evaluate('dialog.open')
  assert pg.evaluate('detailPages.length')>1
  seen_form=False
  for i in range(pg.evaluate('detailPages.length')):
   pg.evaluate('i=>detailPage=mountPage($("article"),detailPages,i,"detail-pager")',i)
   assert pg.evaluate('!exceeds($("article"))')
   if pg.locator('#lan-edit').count():
    seen_form=True
    assert pg.locator('#lan-name').input_value()=='Zariadenie 0'
    pg.locator('#lan-name').fill('Nový názov')
    assert pg.locator('#lan-name').input_value()=='Nový názov'
  assert seen_form
  pg.locator('#close').click()
  # Fullscreen image uses the viewport, with no scrollable reading stage.
  pg.evaluate('()=>{view=30;tab=2;comicId=null;data=fixture.views[30];shell();paint()}')
  if pg.evaluate('quietDisplay()'):
   assert pg.locator('.quiet-comic>img').count()==1
   assert pg.evaluate('getComputedStyle(document.querySelector("header")).visibility')=='hidden'
   assert pg.evaluate('getComputedStyle(document.querySelector(".quiet-dock")).visibility')=='hidden'
   pg.locator('.quiet-comic>img').click()
   assert pg.evaluate('quietOpened')
   pg.evaluate('quietChrome(false)')
   assert not pg.evaluate('quietOpened')
   assert pg.evaluate('()=>{const start=new Touch({identifier:1,target:document.querySelector(".quiet-comic>img"),clientX:500,clientY:120});const end=new Touch({identifier:1,target:start.target,clientX:300,clientY:120});start.target.dispatchEvent(new TouchEvent("touchstart",{touches:[start],bubbles:true}));start.target.dispatchEvent(new TouchEvent("touchend",{changedTouches:[end],bubbles:true,cancelable:true}));return comicId==="bbbbbbbbbbbbbbbbbbbb"&&quietOpened}')
   if w==800:
    pg.wait_for_timeout(6700)
    assert not pg.evaluate('quietOpened'),"controls should automatically disappear"
   pg.evaluate('quietChrome(false)')
  else:
   pg.locator('[data-comic-full]').click()
   pg.wait_for_timeout(30)
   assert pg.evaluate('comicReading && comicStage.scrollHeight<=comicStage.clientHeight+1')
   pg.evaluate('closeComicFull()')
   assert not pg.evaluate('comicReading')
  assert not errors,errors
  print('All page controls and detail form preserved.',flush=True)
  pg.close()
 br.close()
