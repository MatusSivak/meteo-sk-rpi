import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from meteo_sk.config import DisplayConfig, InternetConfig, load_config
from meteo_sk.constants import VIEW_COUNT, VIEW_INTERNET, VIEW_MEDIA
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services.internet import DAY, history, measure, run_internet
from meteo_sk.state import AppState, SpeedSample, MediaTitle
from meteo_sk.ui.renderer import UIController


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
            history(db, SpeedSample(now - 31 * DAY, 10, 23))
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
    @patch("meteo_sk.ui.renderer.datetime.datetime")
    def test_persistent_dimming(self, clock):
        clock.now.return_value.hour = 23
        clock.now.return_value.minute = 30
        clock.now.return_value.strftime.return_value = "23:30"
        clock.now.return_value.day = 1
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "custom.json"
            path.write_text('{"display":{"day_brightness":81,"night_brightness":21},"camera":{"ip":"example"}}')
            state = AppState(start_view=19)
            state.launcher_open = True
            ui = UIController(load_config(path).display, state, config_path=path)
            for _ in range(20):
                ui.tick()
            self.assertEqual(state.brightness_pct, 21)
            for expected, brightness in ((False, 81), (True, 21)):
                ui.render()
                ui.handle_event(TouchEvent("tap", 55, 20))
                self.assertEqual(ui.cfg.auto_night_dim, expected)
                self.assertTrue(state.launcher_open)
                state.wake_until = 0  # Simulate the end of the temporary wake period.
                for _ in range(20):
                    ui.tick()
                self.assertEqual(state.night_dimmed, expected)
                self.assertEqual(state.brightness_pct, brightness)
                cfg = load_config(path)
                self.assertEqual(cfg.display.auto_night_dim, expected)
                self.assertEqual(cfg.camera.ip, "example")
                ui = UIController(cfg.display, state, config_path=path)

    def test_dimming_save_error(self):
        with tempfile.TemporaryDirectory() as root:
            state = AppState(start_view=19)
            state.launcher_open = True
            ui = UIController(DisplayConfig(), state, config_path=Path(root) / "missing" / "config.json")
            ui.render()
            ui.handle_event(TouchEvent("tap", 55, 20))
            self.assertTrue(ui.cfg.auto_night_dim)
            self.assertGreater(ui.dim_save_error_until, time.monotonic())

    def test_navigation(self):
        state = AppState()
        state.view_id = 19
        ui = UIController(DisplayConfig(), state)
        state.launcher_open = True
        ui.render()
        page = {h.payload for h in ui.hits if h.action == "goto"}
        self.assertEqual(len(page),12)
        for _ in range(2):
            ui.handle_event(TouchEvent("swipe_left", 180, 90))
            ui.render()
            page.update(h.payload for h in ui.hits if h.action=="goto")
        self.assertEqual(page, set(range(VIEW_COUNT)))
        for _ in range(2):
            ui.handle_event(TouchEvent("swipe_right", 180, 90))
        self.assertEqual(state.launcher_page,0)
        ui.render()
        ui.handle_event(TouchEvent("tap", 134, 18))
        self.assertTrue(state.auto_cycle)
        ui.handle_event(TouchEvent("tap", 65, 270))
        self.assertEqual(state.view_id, VIEW_MEDIA)
        state.media = ([], [MediaTitle("Title")] * 8)
        ui.render()
        ui.handle_event(TouchEvent("tap", 179, 24))
        self.assertEqual(state.media_tab, 1)
        ui.render()
        ui.handle_event(TouchEvent("tap", 419, 24))
        self.assertEqual(state.media_page, 1)
        ui.render()
        ui.handle_event(TouchEvent("tap", 389, 303))
        self.assertTrue(state.force_media.is_set())
        state.launcher_open = True
        state.internet_enabled = True
        ui.render()
        ui.handle_event(TouchEvent("tap", 180, 270))
        self.assertEqual(state.view_id, VIEW_INTERNET)
        ui.render()
        ui.handle_event(TouchEvent("tap", 411, 20))
        self.assertTrue(state.measure_now.is_set())
        for hours in (168, 720, 1, 6, 24):
            ui.handle_event(TouchEvent("tap", 389, 303))
            self.assertEqual(state.internet_hours, hours)


if __name__ == "__main__":
    unittest.main()
