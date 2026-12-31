"""Air quality history service and real touchscreen renderer regression tests."""
import math
import unittest
from unittest.mock import patch

from main import _populate_demo_state
from meteo_sk.config import DisplayConfig
from meteo_sk.constants import VIEW_AIR
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services.weather import _parse_air_history, refresh_air
from meteo_sk.state import AppState, AirHour
from meteo_sk.ui.renderer import UIController
from meteo_sk.ui.views.weather_view import _history_series


class AirHistoryTests(unittest.TestCase):
    def test_past_hours_only_and_nulls(self):
        end = 1800000000 // 3600 * 3600
        raw = {"hourly": {
            "time": [end - 169 * 3600, end - 168 * 3600, end - 7200,
                     end - 3600, end, end + 3600],
            "european_aqi": [11, 12, 13, None, 15, 16],
            "pm2_5": [1, 2, math.inf, -1, 0],
            "pm10": [0, 0, 8, 9, None, 12],
        }}
        pts, actual_end = _parse_air_history(raw, end + 60)
        self.assertEqual(actual_end, end)
        self.assertEqual([p.stamp for p in pts], [end - 168 * 3600, end - 7200, end - 3600, end])
        self.assertIsNone(pts[1].pm25)
        self.assertIsNone(pts[2].aqi)
        self.assertIsNone(pts[2].pm25)
        self.assertEqual(pts[3].pm25, 0)
        self.assertIsNone(pts[3].pm10)
        values = _history_series(pts, "aqi", end - 3 * 3600, end)
        self.assertEqual([v for _, v in values], [None, 13, None, 15])

    def test_refresh_and_offline_retains_previous_data(self):
        end = 1800000000 // 3600 * 3600
        state = AppState()
        state.located = True
        raw = {"timezone": "Europe/Bratislava", "current": {"european_aqi": 24, "pm2_5": 3},
               "hourly": {"time": [end - 3600, end, end + 3600],
                          "european_aqi": [22, 24, 50]}}
        with patch("meteo_sk.services.weather.time.time", return_value=end + 10), \
             patch("meteo_sk.services.weather._http_get_json", return_value=raw) as get:
            self.assertTrue(refresh_air(state))
            url = get.call_args.args[0]
            self.assertIn("past_days=7", url)
            self.assertIn("hourly=european_aqi,pm2_5,pm10", url)
        self.assertEqual(state.air.aqi, 24)
        self.assertEqual(len(state.air.history), 2)
        with patch("meteo_sk.services.weather._http_get_json", side_effect=OSError):
            self.assertFalse(refresh_air(state))
        self.assertEqual(len(state.air.history), 2)
        self.assertTrue(state.air.error)

    def test_touch_history_period_and_back(self):
        s = AppState(start_view=VIEW_AIR)
        _populate_demo_state(s)
        ui = UIController(DisplayConfig(), s)
        overview = ui.render()
        self.assertEqual(overview.size, (480, 320))
        ui.handle_event(TouchEvent("tap", 390, 301))
        self.assertEqual(s.air_history_hours, 24)
        day = ui.render()
        ui.handle_event(TouchEvent("tap", 432, 26))
        self.assertEqual(s.air_history_hours, 168)
        week = ui.render()
        self.assertNotEqual(day.tobytes(), week.tobytes())
        ui.handle_event(TouchEvent("tap", 390, 301))
        self.assertEqual(s.air_history_hours, 0)
        self.assertEqual(ui.render().tobytes(), overview.tobytes())

    def test_empty_and_sparse_history_render(self):
        s = AppState(start_view=VIEW_AIR)
        _populate_demo_state(s)
        s.air_history_hours = 24
        s.air.history = []
        ui = UIController(DisplayConfig(), s)
        self.assertEqual(ui.render().size, (480, 320))
        s.air.history = [AirHour(s.air.history_end, None, 0, None)]
        self.assertEqual(ui.render().size, (480, 320))


if __name__ == "__main__":
    unittest.main()
