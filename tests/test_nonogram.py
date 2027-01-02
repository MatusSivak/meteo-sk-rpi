import json
from datetime import date,timedelta
from pathlib import Path
import tempfile
import unittest
from aiohttp import web
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig,load_config,merge
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import nonogram as n
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController
from tools.generate_nonogram import canonical

class NonogramTest(unittest.TestCase):
    def session(self,day=date(2027,1,4)):
        s=n.Session(lambda:day);s.ensure_today();return s
    def test_exact_unique_original_catalog(self):
        masks=n.catalog();self.assertEqual(len(masks),364)
        self.assertEqual(len(set(map(canonical,masks))),364)
        for mask in masks:
            self.assertTrue(0<mask<1<<25)
            self.assertEqual(n.solve(*n.mask_clues(mask)),[mask])
        self.assertEqual(n.daily(n.START),n.daily(n.START+timedelta(days=364)))
        self.assertNotEqual(n.daily(n.START),n.daily(n.START+timedelta(days=1)))
    def test_clues_and_ambiguous(self):
        self.assertEqual(n.clues([1,0,1,1,0]),(1,2))
        self.assertEqual(n.clues([0]*5),())
        self.assertEqual(len(n.solve(((1,),)*5,((1,),)*5)),2)
    def test_modes_and_undo(self):
        s=self.session()
        s.command("cell",0);self.assertEqual(s.cells[0],1)
        s.command("mode",2);s.command("cell",0);self.assertEqual(s.cells[0],2)
        s.command("undo");self.assertEqual(s.cells[0],1)
        s.command("cell",0);s.command("cell",0);self.assertEqual(s.cells[0],0)
        s.command("reset");self.assertEqual(s.mode,1);self.assertFalse(any(s.cells))
    def test_persistence_records_rollover_and_corruption(self):
        day=[date(2027,1,4)]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"n.json"
            s=n.Session(lambda:day[0]);s.attach(path)
            def complete(s):
                for i in range(25):
                    if s.puzzle>>i&1:s.command("cell",i)
            complete(s);self.assertTrue(s.done);self.assertEqual(s.snapshot()["streak"],1)
            t=n.Session(lambda:day[0]);t.attach(path);self.assertTrue(t.done)
            t.command("undo");self.assertFalse(t.done);self.assertEqual(t.snapshot()["solved"],1)
            t.command("reset");self.assertEqual(t.snapshot()["moves"],0)
            day[0]+=timedelta(days=1);t.ensure_today();complete(t)
            self.assertEqual(t.snapshot()["streak"],2)
            path.write_text(json.dumps({"date":day[0].isoformat(),"moves":[[99,1]],"records":{"bad":0}}))
            t=n.Session(lambda:day[0]);t.attach(path)
            self.assertEqual(t.snapshot()["moves"],0);self.assertFalse(t.records)
    def test_native_complete_touch_and_portal(self):
        app=AppState();app.nonogram=self.session()
        ui=UIController(DisplayConfig(),app);ui.switch_to_view(c.VIEW_NONOGRAM)
        self.assertEqual(ui.render().size,(480,320))
        for i in range(25):
            if app.nonogram.puzzle>>i&1:
                ui.render()
                h=next(h for h in ui.hits if h.action=="nonogram" and h.payload[:2]==("cell",i))
                ui.handle_event(TouchEvent("tap",(h.x0+h.x1)//2,(h.y0+h.y1)//2))
        self.assertTrue(app.nonogram.done)
        p=portal.overview(app,c.VIEW_NONOGRAM,c.DEFAULT_ORDER)["nonogram"]
        self.assertNotIn("solution",p);self.assertNotIn("puzzle",p)
        cmd={"action":"nonogram","kind":"reset","id":p["id"],"revision":p["revision"]}
        portal.command(app,c.VIEW_NONOGRAM,cmd);self.assertFalse(app.nonogram.done)
        with self.assertRaises(web.HTTPConflict):portal.command(app,c.VIEW_NONOGRAM,cmd)
        cmd["revision"]=app.nonogram.snapshot()["revision"]
        for kind,val in (("cell",True),("cell",25),("mode",3),("bad",0)):
            with self.assertRaises(web.HTTPBadRequest):portal.command(app,c.VIEW_NONOGRAM,dict(cmd,kind=kind,value=val))
    def test_menu_migration_and_hidden(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json";old=[v for v in c.DEFAULT_ORDER if v!=c.VIEW_NONOGRAM]
            merge(path,{"display.views":old,"display.menu_version":12})
            self.assertIn(c.VIEW_NONOGRAM,load_config(path).display.views)
            merge(path,{"display.views":[c.VIEW_HOME,c.VIEW_CHESS],"display.menu_version":12})
            self.assertNotIn(c.VIEW_NONOGRAM,load_config(path).display.views)
