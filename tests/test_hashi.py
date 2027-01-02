import json
from datetime import date,timedelta
from pathlib import Path
import tempfile
import unittest
from aiohttp import web
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig,load_config,merge
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import hashi
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController
from tools.generate_hashi import solve


def solution(session):
    session.ensure_today()
    return solve(session.nodes,1)[0]


def play(session):
    for (a,b), count in zip(session.edges, solution(session)):
        for _ in range(count):
            session.command('island',a);session.command('island',b)


class HashiTest(unittest.TestCase):
    def session(self,day=date(2027,1,4)):
        s=hashi.Session(lambda:day);s.ensure_today();return s

    def test_entire_original_catalog_has_unique_connected_solutions(self):
        catalog=hashi.catalog()
        self.assertEqual(len(catalog),364)
        self.assertEqual(len(set(catalog)),364)
        for idx,puzzle in enumerate(catalog):
            nodes=dict(puzzle);self.assertEqual(len(nodes),len(puzzle))
            self.assertTrue(all(0<=i<49 and 1<=n<=8 for i,n in puzzle))
            solutions=solve(nodes)
            self.assertEqual(len(solutions),1,(idx,puzzle,solutions))
            edges=hashi.edges_for(nodes);vals=solutions[0]
            self.assertTrue(hashi.connected(nodes,edges,vals))
            for i,n in puzzle:self.assertEqual(sum(v for e,v in zip(edges,vals) if i in e),n)
            for e,v in zip(edges,vals):
                self.assertFalse(any(w and v and hashi.crossing(e,f) for f,w in zip(edges,vals)))
            # Target counts vary through the week, with accessible Mon/Tue.
            self.assertIn(len(nodes),range(8,11) if idx%7<2 else range(11,14) if idx%7<4 else range(14,18))
        self.assertEqual(hashi.daily(hashi.START),hashi.daily(hashi.START+timedelta(days=364)))
        self.assertNotEqual(hashi.daily(hashi.START),hashi.daily(hashi.START+timedelta(days=1)))

    def test_geometry_and_crossing_guard(self):
        self.assertEqual(hashi.edges_for({0,2,4}),((0,2),(2,4)))
        self.assertTrue(hashi.crossing((21,27),(3,45)))
        self.assertFalse(hashi.crossing((0,6),(0,42)))
        s=self.session();s.nodes={3:2,45:2,21:2,27:2};s.edges=hashi.edges_for(s.nodes)
        s.cross=tuple(tuple(j for j,f in enumerate(s.edges) if hashi.crossing(e,f)) for e in s.edges);s.reset()
        s.command('island',3);s.command('island',45)
        self.assertEqual(sum(s.values),1)
        s.command('island',21);s.command('island',27)
        self.assertEqual(sum(s.values),1);self.assertIn('krížiť',s.message)

    def test_cycle_degree_one_can_remove_and_connected_required(self):
        s=self.session();s.nodes={0:1,2:1,14:1,16:1}
        s.edges=hashi.edges_for(s.nodes);s.cross=tuple(() for _ in s.edges);s.reset()
        for a,b in ((0,2),(14,16)):
            s.command('island',a);s.command('island',b)
        self.assertEqual(s.degrees(),s.nodes);self.assertFalse(s.done)
        self.assertIn('nie sú prepojené',s.message)
        s.command('island',0);s.command('island',2)
        self.assertEqual(s.degrees()[0],0)
        s.command('undo');self.assertEqual(s.degrees()[0],1)
        self.assertFalse(s.done)

    def test_solve_persist_undo_records_streak_rollover_and_corruption(self):
        day=[date(2027,1,4)]
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'hashi.json'
            s=hashi.Session(lambda:day[0]);s.attach(path);play(s)
            self.assertTrue(s.done);self.assertEqual(s.snapshot()['streak'],1)
            self.assertEqual(s.snapshot()['best'],sum(solution(s)))
            clone=hashi.Session(lambda:day[0]);clone.attach(path)
            self.assertTrue(clone.done);self.assertEqual(clone.snapshot()['best'],s.snapshot()['best'])
            clone.command('undo');self.assertFalse(clone.done);self.assertEqual(clone.snapshot()['solved'],1)
            clone.command('reset');self.assertEqual(sum(clone.values),0)
            day[0]+=timedelta(days=1);self.assertEqual(clone.snapshot()['moves'],0);self.assertNotEqual(s.day,day[0])
            play(clone);self.assertEqual(clone.snapshot()['streak'],2)
            bad={'date':day[0].isoformat(),'moves':[[999,1]],'records':{'bad':0}}
            path.write_text(json.dumps(bad));clone=hashi.Session(lambda:day[0]);clone.attach(path)
            self.assertEqual(clone.snapshot()['moves'],0);self.assertFalse(clone.records)

    def test_native_actual_touch_and_portal(self):
        app=AppState();app.hashi=self.session();ui=UIController(DisplayConfig(),app);ui.switch_to_view(c.VIEW_HASHI)
        self.assertEqual(ui.render().size,(480,320));want=solution(app.hashi)
        for (a,b),count in zip(app.hashi.edges,want):
            for _ in range(count):
                for cell in (a,b):
                    ui.render();hit=next(h for h in ui.hits if h.action=='hashi' and h.payload[:2]==('island',cell))
                    ui.handle_event(TouchEvent('tap',(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2))
        self.assertTrue(app.hashi.done)
        p=portal.overview(app,c.VIEW_HASHI,c.DEFAULT_ORDER)['hashi'];self.assertNotIn('solution',p)
        cmd={'action':'hashi','kind':'reset','id':p['id'],'revision':p['revision']}
        portal.command(app,c.VIEW_HASHI,cmd);self.assertFalse(app.hashi.done)
        with self.assertRaises(web.HTTPConflict):portal.command(app,c.VIEW_HASHI,cmd)
        cmd['revision']=app.hashi.snapshot()['revision']
        with self.assertRaises(web.HTTPBadRequest):portal.command(app,c.VIEW_HASHI,dict(cmd,kind='island',value=[]))

    def test_menu_migration_and_hidden(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'config.json';old=[v for v in c.DEFAULT_ORDER if v!=c.VIEW_HASHI]
            merge(path,{'display.views':old,'display.menu_version':12})
            self.assertIn(c.VIEW_HASHI,load_config(path).display.views)
            merge(path,{'display.views':[c.VIEW_HOME,c.VIEW_CHESS],'display.menu_version':12})
            self.assertNotIn(c.VIEW_HASHI,load_config(path).display.views)
