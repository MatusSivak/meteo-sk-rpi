import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from meteo_sk import admin, updates
from meteo_sk.constants import VIEW_FLIGHTS, VIEW_HOME, VIEW_TONIGHT
from meteo_sk.config import TrafficConfig, DisplayConfig, MediaConfig, load_config
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import tonight
from meteo_sk.services.commute import (
    BA,
    LOCAL_ROAD,
    R7,
    LOCAL,
    LIMIT,
    Trip,
    snapshot,
    departure,
    reserve,
    interval,
    best_route,
)
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController


class CommuteTest(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 1, 9, 8, 0, tzinfo=LOCAL)
        self.live = {
            r: Trip(duration, 1, 20, self.now.timestamp())
            for r, duration in [(BA, 32), (LOCAL_ROAD, 27), (R7, 21)]
        }

    def test_routing(self):
        trips = snapshot(self.live, self.now.timestamp())
        self.assertEqual(best_route(trips, "Rovinka"), R7)
        self.assertEqual(departure(TrafficConfig(), trips, self.now)[-1], "08:23")
        self.assertEqual(departure(TrafficConfig(destination="Rovinka"), trips, self.now)[-1], "08:34")
        self.assertEqual(departure(TrafficConfig(), trips, self.now.replace(minute=40))[-1], "Teraz")
        self.assertIn("Po", departure(TrafficConfig(), trips, self.now.replace(hour=13))[-1])
        self.assertIn("08:30", departure(TrafficConfig(), trips, self.now.replace(hour=13))[-1])

    def test_partial_or_mismatched_results(self):
        for timestamp in [None, self.now.timestamp() - 200]:
            self.live[R7] = Trip(30, None, 20, timestamp)
            trips = snapshot(self.live, self.now.timestamp())
            self.assertIsNone(trips[R7].at)
            self.assertIsNone(trips[LOCAL_ROAD].at)
            self.assertEqual(trips[BA].minutes, 32)
            self.assertEqual(best_route(trips, "Rovinka"), LOCAL_ROAD)

    def test_counter_and_intervals(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "usage"
            self.assertEqual(interval(self.now), 600)
            self.assertEqual(interval(self.now + dt.timedelta(days=1)), 1500)
            self.assertEqual(reserve(path, self.now.replace(hour=3), True), (0, False))
            self.assertEqual(reserve(path, self.now, False), (4, True))
            self.assertEqual(reserve(path, self.now, True), (4, False))
            self.assertEqual(reserve(path, self.now.replace(minute=6), False), (4, False))
            self.assertEqual(reserve(path, self.now.replace(minute=6), True), (8, True))
            record = json.loads(path.read_text())
            record["used"] = LIMIT
            path.write_text(json.dumps(record))
            self.assertEqual(reserve(path, self.now.replace(hour=9), True), (LIMIT, False))
            self.assertEqual(reserve(path, self.now.replace(month=2), False), (4, True))


class AppTest(unittest.TestCase):
    def test_apps(self):
        state = AppState(start_view=VIEW_HOME, start_auto_cycle=True)
        ui = UIController(DisplayConfig(start_apps=True), state)
        ui.render()
        self.assertTrue(state.launcher_open)
        ui.handle_event(TouchEvent("tap", 300, 270))
        self.assertEqual(state.view_id, VIEW_FLIGHTS)
        self.assertTrue(state.force_flight_refresh.is_set())
        self.assertFalse(state.auto_cycle)
        state.pending_app = VIEW_TONIGHT
        ui.tick()
        self.assertEqual(state.view_id, VIEW_TONIGHT)
        ui.render()
        ui.handle_event(TouchEvent("tap", 200, 24))
        self.assertEqual(state.tonight_tab, 1)
        self.assertEqual(ui.render().size, (480, 320))

    def test_old_full_menu_migrates_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            admin.merge(p, {"display.views": list(range(23)), "display.menu_version": 2})
            self.assertIn(VIEW_TONIGHT, load_config(p).display.views)
            admin.merge(p, {"display.menu_version": 3})
            self.assertNotIn(VIEW_TONIGHT, load_config(p).display.views)

    def test_reject_invalid_settings(self):
        values = {"display.views": [VIEW_HOME], "display.start_view": VIEW_HOME}
        for key, value in [
            ("traffic.arrival", "25:10"),
            ("traffic.destination", "Praha"),
            ("media.shows", [{"id": "one", "name": "A"}]),
            ("media.genre", True),
            ("updates.automatic", "true"),
            ("updates.url", "https://example.com"),
        ]:
            with self.assertRaises(ValueError):
                admin.validate({**values, key: value})

    @patch("meteo_sk.services.tonight.get_json")
    def test_series(self, get):
        state = AppState()
        tonight.refresh(MediaConfig(), state)
        self.assertEqual(state.tonight[1], [])
        get.assert_not_called()
        get.return_value = {
            "id": 123,
            "name": "Example",
            "_embedded": {
                "nextepisode": {"season": 2, "number": 3, "name": "A", "airstamp": "2099-01-03T23:15:00Z"}
            },
        }
        with patch.object(state.stop_event, "wait", return_value=False):
            tonight.refresh(MediaConfig(shows=[{"id": 123, "name": "Example"}]), state)
        get.assert_called_once_with(tonight.TV + "/shows/123", embed="nextepisode")
        (row,) = state.tonight[1]
        self.assertEqual(row.tag, "04.01. 00:15")
        self.assertIn("S02E03", row.body)

    @patch("meteo_sk.services.tonight.get_json")
    def test_films_only_sk_subscriptions(self, get):
        get.side_effect = [
            {"results": [{"id": 3, "title": "Film", "genre_ids": [35], "vote_average": 7.8}]},
            {
                "results": {
                    "SK": {"flatrate": [{"provider_name": "Test SK"}], "rent": [{"provider_name": "Other"}]}
                }
            },
        ]
        (film,) = tonight.picks(MediaConfig(tmdb_key="x", genre=35), threading.Event())
        params = get.call_args_list[0].kwargs
        self.assertEqual(params["watch_region"], "SK")
        self.assertEqual(params["with_genres"], 35)
        self.assertEqual(params["with_watch_monetization_types"], "flatrate")
        self.assertIn("Test SK", film.body)
        self.assertNotIn("Other", film.body)


class UpdateTest(unittest.TestCase):
    def test_trial_and_fallback(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "config.json"
            updates.directory(path).mkdir()
            data = {"active": "1" * 40, "trial": "2" * 40}
            self.assertIsNone(updates.trial(path, data, [sys.executable, "-c", "raise SystemExit(1)"], {}))
            self.assertEqual(updates.read_state(path)["active"], "1" * 40)
            self.assertEqual(data["blocked"], "2" * 40)

    def test_local_upgrade_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "app"
            path = root / "config.json"
            root.mkdir()
            git = lambda *args: updates.git(root, *args)
            git("init", "-b", updates.BRANCH)
            git("config", "user.email", "test@example.org")
            git("config", "user.name", "Test")
            (root / ".gitignore").write_text(".meteo-updates/\nconfig.json\n")
            path.write_text('{"updates":{"automatic":true}}')
            (root / "main.py").write_text("print('old')")
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            data = dict(base=base, active=base)
            remote = Path(tmp) / "remote"
            git("clone", str(root), str(remote))
            (remote / "main.py").write_text(
                "from pathlib import Path\nimport sys\n(Path(sys.argv[-1])/'view_launcher.png').touch()"
            )
            updates.git(
                remote, "-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-am", "next"
            )
            updates.directory(path).mkdir()
            with patch.object(updates, "REMOTE", str(remote)):
                self.assertTrue(updates.change(path, data, "install", threading.Lock()))
            self.assertEqual((updates.directory(path) / "config.backup.json").read_bytes(), path.read_bytes())
            self.assertEqual(git("rev-parse", "HEAD"), base)
            cmd = [
                sys.executable,
                "-c",
                "import os,time;open(os.environ['METEO_TRIAL_READY'],'w').close();time.sleep(1.4)",
            ]
            self.assertEqual(updates.trial(path, data, cmd, {}), 0)
            self.assertNotEqual(data["active"], base)
            self.assertTrue(updates.change(path, data, "rollback", threading.Lock()))
            self.assertEqual(data["active"], base)
            self.assertFalse(load_config(path).updates.automatic)
