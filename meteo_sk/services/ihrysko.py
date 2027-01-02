"""Private, low-frequency iHRYsko new in-stock products; no login or purchase."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlparse
from urllib.request import build_opener, HTTPRedirectHandler, Request
import re
import time
from PIL import Image, ImageOps

SOURCE = 'https://www.ihrysko.sk/novinky'
MAX_ITEMS = 20
PERIOD = 3 * 3600
STOCK = {'skladom', 'skladom posledné kusy'}

@dataclass(frozen=True)
class Product:
    id: int
    title: str
    url: str
    price: str
    stock: str
    photo: str = ''
    players: str = ''
    duration: str = ''
    age: str = ''


def product_id(url):
    u = urlparse(url)
    m = re.fullmatch(r'/[^/]+-p([1-9][0-9]{0,8})', u.path)
    return int(m[1]) if u.scheme == 'https' and u.netloc == 'www.ihrysko.sk' and m and not u.query and not u.fragment else None


def photo_url(url):
    u = urlparse(url)
    return url if u.scheme=='https' and u.netloc=='images-ihrysko-cdn.rshop.sk' and re.fullmatch(r'/xs/products/[a-f0-9]{32}\.(?:jpg|jpeg|png|webp)',u.path,re.I) and not u.query and not u.fragment else ''


class Catalog(HTMLParser):
    """Only visible product cards. Ignore scripts, tracking data, descriptions and tooltips."""
    void = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.current=None;self.cards=[]

    def handle_starttag(self, tag, attrs):
        a=dict(attrs);cl=set(a.get('class','').split())
        if tag=='div' and 'product-thumb' in cl:
            if self.current is not None:raise ValueError('Neúplná karta produktu')
            self.current={};self.stack=[]
        if self.current is None:return
        classes=set().union(*(x[1] for x in self.stack)) if self.stack else set()
        if tag=='a' and 'product-thumb__name' in classes:
            url=a.get('href','');ident=product_id(url);title=a.get('title','').strip()
            if ident and title:self.current.update(id=ident,title=title[:180],url=url)
        if tag=='img' and 'product-thumb__img' in classes:
            self.current['photo']=photo_url(a.get('data-src',''))
        key=''
        if tag=='span' and 'product-thumb__availability' in classes and 'text' in cl:key='stock'
        if tag=='r-span' and 'actual-price' in classes and a.get('data-type')=='priceVat':key='price'
        if tag=='div' and 'product-thumb__param' in cl:
            key={'Počet hráčov':'players','Dĺžka hry':'duration','Odporúčaný vek':'age'}.get(a.get('title'),'')
        if tag not in self.void:self.stack.append((tag,cl,key))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag,attrs)
        if tag not in self.void:self.handle_endtag(tag)

    def handle_data(self,data):
        if self.current is None:return
        if any(t=='script' or t=='style' for t,_,_ in self.stack):return
        key=next((k for _,_,k in reversed(self.stack) if k),'')
        if key:self.current[key]=self.current.get(key,'')+data

    def handle_endtag(self,tag):
        if self.current is None or tag in self.void:return
        idx=next((i for i in range(len(self.stack)-1,-1,-1) if self.stack[i][0]==tag),None)
        if idx is None:return
        root=idx==0 and 'product-thumb' in self.stack[0][1]
        del self.stack[idx:]
        if root:
            self.cards.append(self.current);self.current=None


def parse(html):
    parser=Catalog();parser.feed(html);parser.close()
    if parser.current is not None or not parser.cards:raise ValueError('iHRYsko: zmenený katalóg')
    rows=[];seen=set()
    for c in parser.cards:
        norm=lambda k:' '.join(c.get(k,'').split())
        if not c.get('id') or not c.get('title') or not norm('stock'):
            raise ValueError('iHRYsko: neúplné údaje produktu')
        stock=norm('stock').casefold();price=norm('price')
        if stock not in STOCK or not re.fullmatch(r'[0-9]{1,4}(?: [0-9]{3})?,[0-9]{2} €',price):continue
        if c['id'] in seen:continue
        seen.add(c['id'])
        rows.append(Product(c['id'],c['title'],c['url'],price,stock,c.get('photo',''),norm('players')[:20],norm('duration')[:20],norm('age')[:20]))
    return rows


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):return None


def fetch(url, limit, accept):
    if url not in (SOURCE,SOURCE+'?page=2') and not photo_url(url):raise ValueError('Neplatný zdroj')
    request=Request(url,headers={'User-Agent':'MeteoSK/1.0 (personal new-games display)','Accept':accept})
    with build_opener(NoRedirect()).open(request,timeout=12) as res:
        raw=res.read(limit+1)
    if len(raw)>limit:raise ValueError('Odpoveď príliš veľká')
    return raw


def load_page(page=1):
    url=SOURCE if page==1 else SOURCE+'?page=2'
    return parse(fetch(url,1_000_000,'text/html').decode('utf-8'))


def image(url):
    if not photo_url(url):return None
    with Image.open(BytesIO(fetch(url,500_000,'image/*'))) as im:
        if im.width*im.height>1_000_000:return None
        return ImageOps.contain(im.convert('RGB'),(160,160),Image.Resampling.LANCZOS)


def refresh(s):
    """Retain last successful data on error; distinguish stale and empty result."""
    partial=False
    try:
        rows=load_page()
        if len(rows)<MAX_ITEMS and not s.stop_event.wait(5):
            try:rows+=load_page(2)
            except (OSError,ValueError,UnicodeError):partial=True # First page remains genuine.
        rows=list({g.id:g for g in rows}.values())[:MAX_ITEMS]
    except (OSError,ValueError,UnicodeError):
        with s.lock:s.ihrysko_status='Zdroj nedostupný';s.generation+=1
        return False
    with s.lock:
        s.ihrysko_items=rows;s.ihrysko_at=time.time();s.ihrysko_status='Iba prvá strana' if partial else 'OK'
        keep={g.id for g in rows};s.ihrysko_covers={i:pic for i,pic in s.ihrysko_covers.items() if i in keep}
        if s.ihrysko_selected not in keep:s.ihrysko_selected=None
        s.ihrysko_page%=max(1,(len(rows)+3)//4);s.generation+=1
    return True


def run(s):
    while not s.stop_event.is_set():
        ok=refresh(s)
        if ok:
            # Public catalog thumbnails: keep in RAM only; no image dump/repository.
            with s.lock:missing=[g for g in s.ihrysko_items if g.photo and g.id not in s.ihrysko_covers]
            for g in missing:
                if s.stop_event.wait(2):return
                try:pic=image(g.photo)
                except (OSError,ValueError,Image.DecompressionBombError):pic=None
                if pic is not None:
                    with s.lock:
                        if g.id in {x.id for x in s.ihrysko_items}:s.ihrysko_covers[g.id]=pic;s.generation+=1
        if s.stop_event.wait(PERIOD if ok else 900):return


def public(s):
    rows=[]
    for g in s.ihrysko_items:
        d=asdict(g);d.pop('photo');d['cover']=g.id in s.ihrysko_covers;rows.append(d)
    return dict(items=rows,at=s.ihrysko_at,status=s.ihrysko_status,source=SOURCE)
