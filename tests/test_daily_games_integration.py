"""Three new game views coexist with old stable view IDs and a usable launcher."""
from pathlib import Path
import tempfile
import unittest

from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig, load_config, merge
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController

OLD_DEFAULT = [19,3,20,7,21,18,4,16,8,9,10,11,13,12,14,17,0,1,28,5,29,24,6,23,22,15,25,26,27,30,31]

class AllDailyGames(unittest.TestCase):
    def test_v12_menu_reaches_all_new_views_without_offscreen_tiles(self):
        self.assertEqual((c.VIEW_TV,c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM),(31,32,33,34))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"config.json"
            merge(path,{"display.views":OLD_DEFAULT,"display.menu_version":12})
            cfg=load_config(path).display
            self.assertEqual(cfg.views,c.DEFAULT_ORDER)
            self.assertTrue(all(0<len(views)<=8 for _,views in c.app_pages(cfg.views)))
            self.assertEqual(set(cfg.views),set(OLD_DEFAULT)|{32,33,34})
            self.assertEqual(cfg.favorites,list(c.DEFAULT_FAVORITES))
            state=AppState();ui=UIController(cfg,state);state.launcher_open=True
            launched=set()
            for page in range(len(c.app_pages(cfg.views))):
                state.launcher_page=page;state.bump();ui.render()
                tiles=[h for h in ui.hits if h.action=="goto"]
                for h in tiles:
                    self.assertTrue(0<=h.x0<h.x1<=480 and 0<=h.y0<h.y1<=320, (h.payload,h.x0,h.y0,h.x1,h.y1))
                    launched.add(h.payload)
            self.assertEqual(launched,set(cfg.views))
            # Deliberately reduced menu remains as configured.
            merge(path,{"display.views":[c.VIEW_HOME,c.VIEW_SOKOBAN],"display.menu_version":12})
            self.assertEqual(load_config(path).display.views,[c.VIEW_HOME,c.VIEW_SOKOBAN])

    def test_game_sessions_remain_independent_with_shared_portal_state(self):
        s=AppState()
        p=portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER)["parking"]
        h=portal.overview(s,c.VIEW_HASHI,c.DEFAULT_ORDER)["hashi"]
        self.assertEqual(p["moves"],0);self.assertEqual(h["moves"],0)
        s.parking.command("cell",p["cars"][0]["cells"][0])
        self.assertEqual(portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER)["parking"]["selected"],0)
        self.assertIsNone(portal.overview(s,c.VIEW_HASHI,c.DEFAULT_ORDER)["hashi"]["selected"])
        s.hashi.command("island",h["islands"][0]["cell"])
        self.assertEqual(portal.overview(s,c.VIEW_HASHI,c.DEFAULT_ORDER)["hashi"]["selected"],h["islands"][0]["cell"])
        self.assertEqual(portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER)["parking"]["selected"],0)
        ui=UIController(DisplayConfig(),s)
        s.nonogram.command("cell",0)
        self.assertEqual(portal.overview(s,c.VIEW_NONOGRAM,c.DEFAULT_ORDER)["nonogram"]["cells"][0],1)
        self.assertEqual(portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER)["parking"]["selected"],0)
        for vid in (c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM):
            ui.switch_to_view(vid)
            self.assertEqual(ui.render().size,(480,320))
