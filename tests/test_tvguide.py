"""Current-only EPG, channel filters, strict rating metadata and native actions."""
import datetime as dt
import gzip
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from meteo_sk import constants as c, portal
from meteo_sk.config import load_config, merge, DisplayConfig
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import tvguide as tv
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController


def stamp(t):
    return dt.datetime.fromtimestamp(t,dt.timezone(dt.timedelta(hours=1))).strftime("%Y%m%d%H%M%S %z")


def programme(cid,title,start,stop,extra=""):
    return f'<programme channel="{cid}" start="{stamp(start)}" stop="{stamp(stop)}"><title>{title}</title>{extra}</programme>'


def gz(*entries):
    return gzip.compress(("<tv>"+"".join(entries)+"</tv>").encode())


class TvGuideTest(unittest.TestCase):
    def setUp(self):
        self.now=int(time.time())
        self.cid="Markíza.HD.sk"
        self.data=gz(programme(self.cid,"Old",self.now-600,self.now-10),
                     programme(self.cid,"Live &amp; Now",self.now-10,self.now+600,
                               "<date>2020</date><category>Filmy</category><credits><director>Jane Doe</director><actor>Mary Jonesová</actor></credits>"),
                     programme(self.cid,"Not now",self.now+600,self.now+1000),
                     programme("unknown", "Unlisted",self.now-1,self.now+100))

    def test_exact_time_and_no_future_titles_in_portal(self):
        s=AppState();s.tv_programmes=tv.parse_epg(self.data,self.now);s.tv_at=self.now
        p=tv.current(s.tv_programmes[self.cid],self.now)
        self.assertEqual(p.title,"Live & Now")
        self.assertEqual(p.directors,("Jane Doe",))
        self.assertEqual(tv.current(s.tv_programmes[self.cid],self.now+600).title,"Not now")
        self.assertIsNone(tv.current(s.tv_programmes[self.cid],self.now+1000))
        data=portal.overview(s,c.VIEW_TV,c.DEFAULT_ORDER)
        serialized=json.dumps(data,ensure_ascii=False)
        self.assertIn("Live & Now",serialized);self.assertNotIn("Not now",serialized)
        self.assertNotIn("Unlisted",serialized);self.assertNotIn("Old",serialized)
        self.assertNotIn("Jane Doe",serialized) # Metadata is for identity matching only.
        self.assertEqual(len(data["tv"]["groups"]),5)

    def test_fetch_and_failure_retains_current_until_expiry(self):
        s=AppState()
        with patch.object(tv,"fetch",return_value=self.data),patch.object(tv.time,"time",return_value=self.now):
            self.assertTrue(tv.refresh(s))
        with patch.object(tv,"fetch",side_effect=OSError):
            self.assertFalse(tv.refresh(s))
        self.assertTrue(s.tv_error)
        self.assertEqual(tv.current(s.tv_programmes[self.cid],self.now).title,"Live & Now")
        self.assertIsNone(tv.current(s.tv_programmes[self.cid],self.now+1000))

    def test_xml_limits_or_entity_and_bad_time(self):
        with patch.object(tv,"MAX_COMPRESSED",1):
            with self.assertRaises(ValueError):tv.parse_epg(self.data,self.now)
        with patch.object(tv,"MAX_RAW",8):
            with self.assertRaises(ValueError):tv.parse_epg(self.data,self.now)
        with self.assertRaises(ValueError):tv.parse_epg(gzip.compress(b'<!DOCTYPE tv [<!ENTITY x "untrusted">]><tv/>'),self.now)
        with self.assertRaises(ValueError):tv.timestamp("20270101180000")

    def test_exact_rating_and_translated_credit_verification(self):
        p=tv.Programme("Translated",self.now-1,self.now+10,"2020","movie",("Jane Doe",),("Mary Jonesová",))
        search={"metas":[{"id":"tt1234567","name":"Original","releaseInfo":"2020"}]}
        meta={"meta":{"id":"tt1234567","name":"Original","type":"movie","releaseInfo":"2020",
                      "director":["Jane Doe"],"cast":["Mary Jones"],"imdbRating":"8.1"}}
        with patch.object(tv.cinema,"get_json",side_effect=[search,meta]):
            score=tv.rating(p);self.assertEqual(score,{"source":"IMDb","value":"8.1","url":"https://www.imdb.com/title/tt1234567/"})
        meta["meta"]["cast"]=["Wrong Actor"]
        with patch.object(tv.cinema,"get_json",side_effect=[search,meta]):
            self.assertIsNone(tv.rating(p))
        with patch.object(tv.cinema,"get_json") as lookup:
            self.assertIsNone(tv.rating(tv.Programme("News",1,2,"2020","")))
            lookup.assert_not_called()
        p=tv.Programme("Exact",1,2,"2000","movie")
        res={"results":[{"id":44,"title":"Exact","release_date":"2000-01-01","vote_count":10,"vote_average":7.1}]}
        with patch.object(tv.cinema,"get_json",return_value=res):
            self.assertEqual(tv.rating(p,"token")["source"],"TMDB")

    def test_old_menu_and_native_navigation(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"config.json"
            merge(p,{"display.views":[v for v in c.DEFAULT_ORDER if v not in (c.VIEW_TV,c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM)],"display.menu_version":11})
            self.assertEqual(load_config(p).display.views,c.DEFAULT_ORDER)
            merge(p,{"display.views":[c.VIEW_HOME,c.VIEW_MEDIA],"display.menu_version":11})
            self.assertNotIn(c.VIEW_TV,load_config(p).display.views)
        s=AppState();s.tv_at=self.now;s.tv_programmes=tv.parse_epg(self.data,self.now)
        ui=UIController(DisplayConfig(),s);ui.switch_to_view(c.VIEW_TV);ui.render()
        targets=[h for h in ui.hits if h.action=="tv_select"]
        self.assertEqual(len(targets),1)
        h=targets[0];ui.handle_event(TouchEvent("tap",(h.x0+h.x1)//2,(h.y0+h.y1)//2))
        self.assertEqual(s.tv_selected,self.cid)
        self.assertEqual(ui.render().size,(480,320))
        ui.handle_event(TouchEvent("tap",50,24));self.assertIsNone(s.tv_selected)
        ui.render();ui.handle_event(TouchEvent("tap",146,24))
        self.assertEqual(s.tv_group,1)
