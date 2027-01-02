"""iHRYsko stock parser, stale-data safety, native and portal identity."""
import unittest
from unittest.mock import patch
from PIL import Image
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import ihrysko as ih
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController


def card(ident,stock='skladom',price='24,99 €',url=None,photo=None):
    url=url or f'https://www.ihrysko.sk/hra-p{ident}'
    photo=photo or 'https://images-ihrysko-cdn.rshop.sk/xs/products/'+'a'*32+'.jpg'
    return f'''<div class="product-thumb without-buy-button"><div class="product-thumb__name"><a href="{url}" title="Hra {ident}"><span>Hra</span></a></div>
    <div class="product-thumb__img"><img data-src="{photo}" /></div><div class="product-thumb__desc">skladom</div>
    <div class="product-thumb__param" title="Počet hráčov"><span>2-4</span></div>
    <div class="product-thumb__availability"><span class="text">{stock}</span><div title="&lt;span&gt;skladom&lt;/span&gt;"></div></div>
    <div class="actual-price"><r-span data-type="priceVat">{price}</r-span></div><script>skladom</script></div>'''

class IHRYskoTest(unittest.TestCase):
    def test_only_exact_visible_stock_with_valid_price_and_url(self):
        html=''.join([card(1),card(2,'skladom posledné kusy'),card(3,'na sklade do týždňa'),card(4,'predobjednávka'),card(5,'Očakávame'),card(6,'Dostupné od 11.1.2027'),card(7,price=''),card(8,photo='https://evil.example/x.jpg')])
        result=ih.parse(html)
        self.assertEqual([g.id for g in result],[1,2,8])
        self.assertEqual((result[0].price,result[0].players,result[0].stock),('24,99 €','2-4','skladom'))
        self.assertEqual(result[-1].photo,'')
        with self.assertRaises(ValueError):ih.parse(card(5,url='https://evil.example/hra-p5'))
        with self.assertRaises(ValueError):ih.parse('<html>blocked</html>')
        self.assertEqual(ih.parse(card(2,'predobjednávka')),[])

    def test_refresh_stale_data_preserved_and_no_bgg(self):
        s=AppState();s.bgg_lists=[[42],[17]]
        rows=ih.parse(''.join(card(x) for x in range(1,11)))
        with patch.object(ih,'load_page',side_effect=[rows,rows]),patch.object(s.stop_event,'wait',return_value=False):
            self.assertTrue(ih.refresh(s))
        self.assertEqual(len(s.ihrysko_items),10)
        at=s.ihrysko_at
        with patch.object(ih,'load_page',side_effect=OSError):self.assertFalse(ih.refresh(s))
        self.assertEqual(s.ihrysko_at,at);self.assertEqual(len(s.ihrysko_items),10);self.assertNotEqual(s.ihrysko_status,'OK')
        self.assertEqual(s.bgg_lists,[[42],[17]])

    def test_native_stock_widget_replaces_bgg_and_preserves_exact_product(self):
        s=AppState();s.ihrysko_items=ih.parse(''.join(card(x) for x in range(1,8)));s.ihrysko_status='OK';s.ihrysko_at=1798896000
        s.ihrysko_covers[1]=Image.new('RGB',(90,130));ui=UIController(DisplayConfig(),s);ui.switch_to_view(c.VIEW_BGG)
        self.assertEqual(ui.render().size,(480,320))
        self.assertEqual([h.payload for h in ui.hits if h.action=='ihrysko_open'],[1,2,3,4]);self.assertFalse(any(h.action.startswith('bgg_') for h in ui.hits))
        first=next(h for h in ui.hits if h.action=='ihrysko_open')
        ui.handle_event(TouchEvent('tap',(first.x0+first.x1)//2,(first.y0+first.y1)//2))
        with patch('meteo_sk.ui.views.ihrysko_view.qr') as qr:
            ui.render();self.assertEqual(qr.call_args.args[1],'https://www.ihrysko.sk/hra-p1')
        self.assertEqual(s.ihrysko_selected,1)
        data=portal.overview(s,c.VIEW_BGG,c.DEFAULT_ORDER)['ihrysko']
        self.assertEqual(data['items'][0]['url'],'https://www.ihrysko.sk/hra-p1');self.assertTrue(data['items'][0]['cover'])
        self.assertNotIn('photo',data['items'][0]);self.assertEqual(data['source'],ih.SOURCE)


from aiohttp.test_utils import AioHTTPTestCase
from pathlib import Path
import tempfile
from meteo_sk import admin
from meteo_sk.config import load_config, merge


class IHRYskoPortalTest(AioHTTPTestCase):
    async def get_application(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'config.json'
        with patch('getpass.getpass',return_value='example-test-password'),patch('builtins.print'):
            admin.setup(self.path)
        merge(self.path,{'boardgames.token':'old-private-token','boardgames.bestsellers':'42 | Harbor','boardgames.imported_at':123})
        s=AppState();s.ihrysko_items=ih.parse(card(5));s.ihrysko_covers[5]=Image.new('RGB',(90,130));s.ihrysko_status='OK';s.ihrysko_at=1798896000
        return admin.application(self.path,s,load_config(self.path).display)

    async def test_authenticated_cover_and_old_config_preserved(self):
        url='/api/portal/25/ihrysko-cover?id=5'
        self.assertEqual((await self.client.get(url)).status,401)
        h={'X-Meteo':'1','Origin':f'https://127.0.0.1:{self.server.port}'}
        r=await self.client.post('/api/login',headers=h,json={'password':'example-test-password'})
        h['Cookie']=admin.COOKIE+'='+r.cookies[admin.COOKIE].value
        r=await self.client.get('/api/portal/25',headers=h);self.assertEqual(r.status,200)
        data=await r.json();self.assertEqual(data['ihrysko']['items'][0]['url'],'https://www.ihrysko.sk/hra-p5')
        self.assertNotIn('old-private-token',str(data))
        r=await self.client.get(url,headers=h);self.assertEqual(r.status,200);self.assertEqual(r.content_type,'image/jpeg')
        self.assertEqual((await self.client.get(url.replace('id=5','id=4'),headers=h)).status,404)
        self.assertEqual((await self.client.get(url.replace('id=5','id=-1'),headers=h)).status,400)
        merge(self.path,{'traffic.destination':'Šamorín'})
        cfg=load_config(self.path);self.assertEqual(cfg.boardgames.bestsellers,'42 | Harbor');self.assertEqual(cfg.boardgames.token,'old-private-token');self.assertEqual(cfg.boardgames.imported_at,123)
