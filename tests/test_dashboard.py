import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from meteo_sk.config import DisplayConfig, InternetConfig, load_config, merge
from meteo_sk.constants import (
    DEFAULT_ORDER, MENU_VERSION, VIEW_CALENDAR, VIEW_CLOCK, VIEW_COUNT, VIEW_HOME,
    VIEW_INTERNET, VIEW_MEDIA, VIEW_WEATHER, VIEW_RADAR_LOCAL, VIEW_AIR, VIEW_CAMERA, VIEW_TAPO,
    app_pages, favorite_views,
)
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

    def test_clock_is_a_home_detail(self):
        state = AppState()
        ui = UIController(DisplayConfig(), state)
        self.assertEqual(state.view_id, VIEW_HOME)
        self.assertNotIn(VIEW_CLOCK, ui.cycle)
        self.assertNotIn(VIEW_CLOCK, ui.order)
        ui.render()
        ui.handle_event(TouchEvent("tap", 80, 60))
        self.assertEqual(state.view_id, VIEW_CLOCK)
        ui.render()
        ui.handle_event(TouchEvent("tap", 175, 302))
        self.assertEqual(state.view_id, VIEW_HOME)
        ui.render()
        ui.handle_event(TouchEvent("tap", 390, 302))
        self.assertEqual(state.view_id, VIEW_CLOCK)
        ui.handle_event(TouchEvent("swipe_left", 180, 90))
        self.assertEqual(state.view_id, VIEW_CALENDAR)
        ui.switch_to_view(VIEW_CLOCK)
        state.auto_cycle = True
        state.auto_pause_until = state.auto_cycle_next = 0
        ui.tick()
        self.assertEqual(state.view_id, VIEW_CALENDAR)

    def test_custom_groups(self):
        self.assertEqual([len(page) for _, page in app_pages(DEFAULT_ORDER)], [8, 8, 6, 6, 5, 1])
        small = [VIEW_CALENDAR, VIEW_HOME, VIEW_WEATHER]
        self.assertEqual(app_pages(small), [("Moje aplikácie", small)])
        partial = [VIEW_CALENDAR, VIEW_HOME] + DEFAULT_ORDER[8:16]
        self.assertEqual(app_pages(partial), [
            ("Denne", [VIEW_CALENDAR, VIEW_HOME]), ("Počasie a obloha", DEFAULT_ORDER[8:16])
        ])
        for order in ([VIEW_WEATHER, VIEW_HOME], list(range(VIEW_COUNT))):
            pages = app_pages(order)
            self.assertEqual([v for _, page in pages for v in page], order)
            self.assertTrue(all(0 < len(page) <= 8 for _, page in pages))
        state = AppState()
        ui = UIController(DisplayConfig(views=[VIEW_WEATHER]), state)
        ui.switch_to_view(VIEW_CLOCK)
        self.assertEqual(state.view_id, VIEW_WEATHER)
        ui.render()
        self.assertFalse(any(h.action == "goto" and h.payload == VIEW_HOME for h in ui.hits))

    def test_menu_upgrade(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "config.json"
            old = [19,20,21,13,3,8,7,24,15,16,4,23,2,0,1,5,6,17,9,10,11,12,14,22,18]
            merge(path, {"display.views": old, "display.menu_version": 4})
            self.assertEqual(load_config(path).display.views, DEFAULT_ORDER)
            custom = [VIEW_WEATHER, VIEW_HOME, VIEW_CLOCK, VIEW_CALENDAR]
            merge(path, {"display.views": custom, "display.start_view": VIEW_WEATHER})
            cfg = load_config(path).display
            self.assertEqual(cfg.views, [VIEW_WEATHER, VIEW_HOME, VIEW_CALENDAR])
            self.assertEqual(cfg.start_view, VIEW_WEATHER)
            merge(path, {"display.menu_version": MENU_VERSION})
            self.assertEqual(load_config(path).display.views, custom)

    def test_favorite_shortcuts_and_visibility(self):
        defaults = [VIEW_RADAR_LOCAL, VIEW_AIR, VIEW_CAMERA, VIEW_TAPO]
        self.assertEqual(favorite_views(DEFAULT_ORDER), defaults)
        self.assertEqual(favorite_views([VIEW_HOME, VIEW_AIR]), [VIEW_AIR])
        self.assertEqual(favorite_views(DEFAULT_ORDER, []), [])
        self.assertEqual(favorite_views(DEFAULT_ORDER, [True, VIEW_HOME, VIEW_AIR, VIEW_AIR, 999]), [VIEW_AIR])
        state = AppState()
        ui = UIController(DisplayConfig(favorites=defaults), state)
        for i, target in enumerate(defaults):
            ui.switch_to_view(VIEW_HOME)
            ui.render()
            pin = [h for h in ui.hits if h.action == "goto" and h.payload == target and h.y0 >= 230]
            self.assertEqual(len(pin), 1)
            h = pin[0]
            self.assertGreaterEqual(h.y1 - h.y0, 44)
            ui.handle_event(TouchEvent("tap", (h.x0+h.x1)//2, (h.y0+h.y1)//2))
            self.assertEqual(state.view_id, target)

    def test_favorite_config_persistence(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "config.json"
            merge(path, {"display.views": [VIEW_HOME, VIEW_AIR, VIEW_CAMERA],
                         "display.favorites": [VIEW_CAMERA, VIEW_TAPO, VIEW_AIR]})
            cfg = load_config(path).display
            self.assertEqual(cfg.favorites, [VIEW_CAMERA, VIEW_AIR])
            merge(path, {"display.favorites": []})
            self.assertEqual(load_config(path).display.favorites, [])

    def test_navigation(self):
        state = AppState()
        state.view_id = 19
        ui = UIController(DisplayConfig(), state)
        state.launcher_open = True
        ui.render()
        page = {h.payload for h in ui.hits if h.action == "goto"}
        self.assertEqual(len(page), 8)
        for _ in range(len(app_pages(DEFAULT_ORDER))-1):
            ui.handle_event(TouchEvent("swipe_left", 180, 90))
            ui.render()
            page.update(h.payload for h in ui.hits if h.action=="goto")
        self.assertEqual(page, set(range(VIEW_COUNT)) - {VIEW_CLOCK})
        for _ in range(len(app_pages(DEFAULT_ORDER))-1):
            ui.handle_event(TouchEvent("swipe_right", 180, 90))
        self.assertEqual(state.launcher_page,0)
        ui.render()
        ui.handle_event(TouchEvent("tap", 134, 18))
        self.assertTrue(state.auto_cycle)
        tab=next(h for h in ui.hits if h.action=="launcher_tab" and h.payload==3)
        ui.handle_event(TouchEvent("tap", (tab.x0+tab.x1)//2, 65))
        self.assertEqual(state.launcher_page, 3)
        ui.render()
        hit = next(h for h in ui.hits if h.action=="goto" and h.payload==VIEW_MEDIA)
        ui.handle_event(TouchEvent("tap", (hit.x0+hit.x1)//2, (hit.y0+hit.y1)//2))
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
        ui.handle_event(TouchEvent("tap", 75, 65))
        self.assertEqual(state.launcher_page, 0)
        ui.render()
        ui.handle_event(TouchEvent("tap", 410, 270))
        self.assertEqual(state.view_id, VIEW_INTERNET)
        ui.render()
        ui.handle_event(TouchEvent("tap", 411, 20))
        self.assertTrue(state.measure_now.is_set())
        for hours in (168, 720, 1, 6, 24):
            ui.handle_event(TouchEvent("tap", 389, 303))
            self.assertEqual(state.internet_hours, hours)


if __name__ == "__main__":
    unittest.main()
