"""Original puzzle catalog, legal play, local persistence, touch and portal parity."""
from collections import deque
from datetime import date,timedelta
from pathlib import Path
import tempfile
import unittest

from aiohttp import web
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig, load_config, merge
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import sokoban as sk
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController

def solution(session):
    start=(session.start_boxes,session.start_player)
    q=deque([(start,"")]);seen={start}
    while q:
        (boxes,p),path=q.popleft()
        if boxes==session.goals:return path
        for direction in sk.DIRECTIONS:
            moved=sk.step(session.walk,boxes,p,direction)
            if moved is not None and moved not in seen:
                seen.add(moved);q.append((moved,path+direction))
    raise AssertionError("Unsolvable")

class SokobanTest(unittest.TestCase):
    def session(self,day=sk.START):
        s=sk.Session(lambda:day);s.ensure_today();return s

    def test_catalog_all(self):
        levels=sk.catalog()
        self.assertEqual(len(levels),364)
        self.assertEqual(len({layout for layout,_ in levels}),364)
        # Recompute optimal moves via the forward solver;
        # start from each shipped layout rather than trusting its metadata.
        from tools.generate_sokoban import solve
        for index,(layout,opt) in enumerate(levels):
            self.assertEqual(len(layout),49)
            self.assertEqual(sum(layout.count(x) for x in "@+"),1)
            walk,goals,boxes,p=sk.unpack(layout)
            self.assertEqual(len(boxes),len(goals));self.assertNotEqual(boxes,goals)
            self.assertTrue(all(0<i//7<6 and 0<i%7<6 for i in walk))
            self.assertEqual(solve(walk,goals,boxes,p),opt,index)
            self.assertTrue((8<=opt<=17) if index%7<2 else (18<=opt<=30) if index%7<4 else (31<=opt<=80))
            self.assertEqual(sk.daily(sk.START+timedelta(days=index)),(layout,opt))

    def test_move_push_block_and_walk(self):
        walk,goals,boxes,p=sk.unpack("#######"+"#     #"+"# .   #"+"# $   #"+"# @ $ #"+"#   . #"+"#######")
        self.assertIsNone(sk.step(walk,boxes,p,"?"))
        moved=sk.step(walk,boxes,p,"u")
        self.assertEqual(moved,(frozenset({16,32}),23))
        self.assertIsNone(sk.step(walk,boxes,8,"l"))
        path=sk.walking_path(walk,boxes,p,39)
        self.assertIsNotNone(path)
        self.assertTrue(all(sk.step(walk,boxes,p,d) is not None for d in path[:1]))
        self.assertIsNone(sk.walking_path(walk,boxes,p,32))

    def test_play_undo_and_records(self):
        s=self.session()
        moves=solution(s)
        self.assertEqual(len(moves),s.optimal)
        initial=s.snapshot()
        for d in moves:s.command("move",d)
        done=s.snapshot();self.assertTrue(done["done"]);self.assertEqual(done["best"],s.optimal)
        self.assertEqual(done["streak"],1)
        s.command("undo")
        self.assertFalse(s.done);self.assertEqual(len(s.moves),s.optimal-1)
        s.command("reset")
        self.assertEqual(s.snapshot()["boxes"],initial["boxes"])
        self.assertEqual(s.snapshot()["best"],s.optimal)

    def test_persistence_midnight_and_corruption(self):
        clock=[sk.START]
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"sokoban.json"
            s=sk.Session(lambda:clock[0]);s.attach(path)
            moves=solution(s)
            for d in moves[:3]:s.command("move",d)
            restored=sk.Session(lambda:clock[0]);restored.attach(path)
            self.assertEqual(restored.moves,moves[:3])
            self.assertEqual(restored.boxes,s.boxes)
            for d in moves[3:]:restored.command("move",d)
            self.assertTrue(restored.done)
            clock[0]+=timedelta(days=1)
            self.assertEqual(restored.snapshot()["moves"],0)
            self.assertEqual(restored.snapshot()["streak"],1)
            for d in solution(restored):restored.command("move",d)
            self.assertEqual(restored.snapshot()["streak"],2)
            again=sk.Session(lambda:clock[0]);again.attach(path)
            self.assertTrue(again.done);self.assertEqual(again.snapshot()["solved"],2)
            path.write_text('broken')
            again=sk.Session(lambda:clock[0]);again.attach(path)
            self.assertFalse(again.done);self.assertEqual(again.moves,"")

    def test_touch_and_portal(self):
        app=AppState();app.sokoban=self.session()
        ui=UIController(DisplayConfig(),app);ui.switch_to_view(c.VIEW_SOKOBAN)
        original=ui.render().tobytes()
        moves=solution(app.sokoban)
        for d in moves:
            ui.render()
            hit=next(h for h in ui.hits if h.action=="sokoban" and h.payload[:2]==("move",d))
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
        self.assertTrue(app.sokoban.done)
        self.assertNotEqual(original,ui.render().tobytes())
        p=portal.overview(app,c.VIEW_SOKOBAN,c.DEFAULT_ORDER)["sokoban"]
        payload={"action":"sokoban","kind":"reset","id":p["id"],"revision":p["revision"]}
        portal.command(app,c.VIEW_SOKOBAN,payload)
        self.assertFalse(app.sokoban.done);self.assertEqual(app.view_id,c.VIEW_SOKOBAN)
        with self.assertRaises(web.HTTPConflict):portal.command(app,c.VIEW_SOKOBAN,payload)
        p=app.sokoban.snapshot()
        with self.assertRaises(web.HTTPBadRequest):
            portal.command(app,c.VIEW_SOKOBAN,dict(payload,revision=p["revision"],kind="move",value=[]))

    def test_menu_migration(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json";old=[i for i in c.DEFAULT_ORDER if i not in (c.VIEW_SOKOBAN,c.VIEW_TIMELAPSE,c.VIEW_LAN,c.VIEW_COMICS,c.VIEW_TV,c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM)]
            merge(path,{"display.views":old,"display.menu_version":7})
            self.assertEqual(load_config(path).display.views,c.DEFAULT_ORDER)
            merge(path,{"display.views":[c.VIEW_HOME,c.VIEW_CHESS],"display.menu_version":7})
            self.assertNotIn(c.VIEW_SOKOBAN,load_config(path).display.views)
