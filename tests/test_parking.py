import datetime as dt
from pathlib import Path
import tempfile
import unittest
from aiohttp import web

from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig, load_config, merge
from meteo_sk.services import parking as pk
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController
from meteo_sk.hardware.touch import TouchEvent


def cell_for(spec,pos):
    return pk.cells(spec,pos)[0]


def cycle(session):
    for i,dest in pk.solve(session.specs,session.positions):
        session.command("cell",cell_for(session.specs[i],session.positions[i]))
        target=next(cell for cell,offset in session.targets().items() if offset==dest)
        session.command("cell",target)


class ParkingTest(unittest.TestCase):
    def setUp(self):
        self.day=dt.date(2027,1,4)
        self.s=pk.Session(lambda:self.day)
        self.s.ensure_today()

    def test_catalog_original_unique_and_weekly_difficulty(self):
        levels=pk.catalog()
        self.assertEqual(len(levels),364)
        self.assertEqual(len({(a,b) for a,b,n in levels}),364)
        for ix,(specs,positions,n) in enumerate(levels):
            self.assertEqual(specs[0],(True,2,2))
            self.assertEqual(len(pk.occupancy(specs,positions)),sum(spec[2] for spec in specs))
            self.assertFalse(pk.solved(positions))
            self.assertEqual(len(pk.solve(specs,positions)),n)
            self.assertEqual(n<=4 if ix%7<2 else 5<=n<=8 if ix%7<5 else n>=9,True)

    def test_blocked_slide_and_legal_target(self):
        specs=((True,2,2),(False,3,3))
        pos=(0,0)
        self.assertIsNone(pk.move(specs,pos,0,4))
        self.assertIsNone(pk.move(specs,pos,0,-1))
        self.assertIsNone(pk.move(specs,pos,0,True))
        self.assertEqual(pk.move(specs,pos,0,1),(1,0))
        self.assertEqual(pk.move(specs,pk.move(specs,pos,1,3),0,4),(4,3))
        initial=self.s.positions
        self.s.command("cell",-1)
        self.assertEqual(initial,self.s.positions)

    def test_solve_undo_reset_and_record(self):
        self.assertEqual(self.s.snapshot()["moves"],0)
        cycle(self.s)
        self.assertTrue(self.s.done)
        self.assertEqual(len(self.s.moves),self.s.optimal)
        p=self.s.snapshot()
        self.assertEqual(p["best"],p["optimal"])
        self.assertEqual(p["streak"],1)
        self.s.command("undo")
        self.assertFalse(self.s.done)
        self.s.command("reset")
        self.assertEqual(self.s.positions,self.s.start)
        self.assertEqual(self.s.snapshot()["moves"],0)
        self.assertEqual(self.s.snapshot()["best"],p["best"])
        self.day+=dt.timedelta(days=1)
        self.assertEqual(self.s.snapshot()["streak"],1)
        self.assertNotEqual(self.s.snapshot()["id"],p["id"])

    def test_persistence_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"parking.json"
            self.s.attach(path)
            solution=pk.solve(self.s.specs,self.s.positions)
            i,dest=solution[0]
            self.assertTrue(self.s.apply(i,dest))
            self.s.save()
            restored=pk.Session(lambda:self.day);restored.attach(path)
            self.assertEqual(restored.positions,self.s.positions)
            self.assertEqual(restored.moves,self.s.moves)
            self.assertTrue(restored.snapshot()["undo"])
            path.write_text('{"date":"2027-01-04","moves":[[0,100]]}')
            restored=pk.Session(lambda:self.day);restored.attach(path)
            self.assertEqual(restored.positions,restored.start)

    def test_native_web_actions_and_conflict(self):
        s=AppState();s.parking=self.s
        ui=UIController(DisplayConfig(),s);ui.switch_to_view(c.VIEW_PARKING)
        self.assertEqual(ui.render().size,(480,320))
        solution=pk.solve(self.s.specs,self.s.positions)
        for i,dest in solution:
            car=cell_for(self.s.specs[i],self.s.positions[i])
            hit=next(h for h in ui.hits if h.action=="parking" and h.payload[:2]==("cell",car))
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
            ui.render()
            target=next(cell for cell,offset in self.s.targets().items() if offset==dest)
            hit=next(h for h in ui.hits if h.action=="parking" and h.payload[:2]==("cell",target))
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
            ui.render()
        self.assertTrue(self.s.done)
        p=portal.overview(s,c.VIEW_PARKING,c.DEFAULT_ORDER)["parking"]
        payload=dict(action="parking",kind="reset",id=p["id"],revision=p["revision"])
        portal.command(s,c.VIEW_PARKING,payload)
        self.assertFalse(self.s.done)
        with self.assertRaises(web.HTTPConflict):portal.command(s,c.VIEW_PARKING,payload)
        payload.update(revision=self.s.snapshot()["revision"],kind="cell",value=True)
        with self.assertRaises(web.HTTPBadRequest):portal.command(s,c.VIEW_PARKING,payload)

    def test_menu_migration_and_native_tile(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"config.json"
            merge(p,{"display.views":[v for v in c.DEFAULT_ORDER if v!=c.VIEW_PARKING],"display.menu_version":12})
            self.assertIn(c.VIEW_PARKING,load_config(p).display.views)
            merge(p,{"display.views":[c.VIEW_HOME,c.VIEW_WEATHER],"display.menu_version":12})
            self.assertNotIn(c.VIEW_PARKING,load_config(p).display.views)
        self.assertTrue(all(len(page)<=8 for _,page in c.app_pages(c.DEFAULT_ORDER)))
