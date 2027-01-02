import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from email.utils import formatdate

from PIL import Image
from meteo_sk.services import comics as c
from meteo_sk import constants,portal
from meteo_sk.config import load_config,merge,DisplayConfig
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController
from meteo_sk.ui.views.comics_view import fullscreen_comic
from meteo_sk.hardware.touch import TouchEvent

def feed(index, title=None, image=None, url=None, category="Comics", count=2):
    src=c.SOURCES[index]
    title=title or (src.prefix+" Test" if src.prefix else "Test")
    image=image or "https://"+src.images[0]+"/test.png"
    url=url or src.page.rstrip("/")+"/test"
    return ("<rss version='2.0'><channel>"+''.join(f"<item><title>{title} {i}</title><link>{url}/{i}</link><pubDate>{formatdate(time.time()-i*86400,usegmt=True)}</pubDate><category>{category}</category><description><![CDATA[<img src='{image}' title='Alt test'>]]></description></item>" for i in range(count))+"</channel></rss>").encode()

def picture():
    out=io.BytesIO();Image.new("RGB",(300,700),"white").save(out,"PNG")
    return out.getvalue()

class ComicsTest(unittest.TestCase):
    def test_all_publishers(self):
        for i in range(len(c.SOURCES)):
            items=c.parse(i,feed(i))
            self.assertEqual(len(items),2)
            self.assertGreater(items[0].at,items[1].at)
            self.assertEqual(items[0].alt,"Alt test")
            self.assertEqual(len(items[0].id),20)
        enc=feed(2).replace(b"<description>",b'<enclosure type="image/png" url="https://static.explosm.net/real.png"/><description>')
        self.assertTrue(c.parse(2,enc)[0].image.endswith("real.png"))
        with self.assertRaises(ValueError):c.parse(2,feed(2,category="Videos"))
    def test_safety_and_source_filters(self):
        with self.assertRaises(ValueError):c.parse(0,feed(0,title="Other author"))
        with self.assertRaises(ValueError):c.parse(1,feed(1,url="https://evil.example/"))
        with self.assertRaises(ValueError):c.parse(0,b"<!DOCTYPE rss [<!ENTITY x SYSTEM 'file:///etc/passwd'>]>"+feed(0))
        for url in ("http://img.dennikn.sk/a","https://127.0.0.1/a","https://img.dennikn.sk.evil.example/a","https://u@img.dennikn.sk/a","https://img.dennikn.sk:81/a"):
            self.assertFalse(c.safe_url(url,c.SOURCES[0].images))
            self.assertEqual(c.parse(0,feed(0,image=url))[0].image,"")
        with self.assertRaises(ValueError):c.RestrictedRedirect(("xkcd.com",)).redirect_request(None,None,302,"",{},"https://127.0.0.1/")
        for raw in (b"<svg/>",b"garbage"):
            with self.assertRaises((ValueError,OSError)):c.image_data(raw)
    def test_history_and_download(self):
        r=c.Reader();rows=c.parse(2,feed(2));r.update(2,rows)
        a=rows[0]
        self.assertTrue(r.snapshot()[2]["entries"][0]["image"])
        with patch.object(c,"download",return_value=picture()) as dl:
            self.assertTrue(r.fetch_next());self.assertIsNotNone(r.get(a.id));self.assertEqual(dl.call_count,1)
        self.assertEqual(r.get(a.id)[1],"image/png")
        self.assertIsNone(r.get("unknown"))
        self.assertTrue(r.snapshot()[2]["entries"][0]["ready"])
        r.update(2,c.parse(2,feed(2,count=40)))
        self.assertEqual(len(r.lists[2]),c.HISTORY)
        self.assertNotIn("image_url",str(r.snapshot()))
        b=r.lists[2][1];r.request(b.id)
        with patch.object(c,"download",side_effect=OSError):
            r.fetch_next()
        self.assertTrue(next(x for x in r.snapshot()[2]["entries"] if x["id"]==b.id)["failed"])
        self.assertFalse(r.queue)
        r.request(b.id);self.assertFalse(r.queue)
    def test_fullscreen_geometry(self):
        image=Image.new("RGB",(300,700),"red")
        image.paste("blue",(0,400,300,700))
        top,count=fullscreen_comic(image,0)
        bottom,last=fullscreen_comic(image,count-1)
        self.assertEqual(top.size,(480,320))
        self.assertEqual(count,last)
        self.assertEqual(top.getpixel((0,0)),(255,0,0))
        self.assertEqual(bottom.getpixel((479,319)),(0,0,255))
        wide,n=fullscreen_comic(Image.new("RGB",(1200,300),"white"),0)
        self.assertEqual(wide.size,(480,120));self.assertEqual(n,1)

    def test_native_touch_and_menu(self):
        s=AppState(start_view=constants.VIEW_COMICS)
        for i in range(5):
            rows=c.parse(i,feed(i));s.comics.update(i,rows);s.comics.images[rows[0].id]=c.image_data(picture())
        ui=UIController(DisplayConfig(start_view=constants.VIEW_COMICS),s);s.launcher_open=False
        for i in range(5):
            ui.render();hit=next(h for h in ui.hits if h.action=="comic_source" and h.payload==i)
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,20))
            self.assertEqual(s.comic_source,i)
        ui.render();ui.handle_event(TouchEvent("tap",240,150));self.assertEqual(s.comic_zoom,0)
        full=ui.render();self.assertEqual(full.size,(480,320))
        self.assertEqual(full.getpixel((0,0)),(255,255,255))
        self.assertEqual(full.getpixel((479,319)),(255,255,255))
        self.assertEqual(len(ui.hits),1);self.assertEqual(ui.hits[0].action,"comic_zoom")
        ui.handle_event(TouchEvent("swipe_up",240,150));self.assertEqual(s.comic_zoom,1)
        ui.render();self.assertEqual(len(ui.hits),1)
        ui.handle_event(TouchEvent("swipe_down",240,150));self.assertEqual(s.comic_zoom,0)
        ui.render();ui.handle_event(TouchEvent("tap",240,150));self.assertEqual(s.comic_zoom,-1)
        ui.render();self.assertTrue(any(h.action=="comic_source" for h in ui.hits))
        ui.handle_event(TouchEvent("tap",240,150));ui.render()
        ui.handle_event(TouchEvent("swipe_left",240,150));self.assertEqual(s.comic_zoom,-1)
        self.assertEqual(s.comic_id,s.comics.lists[4][1].id)
        ui.render();ui.handle_event(TouchEvent("tap",130,265))
        self.assertEqual(s.comic_id,s.comics.lists[4][0].id)
        ui.render();ui.handle_event(TouchEvent("tap",410,265));self.assertTrue(s.comic_qr)
        ui.render();ui.handle_event(TouchEvent("tap",410,265));self.assertFalse(s.comic_qr)
        ui.render();ui.handle_event(TouchEvent("tap",40,265));self.assertEqual(s.comic_id,s.comics.lists[4][1].id)
        self.assertEqual(len(portal.overview(s,constants.VIEW_COMICS,constants.DEFAULT_ORDER)["comics"]),5)
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"config.json";merge(p,{"display.views":[v for v in constants.DEFAULT_ORDER if v not in (30,constants.VIEW_TV,constants.VIEW_PARKING,constants.VIEW_HASHI,constants.VIEW_NONOGRAM)],"display.menu_version":10})
            self.assertEqual(load_config(p).display.views,constants.DEFAULT_ORDER)
            merge(p,{"display.views":[19,8],"display.menu_version":10});self.assertEqual(load_config(p).display.views,[19,8])

class ComicNoticeTest(unittest.TestCase):
    def issue(self, key, stamp):
        return c.Comic(key*20, "Test "+key, "https://xkcd.com/"+key+"/", "", stamp)

    def test_baseline_changes_restart_and_backfill(self):
        now=time.time()
        a,b,d,e=[self.issue(k,now+offset) for k,offset in (("a",-300),("b",-600),("d",-20),("e",-20))]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/".comic-notices.json"
            cursor=c.PublicationCursor(path)
            self.assertEqual(cursor.observe(3,[a,b],now),[])
            self.assertEqual(cursor.observe(2,[a],now),[]) # independent publisher
            self.assertTrue(path.exists())
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            cursor=c.PublicationCursor(path)
            self.assertEqual(cursor.observe(3,[b,a],now),[])
            self.assertEqual(cursor.observe(3,[d,a,b],now),[d])
            self.assertEqual(cursor.observe(3,[e,d,a],now),[e]) # same publication second
            cursor=c.PublicationCursor(path)
            self.assertEqual(cursor.observe(3,[d,e,a],now),[])
            old=self.issue("c",now-1200)
            edited=self.issue("a",now-1)
            self.assertEqual(cursor.observe(3,[old,d,edited],now),[])
            self.assertEqual(cursor.observe(3,[e,d],now),[])
            self.assertEqual(cursor.observe(2,[d,a],now),[d])
            late=self.issue("f",now+1)
            self.assertEqual(cursor.observe(3,[late],now+90000),[]) # no old notice spam
            path.write_text("invalid json")
            self.assertEqual(c.PublicationCursor(path).observe(3,[late],now),[])

    def test_inbox_and_click_exact_publisher(self):
        from meteo_sk.services.notifications import publish_comics,Monitor,Notice
        s=AppState(start_view=constants.VIEW_INBOX)
        now=time.time()
        a=self.issue("a",now-30);b=self.issue("b",now-10)
        s.comics.update(3,[b,a])
        s.notices=[Notice(now-60,"Test","Other",constants.VIEW_WASTE)]
        publish_comics(s,3,[a,b],now)
        publish_comics(s,3,[a,b],now+1)
        self.assertEqual(len(s.notices),3)
        self.assertEqual(s.notices[0].comic_id,b.id)
        self.assertEqual(s.notices[1].comic_id,a.id)
        self.assertTrue(s.notices[0].unread)
        all_notices=portal.overview(s,constants.VIEW_INBOX,constants.DEFAULT_ORDER)["notices"]
        self.assertEqual(all_notices[0]["comic_source"],3)
        ui=UIController(DisplayConfig(start_view=constants.VIEW_INBOX),s)
        s.launcher_open=False
        s.comic_qr=True
        ui.render()
        hit=next(h for h in ui.hits if h.action=="notice" and h.payload.comic_id==a.id)
        ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
        self.assertEqual(s.view_id,constants.VIEW_COMICS)
        self.assertEqual(s.comic_source,3)
        self.assertEqual(s.comic_id,a.id)
        self.assertFalse(s.comic_qr)
        self.assertFalse(s.notices[1].unread)
        self.assertTrue(s.notices[0].unread)
        Monitor().update(s,now+86402)
        self.assertFalse(any(n.target==constants.VIEW_COMICS for n in s.notices))

    def test_silent_initial_failure_and_worker_refresh(self):
        from meteo_sk.services.notifications import publish_comics
        now=time.time()
        s=AppState()
        cursor=c.PublicationCursor()
        a=self.issue("a",now-100);b=self.issue("b",now-10)
        self.assertFalse(cursor.observe(0,[],now))
        publish_comics(s,0,cursor.observe(0,[a],now),now)
        self.assertEqual(s.notices,[])
        publish_comics(s,0,cursor.observe(0,[b,a],now),now)
        self.assertEqual(len(s.notices),1)
        self.assertEqual(s.notices[0].title,"Nový komiks · Shooty")

    def test_worker_emits_new_notices_on_next_fetch(self):
        s=AppState();cycles=0
        def download(url,hosts,limit):
            i=next(i for i,src in enumerate(c.SOURCES) if src.feed==url)
            if cycles==0 and i==1:
                raise OSError("Temporary feed failure")
            # A different publisher URL simulates a genuinely new issue.
            url=c.SOURCES[i].page.rstrip("/") + ("/new" if cycles else "/baseline")
            return feed(i,url=url,count=1)
        def advance(_):
            nonlocal cycles
            cycles+=1
            if cycles==1:s.comics.refresh=True
            else:s.stop_event.set()
        with tempfile.TemporaryDirectory() as root:
            with patch.object(c,"download",side_effect=download), patch.object(s.comics,"fetch_next",return_value=False), patch.object(s.comics.wake,"wait",side_effect=advance):
                c.run(s,Path(root)/"cursor.json")
        self.assertEqual(len(s.notices),4)
        self.assertEqual({n.comic_source for n in s.notices},{0,2,3,4})
        self.assertTrue(all(n.unread for n in s.notices))
