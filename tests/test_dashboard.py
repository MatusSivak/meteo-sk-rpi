import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from meteo_sk.config import DisplayConfig, InternetConfig
from meteo_sk.constants import VIEW_COUNT, VIEW_INTERNET, VIEW_THERMOSTATS
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services.internet import DAY, history, measure, run_internet
from meteo_sk.services.thermostats import decode_room, read_room
from meteo_sk.state import AppState, SpeedSample, Thermostat
from meteo_sk.ui.renderer import UIController


class HeatingTests(unittest.TestCase):
    def setUp(self):
        self.mapping = {
            "2": {"code": "temp_set", "values": {"scale": 1}},
            "3": {"code": "temp_current", "values": {"scale": 1}},
            "4": {"code": "work_state"},
        }
        self.devices = [dict(id="abc", name="Room", ip="192.168.10.11", key="fake",
                             version="3.3", mapping=self.mapping)]

    def test_read_only(self):
        factory = Mock()
        factory.return_value.status.return_value = {"dps": {"2": 230, "3": 250, "4": "heating"}}
        room = read_room(factory, self.devices, "Spálňa", "Room")
        self.assertEqual(room, Thermostat("Spálňa", 25, 23, "heating"))
        self.assertEqual([c[0] for c in factory.return_value.method_calls], ["status", "close"])

    def test_missing_and_offline(self):
        factory = Mock()
        self.assertTrue(read_room(factory, [], "A", "X").error)
        self.assertTrue(read_room(factory, self.devices * 2, "A", "Room").error)
        factory.assert_not_called()
        factory.return_value.status.side_effect = TimeoutError()
        self.assertEqual(read_room(factory, self.devices, "A", "abc").error, "Bez spojenia")

    def test_custom_dp(self):
        room = decode_room("A", {"11": 50, "13": 46}, {},
                           dict(current_dp=11, target_dp=13, current_factor=0.5, target_factor=0.5))
        self.assertEqual(room, Thermostat("A", 25, 23))
        self.assertIsNone(decode_room("A", {"3": True}, self.mapping, {}).current)
        self.assertIsNone(decode_room("A", {"3": 250}, {}, {}).current)


class InternetTests(unittest.TestCase):
    def reply(self, length):
        obj = io.BytesIO(bytes(length))
        obj.status = 206
        obj.headers = {"Content-Range": "bytes 0-1048575/104857600"}
        return obj

    @patch("meteo_sk.services.internet.urllib.request.urlopen")
    def test_https_budget(self, fetch):
        fetch.return_value = self.reply(1048576)
        result = measure(1)
        self.assertGreater(result.mbps, 0)
        self.assertEqual(fetch.call_args.args[0].get_header("Range"), "bytes=0-1048575")
        fetch.return_value = self.reply(150)
        with self.assertRaises(ValueError):
            measure(1)
        fetch.return_value = self.reply(1)
        fetch.return_value.status = 200
        with self.assertRaises(ValueError):
            measure(1)

    def test_history(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "speed.db"
            history(db, SpeedSample(now - 8 * DAY, 10, 23))
            samples = [SpeedSample(now - 600, 73.2, 110), SpeedSample(now, None, None)]
            for s in samples:
                history(db, s)
            self.assertEqual(history(db), samples)

    @patch("meteo_sk.services.internet.measure", side_effect=TimeoutError)
    def test_interval_failure_and_restart(self, measure_mock):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "speed.db"
            state = AppState()
            delays = []

            def wait(seconds):
                delays.append(seconds)
                if seconds > 0:
                    state.stop_event.set()

            state.measure_now.wait = wait
            run_internet(InternetConfig(), state, db)
            self.assertIsNone(state.speed_samples[0].mbps)
            self.assertAlmostEqual(delays[-1], 600, delta=3)
            state.stop_event.clear()
            run_internet(InternetConfig(), state, db)
            measure_mock.assert_called_once_with(16)
            self.assertAlmostEqual(delays[-1], 600, delta=3)


class UiTests(unittest.TestCase):
    def test_navigation(self):
        state = AppState()
        ui = UIController(DisplayConfig(), state)
        state.launcher_open = True
        ui.render()
        self.assertEqual({h.payload for h in ui.hits if h.action == "goto"}, set(range(VIEW_COUNT)))
        ui.handle_event(TouchEvent("tap", 134, 18))
        self.assertTrue(state.auto_cycle)
        ui.handle_event(TouchEvent("tap", 420, 270))
        self.assertEqual(state.view_id, VIEW_THERMOSTATS)
        state.thermostats = [Thermostat("Veľmi dlhý názov " * 8)] * 5
        ui.render()
        ui.handle_event(TouchEvent("tap", 411, 20))
        self.assertEqual(state.thermostat_page, 1)
        ui.render()
        ui.handle_event(TouchEvent("tap", 389, 303))
        self.assertTrue(state.force_thermostats.is_set())
        state.launcher_open = True
        state.internet_enabled = True
        ui.render()
        ui.handle_event(TouchEvent("tap", 220, 18))
        self.assertEqual(state.view_id, VIEW_INTERNET)
        ui.render()
        ui.handle_event(TouchEvent("tap", 411, 20))
        self.assertTrue(state.measure_now.is_set())
        for hours in (1, 6, 24):
            ui.handle_event(TouchEvent("tap", 389, 303))
            self.assertEqual(state.internet_hours, hours)


if __name__ == "__main__":
    unittest.main()
