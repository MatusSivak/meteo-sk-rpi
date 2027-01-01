import time
import unittest
from unittest.mock import patch
from meteo_sk import constants as c, portal
from meteo_sk.config import MediaConfig,DisplayConfig
from meteo_sk.services import weekly,cinema
from meteo_sk.state import AppState,MediaTitle
from meteo_sk.ui.renderer import UIController
from meteo_sk.hardware.touch import TouchEvent


def feed(series=False):
    return {"results":[{"id":i+1, "name" if series else "title":f"Title {i+1}",
                        "original_name" if series else "original_title":f"Original {i+1}",
                        "first_air_date" if series else "release_date":"2026-01-02",
                        "vote_average":7.6,"vote_count":100} for i in range(13)]}

class WeeklyTests(unittest.TestCase):
    def test_api_order_and_limits(self):
        for series in (False,True):
            rows=weekly.parse(feed(series),series)
            self.assertEqual(len(rows),10)
            self.assertEqual([x.tmdb_id for x in rows],list(range(1,11)))
            self.assertEqual(rows[0],MediaTitle("Title 1","2026",1,"7.6","Original 1"))
        raw=feed();raw["results"][0]["vote_count"]=0
        raw["results"][1]["vote_average"]=float("nan")
        self.assertEqual(weekly.parse(raw,False)[0].rating,"")
        self.assertEqual(weekly.parse(raw,False)[1].rating,"")
        with self.assertRaises(ValueError):weekly.parse({"results":[]},False)
    @patch.object(cinema,"get_json")
    def test_refresh_independent_failure_no_key(self,get):
        s=AppState();get.side_effect=[feed(),feed(True)]
        self.assertTrue(weekly.refresh(MediaConfig(tmdb_key="private-test"),s))
        self.assertEqual(len(s.weekly_titles[0]),10)
        self.assertEqual(len(s.weekly_titles[1]),10)
        self.assertEqual([x.args[0] for x in get.call_args_list],[cinema.TMDB+"/trending/movie/week",cinema.TMDB+"/trending/tv/week"])
        self.assertEqual(get.call_args.kwargs["language"],"sk-SK")
        old=s.weekly_titles[1];get.side_effect=[feed(),OSError()]
        self.assertFalse(weekly.refresh(MediaConfig(tmdb_key="private-test"),s))
        self.assertEqual(s.weekly_titles[1],old);self.assertIn("Staršie",s.weekly_status[1])
        s.weekly_at[1]=time.time()-weekly.MAX_AGE-1
        get.side_effect=[feed(),OSError()]
        weekly.refresh(MediaConfig(tmdb_key="private-test"),s)
        self.assertEqual(s.weekly_titles[1],[])
        get.reset_mock()
        weekly.refresh(MediaConfig(),s);get.assert_not_called()
        self.assertIn("TMDB API",s.weekly_status[0])
    @patch.object(cinema,"get_json")
    def test_exact_imdb_link_no_search(self,get):
        get.return_value={"id":90,"name":"Show","first_air_date":"2026-01-01","overview":"Text","genres":[],
                          "external_ids":{"imdb_id":"tt12345678"},"vote_average":8,"vote_count":20}
        item=MediaTitle("Show","2026",90,"8.0","Original Show")
        result=cinema.from_tmdb(item,True,"private")
        self.assertEqual(get.call_count,1)
        self.assertEqual(get.call_args.args[0],cinema.TMDB+"/tv/90")
        self.assertIn("external_ids",get.call_args.kwargs["append_to_response"])
        self.assertEqual(result["imdb_url"],"https://www.imdb.com/title/tt12345678/")
        get.return_value["external_ids"]={"imdb_id":"https://evil.example/"}
        self.assertEqual(cinema.from_tmdb(item,True,"private")["imdb_url"],"https://www.imdb.com/find/?q=Original+Show&s=tt")
        get.side_effect=OSError()
        cinema.lookup.cache_clear()
        with patch.object(cinema,"from_cinemeta") as fallback:
            result=cinema.lookup(item,True,"private",1)
            fallback.assert_not_called()
            self.assertIn("/find/?",result["imdb_url"])
            self.assertEqual(result["title"],"Show")
        cinema.lookup.cache_clear()
    def test_native_switch_detail_and_imdb_qr(self):
        s=AppState(start_view=c.VIEW_MEDIA);s.weekly_titles=[weekly.parse(feed(),False),weekly.parse(feed(True),True)]
        s.weekly_at=[time.time(),time.time()];s.weekly_status=["",""];s.weekly_configured=True
        ui=UIController(DisplayConfig(start_view=c.VIEW_MEDIA),s);s.launcher_open=False
        ui.render();ui.handle_event(TouchEvent("tap",330,25))
        self.assertTrue(s.media_weekly)
        ui.render();ui.handle_event(TouchEvent("tap",417,26))
        self.assertEqual(s.media_page,1)
        ui.render();ui.handle_event(TouchEvent("tap",120,76))
        self.assertEqual(s.detail_request[0].tmdb_id,6)
        s.detail_data=dict(title="Title 6",year="2026",runtime="",genres=[],desc="demo",source="TMDB",rating="7.6",providers=[],cover=None,qr=None,imdb_url="https://www.imdb.com/title/tt12345678/")
        ui.render();ui.handle_event(TouchEvent("tap",414,25))
        self.assertEqual(s.detail_page,2)
        ui.render();ui.handle_event(TouchEvent("tap",240,150));self.assertEqual(s.detail_page,0)
        ui.render();ui.handle_event(TouchEvent("tap",58,25));self.assertIsNone(s.detail_request)
        ui.render();ui.handle_event(TouchEvent("tap",390,302));self.assertTrue(s.media_weekly_qr)
        ui.render();ui.handle_event(TouchEvent("tap",58,25));self.assertFalse(s.media_weekly_qr)
        ui.render();ui.handle_event(TouchEvent("tap",260,25));self.assertFalse(s.media_weekly)
        d=portal.overview(s,c.VIEW_MEDIA,c.DEFAULT_ORDER)
        self.assertEqual(len(d["weekly"]["charts"][1]),10)
        self.assertEqual(d["weekly"]["imdb_charts"],list(weekly.IMDB_CHARTS))
