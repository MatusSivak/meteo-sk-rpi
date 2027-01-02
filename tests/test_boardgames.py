"""Authenticated XML fixtures, manual imports, menu migration, and native interaction."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET
from aiohttp import web
from main import _populate_demo_state
from meteo_sk import admin, constants as c, portal
from meteo_sk.config import BoardGamesConfig, DisplayConfig, load_config, merge
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import boardgames as b
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController

HOT=b"""<items><item id="42" rank="2"><name value="Harbor"/><yearpublished value="2024"/><thumbnail value="https://cf.geekdo-images.com/a.png"/></item>
<item rank="1" id="17"><name value="Observatory"/><yearpublished value="2026"/></item></items>"""
DETAIL=b"""<items><item type="boardgame" id="17"><name type="alternate" value="Alt"/><name type="primary" value="Observatory"/>
<yearpublished value="2026"/><minplayers value="1"/><maxplayers value="4"/><minplaytime value="30"/><maxplaytime value="60"/>
<minage value="12"/><thumbnail>https://cf.geekdo-images.com/real.png</thumbnail><description>Explore &amp; discover.</description>
<link type="boardgamecategory" value="Adventure"/><link type="boardgamemechanic" value="Dice Rolling"/>
<statistics><ratings><average value="8.43"/><averageweight value="2.67"/><ranks><rank name="boardgame" value="42"/></ranks></ratings></statistics></item>
<item id="42"><name type="primary" value="Harbor"/></item></items>"""

class BoardGamesTest(unittest.TestCase):
    def test_api_parse_and_bounded_authorized_requests(self):
        with patch.object(b,"fetch",side_effect=[HOT,DETAIL]) as fetch:
            hot=b.hot("private-token")
            self.assertEqual([x.id for x in hot],[17,42])
            self.assertEqual(hot[1].year,2024)
            self.assertEqual(fetch.call_args_list[0].args[0],"https://boardgamegeek.com/xmlapi2/hot?type=boardgame")
            self.assertEqual(fetch.call_args_list[0].args[1],"private-token")
            games=b.details("private-token",[17,42])
            g=games[17]
            self.assertEqual((g.title,g.players,g.duration,g.rating,g.weight,g.rank,g.age),
                             ("Observatory","1–4","30–60 min",8.43,2.67,42,12))
            self.assertEqual(g.description,"Explore & discover.")
            self.assertEqual(g.categories,("Adventure",))
            self.assertEqual(g.mechanisms,("Dice Rolling",))
            self.assertIsNone(games[42].rating)
            self.assertNotIn("thumb",b.public_game(g,{}))
            with self.assertRaises(ValueError):b.details("private-token",list(range(1,22)))
            with self.assertRaises(ValueError):b.hot("")
            self.assertEqual(fetch.call_count,2)
        with self.assertRaises(ValueError):b.parse_hot(ET.fromstring(HOT.replace(b'rank="2"',b'rank="3"')))
        for x in ("http://cf.geekdo-images.com/x","https://cf.geekdo-images.com.evil.test/x","https://127.0.0.1/x"):
            self.assertEqual(b.thumb_url(x),"")
        with patch.object(b,"fetch",return_value=b'<!DOCTYPE x [<!ENTITY x "x">]><items/>'):
            with self.assertRaises(ValueError):b.hot("private-token")

    def test_import_and_secrets(self):
        text="https://boardgamegeek.com/boardgame/42/harbor | Harbor\n17"
        games=b.imports(text)
        self.assertEqual([(g.id,g.title) for g in games],[(42,"Harbor"),(17,"Hra #17")])
        for bad in ["https://evil.test/boardgame/42/x","1\n1","\n".join(map(str,range(1,52))),"https://boardgamegeek.com@evil.test/boardgame/17"]:
            with self.assertRaises(ValueError):b.imports(bad)
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json"
            merge(path,{"boardgames.token":"private-test-token","boardgames.bestsellers":text,"boardgames.imported_at":123})
            cfg=load_config(path)
            self.assertEqual(cfg.boardgames.bestsellers,text)
            self.assertEqual(cfg.boardgames.imported_at,123)
            out=admin.settings(path)
            self.assertIn("boardgames.token",out["configured"])
            self.assertNotIn("private-test-token",json.dumps(out))
            with self.assertRaises(ValueError):admin.validate({"display.views":[25],"display.start_view":25,"boardgames.bestsellers":"evil"})

    def test_old_full_menu_and_deliberately_hidden(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json";old=[i for i in c.DEFAULT_ORDER if i not in (c.VIEW_BGG,c.VIEW_CHESS,c.VIEW_SOKOBAN,c.VIEW_TIMELAPSE,c.VIEW_LAN,c.VIEW_COMICS)]
            merge(path,{"display.views":old,"display.menu_version":5})
            self.assertEqual(load_config(path).display.views,c.DEFAULT_ORDER)
            merge(path,{"display.views":[19,8],"display.menu_version":5})
            self.assertEqual(load_config(path).display.views,[19,8])
            merge(path,{"display.views":old,"display.menu_version":c.MENU_VERSION})
            self.assertNotIn(c.VIEW_BGG,load_config(path).display.views)

    def test_no_token_does_not_fetch_and_import_survives(self):
        s=AppState();cfg=BoardGamesConfig(bestsellers="42 | Harbor\n17",imported_at=123)
        with patch.object(b,"fetch") as fetch:
            b.run(cfg,s)
            fetch.assert_not_called()
        self.assertEqual(s.bgg_lists,[[],[42,17]])
        self.assertFalse(s.bgg_configured)
        self.assertEqual(s.bgg_imported_at,123)
        self.assertEqual(s.bgg_games[42].title,"Harbor")
        self.assertTrue(b.request(s,42))
        self.assertFalse(s.bgg_pending)

    def test_title_import_snapshot_no_fabricated_bgg_id(self):
        text, games = b.prepare_import("1. Harbor Town\n2. Evergreen Falls", True)
        self.assertEqual(text,"title: Harbor Town\ntitle: Evergreen Falls")
        self.assertEqual([x.title for x in games],["Harbor Town","Evergreen Falls"])
        self.assertTrue(all(g.local_title and g.id<0 and g.rating is None for g in games))
        self.assertEqual([g.id for g in b.imports(text)],[g.id for g in games])
        self.assertIn("q=Harbor+Town",b.game_url(games[0]))
        self.assertNotIn("/thing/",b.game_url(games[0]))
        self.assertIn("/thing/42",b.game_url(b.imports("42 | Harbor")[0]))
        with self.assertRaises(ValueError):b.prepare_import("1. Harbor\n2. harbor",True)
        with self.assertRaises(ValueError):b.prepare_import("only title",False)
        s=AppState();cfg=BoardGamesConfig(hotness=text,hotness_imported_at=123,bestsellers="42 | Other",imported_at=456)
        with patch.object(b,"fetch") as fetch:
            b.run(cfg,s)
            fetch.assert_not_called()
        self.assertEqual(s.bgg_lists[0],[g.id for g in games])
        self.assertEqual(s.bgg_lists[1],[42])
        self.assertTrue(s.bgg_hot_manual)
        self.assertEqual(s.bgg_at,123)
        s.bgg_configured=True
        self.assertTrue(b.request(s,games[0].id))
        self.assertFalse(s.bgg_pending)

    def test_worker_simulation(self):
        s=AppState();cfg=BoardGamesConfig(token="private-test-token",bestsellers="42 | Harbor\n17",imported_at=123)
        # One independent service pass against recorded XML fixtures, no fake live claims.
        with patch.object(b,"fetch",side_effect=[HOT,DETAIL]),patch.object(b,"cover",return_value=None),patch.object(s.stop_event,"wait",return_value=False),patch.object(s.bgg_wake,"wait",side_effect=lambda _:s.stop_event.set()):
            b.run(cfg,s)
        self.assertEqual(s.bgg_lists,[[17,42],[42,17]])
        self.assertEqual(s.bgg_games[17].rating,8.43)
        self.assertEqual(s.bgg_status,"OK")
        self.assertTrue(s.bgg_at>0)

    def test_native_tabs_pagination_detail_and_portal_independence(self):
        s=AppState();_populate_demo_state(s)
        ui=UIController(DisplayConfig(),s);ui.switch_to_view(c.VIEW_BGG)
        normal=ui.render();ui.handle_event(TouchEvent("tap",250,25));ui.render()
        self.assertEqual(s.bgg_tab,1)
        ui.handle_event(TouchEvent("swipe_left",240,150));ui.render()
        self.assertEqual(s.bgg_page,1)
        first=next(h for h in ui.hits if h.action=="bgg_open")
        ui.handle_event(TouchEvent("tap",160,(first.y0+first.y1)//2))
        self.assertEqual(s.bgg_selected,first.payload)
        detail=ui.render()
        self.assertNotEqual(normal.tobytes(),detail.tobytes())
        ui.handle_event(TouchEvent("tap",440,25))
        qr=ui.render()
        self.assertNotEqual(detail.tobytes(),qr.tobytes())
        other=s.bgg_lists[0][0]
        portal.command(s,c.VIEW_BGG,{"action":"details","id":other})
        self.assertEqual(s.bgg_selected,first.payload)
        with self.assertRaises(web.HTTPNotFound):portal.command(s,c.VIEW_BGG,{"action":"details","id":999})
        ui.handle_event(TouchEvent("tap",49,25))
        self.assertIsNone(s.bgg_selected)
        self.assertEqual(ui.render().size,(480,320))
