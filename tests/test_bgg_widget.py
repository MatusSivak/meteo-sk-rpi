"""Cover-first BGG widget: correct saved rank and exact official-page QR."""
import unittest
from unittest.mock import patch
from PIL import Image
from meteo_sk import constants as c, portal
from meteo_sk.config import BoardGamesConfig, DisplayConfig
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import boardgames as b
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController


class BoardGameWidgetTest(unittest.TestCase):
    def test_native_live_source_always_accessible_from_saved_list(self):
        s=AppState()
        cfg=BoardGamesConfig(hotness='42 | Harbor\n17 | Observatory',hotness_imported_at=123,
                             bestsellers='17 | Observatory\n42 | Harbor',imported_at=456)
        with patch.object(b,'fetch') as fetch:
            b.run(cfg,s)
            fetch.assert_not_called()
        for ident in (42,17):s.bgg_covers[ident]=Image.new('RGB',(90,130),'#745135')
        from meteo_sk.ui.views.boardgames_view import render_boardgames
        for tab,source in ((0,b.HOT_URL),(1,b.BEST_URL)):
            s.bgg_tab=tab;ids=list(s.bgg_lists[tab]);hits=[]
            canvas=Image.new('RGBA',(480,320));render_boardgames(canvas,s,hits)
            self.assertEqual([x.payload for x in hits if x.action=='bgg_open'],ids)
            s.bgg_source_qr=True
            with patch('meteo_sk.ui.views.boardgames_view.qr') as qr:
                render_boardgames(canvas,s,[])
                self.assertEqual(qr.call_args.args[1],source)
            self.assertEqual(s.bgg_lists[tab],ids)
            s.bgg_source_qr=False
            data=portal.overview(s,c.VIEW_BGG,c.DEFAULT_ORDER)
            self.assertEqual([g['id'] for g in data['boardgames'][tab]],ids)
            self.assertTrue(all(g['cover'] for g in data['boardgames'][tab]))
            self.assertTrue(all(g['link']==f"https://boardgamegeek.com/thing/{g['id']}" for g in data['boardgames'][tab]))
        self.assertTrue(s.bgg_hot_manual)
        self.assertEqual((s.bgg_at,s.bgg_imported_at),(123,456))
