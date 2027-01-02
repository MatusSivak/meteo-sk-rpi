"""Standard chess rules, puzzle state, persistence, real touch actions and private API."""
import tempfile,time,json
import unittest
from pathlib import Path
from unittest.mock import patch
from aiohttp import web
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig,load_config,merge
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import chess_puzzle as ch
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController

SAMPLE={"puzzle":{"id":"fixture","rating":1200,"solution":["e2e4","e7e5","g1f3"],"themes":["opening"],"fen":ch.START}}
FOOL={"puzzle":{"id":"mate","rating":900,"solution":["d8h4"],"fen":"rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2","lastMove":"g2g4"}}

class ChessTest(unittest.TestCase):
    def test_start_and_special_moves(self):
        p=ch.fen(ch.START)
        self.assertEqual(len(ch.legal(p)),20)
        p=ch.apply(p,"e2e4");self.assertEqual(p.ep,ch.square("e3"))
        self.assertEqual(p.board[ch.square("e4")],"P")
        castle=ch.fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
        self.assertIn("e1g1",[ch.uci(m) for m in ch.legal(castle)])
        p=ch.apply(castle,"e1g1")
        self.assertEqual((p.board[ch.square("g1")],p.board[ch.square("f1")]),("K","R"))
        self.assertEqual(p.castles,"kq")
        en=ch.fen("k7/8/8/3pP3/8/8/8/7K w - d6 0 1")
        p=ch.apply(en,"e5d6");self.assertFalse(p.board[ch.square("d5")])
        pin=ch.fen("4k3/8/8/r4pPK/8/8/8/8 w - f6 0 1")
        self.assertNotIn("g5f6",[ch.uci(m) for m in ch.legal(pin)])
        promotion=ch.fen("k7/6P1/8/8/8/8/8/7K w - - 0 1")
        self.assertEqual({m[2] for m in ch.legal(promotion) if m[0]==ch.square("g7")},set("qrbn"))
        self.assertEqual(ch.apply(promotion,"g7g8n").board[ch.square("g8")],"N")

    def test_pgn_fallback_and_mate(self):
        p,last=ch.pgn_position("1. f3 e5 2. g4",2)
        q=ch.puzzle(FOOL)
        self.assertEqual(p,q.positions[0]);self.assertEqual(last,"g2g4")
        q2=ch.puzzle({"game":{"pgn":"f3 e5 g4"},"puzzle":{"id":"old","rating":900,"initialPly":2,"solution":["d8h4"]}})
        self.assertEqual(q2.positions,q.positions)
        self.assertTrue(ch.checked(q.positions[-1],True))
        self.assertEqual(ch.legal(q.positions[-1]),())
        with self.assertRaises(ValueError):ch.puzzle({"puzzle":{**SAMPLE["puzzle"],"solution":["e2e5"]}})

    def test_taps_hint_reveal_reset_and_persist(self):
        p=ch.puzzle(SAMPLE);s=ch.Session();s.load(p)
        s.command("square",ch.square("d2"));s.command("square",ch.square("d4"))
        self.assertEqual(s.mistakes,1);self.assertEqual(s.ply,0)
        s.command("hint");self.assertEqual(s.snapshot()["hint"],[ch.square("e2")])
        s.command("hint");self.assertEqual(s.snapshot()["hint"],[ch.square("e2"),ch.square("e4")])
        s.command("square",ch.square("e2"));s.command("square",ch.square("e4"))
        self.assertEqual(s.ply,2);self.assertEqual(s.pos.board[ch.square("e5")],"p")
        saved=s.progress();again=ch.Session();again.load(p,saved)
        self.assertEqual(again.ply,2)
        again.command("square",ch.square("g1"));again.command("square",ch.square("f3"))
        self.assertTrue(again.done);self.assertFalse(again.revealed)
        again.command("reset");self.assertFalse(again.done);self.assertEqual(again.mistakes,0)
        again.command("reveal");again.command("reveal")
        self.assertTrue(again.done);self.assertTrue(again.revealed)
        self.assertNotIn("moves",again.snapshot())
        self.assertNotIn("solution",again.snapshot())
        changed=ch.puzzle({**SAMPLE,"puzzle":{**SAMPLE["puzzle"],"id":"new"}})
        again.load(changed);self.assertEqual(again.ply,0)

    def test_promotion_choice(self):
        p=ch.puzzle({"puzzle":{"id":"promo","rating":1000,"solution":["g7g8n"],"fen":"k7/6P1/8/8/8/8/8/7K w - - 0 1"}})
        s=ch.Session();s.load(p);s.command("square",ch.square("g7"));s.command("square",ch.square("g8"))
        self.assertEqual(set(s.snapshot()["promotions"]),set("qrbn"))
        s.command("promote","n");self.assertTrue(s.done);self.assertEqual(s.pos.board[ch.square("g8")],"N")

    def test_actual_native_and_shared_portal_revision(self):
        app=AppState();app.chess.load(ch.puzzle(FOOL))
        ui=UIController(DisplayConfig(),app);ui.switch_to_view(c.VIEW_CHESS)
        img=ui.render();self.assertEqual(img.size,(480,320))
        for square in ["d8","h4"]:
            hit=next(h for h in ui.hits if h.action=="chess" and h.payload==("square",ch.square(square)))
            ui.handle_event(TouchEvent("tap",(hit.x0+hit.x1)//2,(hit.y0+hit.y1)//2));ui.render()
        self.assertTrue(app.chess.done);self.assertNotEqual(img.tobytes(),ui.render().tobytes())
        d=portal.overview(app,c.VIEW_CHESS,c.DEFAULT_ORDER)["chess"]
        portal.command(app,c.VIEW_CHESS,{"action":"chess","kind":"reset","id":d["id"],"revision":d["revision"]})
        self.assertFalse(app.chess.done)
        with self.assertRaises(web.HTTPConflict):portal.command(app,c.VIEW_CHESS,{"action":"chess","kind":"reveal","id":d["id"],"revision":d["revision"]})
        self.assertEqual(app.view_id,c.VIEW_CHESS)

    def test_cache_worker_offline(self):
        app=AppState()
        p=ch.puzzle(SAMPLE,123.0);s=ch.Session();s.load(p);s.command("reveal")
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"chess.json"
            path.write_text(json.dumps({"raw":p.raw,"at":123,"progress":s.progress()}))
            with patch.object(ch,"fetch_daily",side_effect=OSError),patch.object(app.chess_wake,"wait",side_effect=lambda _:app.stop_event.set()):
                ch.run(app,path)
            self.assertEqual(app.chess.ply,2);self.assertTrue(app.chess.revealed)
            self.assertIn("Offline",app.chess.error)
            self.assertEqual(json.loads(path.read_text())["progress"]["ply"],2)

    def test_menu_migration(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json";old=[i for i in c.DEFAULT_ORDER if i not in (c.VIEW_CHESS,c.VIEW_SOKOBAN,c.VIEW_TIMELAPSE,c.VIEW_LAN,c.VIEW_COMICS,c.VIEW_TV,c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM)]
            merge(path,{"display.views":old,"display.menu_version":6})
            self.assertEqual(load_config(path).display.views,c.DEFAULT_ORDER)
            merge(path,{"display.views":[c.VIEW_HOME,c.VIEW_BGG],"display.menu_version":6})
            self.assertNotIn(c.VIEW_CHESS,load_config(path).display.views)
