"""Regression tests for the actual touchscreen hit map and independent portal radar."""
import time
import unittest
from dataclasses import replace
from main import _populate_demo_state
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.state import AppState, SpeedSample
from meteo_sk.ui.charting import select_index
from meteo_sk.ui.renderer import UIController


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.s = AppState()
        _populate_demo_state(self.s)
        self.ui = UIController(DisplayConfig(), self.s)

    def tap(self, x, y):
        self.ui.render()
        self.ui.handle_event(TouchEvent("tap", x, y))

    def test_radar_frames_and_pause(self):
        self.ui.switch_to_view(c.VIEW_RADAR_LOCAL)
        self.s.radar_play = True
        self.ui.render()
        targets = [h for h in self.ui.hits if h.action == "radar_frame"]
        self.assertEqual(len(targets), len(self.s.radar.frames))
        self.assertTrue(all(h.y1 - h.y0 >= 44 for h in targets))
        first = targets[0]
        self.ui.handle_event(TouchEvent("tap", (first.x0+first.x1)//2, 20))
        self.assertFalse(self.s.radar_play)
        self.assertEqual(self.s.radar_selected_stamp, first.payload)
        self.assertEqual(self.s.radar.frames[self.s.radar_frame_idx].stamp, first.payload)
        # Web map requests always use their own index and do not move the Pi.
        original = portal.picture(self.s, c.VIEW_RADAR_LOCAL, 0, True)
        self.s.radar_selected_stamp = targets[1].payload
        self.assertEqual(portal.picture(self.s, c.VIEW_RADAR_LOCAL, 0, True), original)
        self.s.radar_selected_stamp = first.payload
        self.s.radar.frames.insert(0, replace(self.s.radar.frames[0], stamp=self.s.radar.frames[0].stamp + 300))
        self.ui.render()
        # Paused frame is still tied to an actual timestamp after new data arrives.
        self.assertEqual(self.s.radar_selected_stamp, first.payload)
        self.tap(392, 302)
        self.assertTrue(self.s.radar_play)
        self.assertIsNone(self.s.radar_selected_stamp)
        self.assertEqual(self.s.radar.frames[self.s.radar_frame_idx].stamp, first.payload)

    def test_native_chart_taps_and_range_reset(self):
        for view, key, x, y in ((c.VIEW_HOURLY,"weather",210,100),
                                (c.VIEW_DAILY,"daily",210,111),
                                (c.VIEW_AIR,"air",260,90),
                                (c.VIEW_INTERNET,"net",220,192),
                                (c.VIEW_FUEL,"fuel",215,190)):
            self.ui.switch_to_view(view)
            if view == c.VIEW_AIR:
                self.s.air_history_hours = 24
            before = self.ui.render()
            self.ui.handle_event(TouchEvent("tap", x, y))
            self.assertIn(key, self.s.chart_selection)
            self.assertTrue(0 <= self.s.chart_selection[key] <= 1)
            self.assertNotEqual(before.tobytes(), self.ui.render().tobytes())
        self.tap(390, 301)
        self.assertNotIn("fuel", self.s.chart_selection)
        self.ui.switch_to_view(c.VIEW_AIR)
        self.s.air_history_hours = 24
        self.tap(250, 140)
        self.tap(432, 26)
        self.assertNotIn("air", self.s.chart_selection)

    def test_empty_and_single_readings(self):
        self.assertIsNone(select_index(0.5, 0))
        self.assertEqual(select_index(1, 1), 0)
        self.s.fuel_data = self.s.fuel_data[-1:]
        self.ui.switch_to_view(c.VIEW_FUEL)
        self.tap(461, 180)
        self.assertEqual(self.ui.render().size, (480,320))
        self.s.speed_samples = [SpeedSample(time.time()-60, None, None)]
        self.ui.switch_to_view(c.VIEW_INTERNET)
        self.tap(460, 190)
        self.assertIn("net", self.s.chart_selection)
        self.assertEqual(self.ui.render().size, (480,320))
        self.s.air.history = []
        self.ui.switch_to_view(c.VIEW_AIR)
        self.s.air_history_hours = 24
        self.assertEqual(self.ui.render().size, (480,320))
        self.assertFalse(any(h.action=="chart_select" for h in self.ui.hits))
