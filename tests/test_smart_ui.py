"""Glanceable alerts, freshness, and genuine camera control regression."""
import time
import unittest
from PIL import Image
from main import _populate_demo_state
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.presentation import camera_freshness, freshness, home_priorities, view_freshness
from meteo_sk.state import AppState, AirData, AlertData, ForecastData, RadarFrame
from meteo_sk.ui.renderer import UIController

class SmartUI(unittest.TestCase):
    def setUp(self):
        self.s = AppState()
        self.now = time.time()
        self.ui = UIController(DisplayConfig(), self.s)

    def test_priorities_are_current_sorted_and_enabled(self):
        s, now = self.s, self.now
        s.alert = AlertData(True, 1, "Vietor", "do večera", now)
        s.air = AirData(valid=True, updated_at=now, aqi=95)
        s.net_stats = dict(online=False, at=now, status="Nedostupný")
        s.located = True
        s.radar.frames = [RadarFrame(stamp=now)]
        s.radar.rain_near = True
        targets = [x["target"] for x in home_priorities(s, c.DEFAULT_ORDER, now)]
        self.assertEqual(targets, [c.VIEW_INTERNET, c.VIEW_AIR, c.VIEW_WEATHER, c.VIEW_RADAR_LOCAL])
        # API and physical screen share the same ordered priorities.
        self.assertEqual([x["target"] for x in portal.overview(s, c.VIEW_HOME, c.DEFAULT_ORDER)["priorities"]], targets)
        self.ui.render()
        hz = next(h for h in self.ui.hits if h.y0 == 173)
        self.ui.handle_event(TouchEvent("tap", (hz.x0+hz.x1)//2, 200))
        self.assertEqual(s.view_id, c.VIEW_INTERNET)
        s.net_stats["at"] = now-600
        s.air.updated_at = now-8000
        s.alert.updated_at = now-8000
        s.radar.frames[0].stamp = now-1300
        self.assertFalse(home_priorities(s,c.DEFAULT_ORDER,now))
        s.net_stats["at"] = now
        self.assertFalse(home_priorities(s,[c.VIEW_HOME],now))
        s.dynamic_home = False
        self.assertFalse(home_priorities(s,c.DEFAULT_ORDER,now))

    def test_freshness_does_not_invent_age(self):
        self.assertEqual(freshness(0,self.now,60)["tone"],"muted")
        self.assertEqual(freshness(self.now+90,self.now,60)["tone"],"muted")
        self.assertEqual(freshness(self.now-90,self.now,60)["tone"],"warning")
        self.assertEqual(freshness(self.now-30,self.now,60)["tone"],"good")
        self.s.forecast = ForecastData(valid=True, updated_at=self.now, error="timeout")
        self.assertEqual(view_freshness(self.s,c.VIEW_WEATHER,self.now)["tone"],"warning")

    def test_camera_fullscreen_navigation_and_stale_status(self):
        for vid,cam in [(c.VIEW_CAMERA,self.s.camera),(c.VIEW_PRINTER_CAM,self.s.printer_camera)]:
            self.ui.switch_to_view(vid)
            cam.frame_img=Image.new("RGB",(480,320),"green")
            cam.last_frame_ts=time.monotonic()
            self.assertEqual(camera_freshness(self.s,cam)["tone"],"good")
            normal=self.ui.render()
            self.ui.handle_event(TouchEvent("tap",399,30))
            self.assertTrue(self.s.camera_fullscreen)
            full=self.ui.render()
            self.assertNotEqual(normal.tobytes(),full.tobytes())
            self.assertEqual(full.getpixel((240,310)),(0,128,0))
            self.assertEqual(full.getpixel((447,30)),(0,128,0)) # No minimize button.
            self.assertEqual(normal.getpixel((30,30)),(0,128,0)) # No live/fps badge.
            self.assertEqual(full.getpixel((30,30)),(0,128,0))
            cam.last_frame_ts-=30
            stale=self.ui.render()
            self.assertEqual(camera_freshness(self.s,cam)["tone"],"warning")
            d=portal.overview(self.s,vid,c.DEFAULT_ORDER)
            self.assertTrue(d["camera"])
            self.assertEqual(d["freshness"]["tone"],"warning")
            self.assertNotEqual(stale.tobytes(), full.tobytes())
            self.ui.handle_event(TouchEvent("tap",240,150))
            self.assertFalse(self.s.camera_fullscreen)
            self.ui.render()
            self.ui.handle_event(TouchEvent("swipe_up",240,20))
            self.assertEqual(self.s.view_id,c.VIEW_HOME)
        self.ui.handle_event(TouchEvent("swipe_down",240,200))
        self.assertTrue(self.s.launcher_open)
        self.ui.handle_event(TouchEvent("swipe_up",240,20))
        self.assertFalse(self.s.launcher_open)

    def test_real_demo_renders_all_views(self):
        _populate_demo_state(self.s)
        for vid in range(c.VIEW_COUNT):
            self.ui.switch_to_view(vid)
            self.assertEqual(self.ui.render().size,(480,320),vid)
            self.assertTrue(self.ui.hits)
