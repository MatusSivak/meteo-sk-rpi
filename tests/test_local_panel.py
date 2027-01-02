import datetime as dt
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from main import _populate_demo_state
from meteo_sk import admin
from meteo_sk.config import load_config
from meteo_sk.constants import (
    VIEW_HOME,
    VIEW_TRAFFIC,
    VIEW_RELEASES,
    VIEW_INBOX,
    VIEW_RADAR_LOCAL,
    VIEW_INTERNET,
    VIEW_PRINTER_CAM,
    VIEW_WASTE,
)
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services.lightning import decode, nearest
from meteo_sk.services.local_info import films, reports
from meteo_sk.services.commute import BA, R7, ROUTES, Trip, travel, trip_for
from meteo_sk.services.notifications import Monitor
from meteo_sk.state import AppState, RadarFrame, WasteEvent
from meteo_sk.ui.renderer import UIController


class LocalServicesTest(unittest.TestCase):
    def test_linet_frame_and_projection(self):
        image = Image.new("RGBA", (915, 514))
        d = ImageDraw.Draw(image)
        d.rectangle((0, 0, 914, 513), outline="black", width=2)

        def read_layer():
            b = io.BytesIO()
            image.save(b, "PNG")
            return decode(b.getvalue())

        self.assertEqual(read_layer(), [])
        d.ellipse((455, 254, 459, 258), fill="black")
        points = read_layer()
        self.assertEqual(len(points), 1)
        x, y = points[0]
        self.assertAlmostEqual(x, 19.5, places=2)
        self.assertAlmostEqual(y, 48.62, delta=0.03)
        self.assertLess(nearest(points, 48.62, 19.5), 4)
        self.assertIsNone(nearest(points, 45, 19))

    def test_monitor_dedup_and_recovery(self):
        m, s = Monitor(), AppState()
        now = time.time()
        s.net_stats = dict(status="Internet nedostupný", online=False)
        s.printer_status.online = True
        s.printer_status.state = "printing"
        s.located = True
        s.radar.frames = [RadarFrame(stamp=now, strikes=[(17.25, 48.07)])]
        day = (dt.date.today() - dt.date(1970, 1, 1)).days + 1
        s.waste.events = [WasteEvent(day_num=day, kind=2)]
        m.update(s, now)
        m.update(s, now + 1)
        self.assertEqual({n.target for n in s.notices}, {VIEW_INTERNET, VIEW_RADAR_LOCAL, VIEW_WASTE})
        s.net_stats = dict(status="Online", online=True)
        s.printer_status.state = "complete"
        m.update(s, now + 2)
        m.update(s, now + 3)
        self.assertEqual(len(s.notices), 5)
        self.assertEqual(s.notices[0].target, VIEW_PRINTER_CAM)
        m.update(s, now + 86500)
        self.assertFalse(s.notices)

    def test_missing_and_stale_lightning(self):
        s, m = AppState(), Monitor()
        s.located = True
        s.radar.frames = [RadarFrame(stamp=100)]
        m.update(s, 110)
        s.radar.frames[0].strikes = [(17.26, 48.05)]
        m.update(s, 2000)
        self.assertFalse(s.notices)

    def test_cinema_parsing(self):
        html = """<div class="film-box"><label>Premiéra: 09.04.2027</label>
        <a href='/filmy/film/test-1'></a><h4><strong>A &amp; B</strong></h4>
        <p>Dráma</p><span class="badge vek">12</span><strong>96 min</strong></div>"""
        (movie,) = films(html + html, True)
        self.assertEqual((movie.title, movie.tag), ("A & B", "2027-04-09"))
        self.assertEqual(movie.body, "Dráma  •  96 min  •  12+")
        self.assertEqual(films(html, False)[0].tag, "")
        with self.assertRaises(ValueError):
            films("<html>error</html>", True)

    def test_ssc_area_and_duplicates(self):
        icons = {
            "surface.status": [],
            "situations.all": [
                dict(domain="situation", guid="1", x=220000, y=5331000),
                dict(domain="situation", guid="1", x=220001, y=5331001),
                dict(domain="situation", guid="2", x=400000, y=5330000),
            ],
        }
        det = {
            "situation": {
                "1": {"header": "I/63", "content": "<p>Práce&nbsp;na ceste</p>"},
                "2": {"header": "Mimo oblasti", "content": "Zatvorené"},
            }
        }
        rows = reports(
            "var mapObjectsIcons = " + json.dumps(icons) + ";\nvar mapObjectsDetails = " + json.dumps(det)
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].body, "Práce na ceste")
        with self.assertRaises((ValueError, IndexError)):
            reports("error")

    @patch("meteo_sk.services.commute.fetch")
    def test_routing(self, fetch):
        fetch.return_value = json.dumps(
            {
                "routes": [
                    {
                        "summary": {
                            "lengthInMeters": 23455,
                            "trafficDelayInSeconds": 360,
                            "travelTimeInSeconds": 1800,
                        }
                    }
                ]
            }
        )
        trip = travel(BA, "key")
        self.assertEqual((trip.minutes, trip.delay, trip.km), (30, 6, 23.455))
        self.assertIn("traffic=true", fetch.call_args.args[0])
        travel(R7, "key")
        self.assertIn(":".join(R7.points), fetch.call_args.args[0])
        fetch.return_value = '{"routes":[{"summary":{"lengthInMeters":23455,"travelTimeInSeconds":1800.5}}]}'
        trip = travel(BA, "key")
        self.assertEqual((trip.duration_label, trip.delay), ("30 min", None))
        fetch.return_value = '{"routes":[]}'
        with self.assertRaises(IndexError):
            travel(BA, "key")

    def test_only_requested_outbound_routes(self):
        self.assertEqual([r.city for r in ROUTES], ["Bratislava", "Rovinka", "Rovinka", "Šamorín"])
        for route, duration in zip(ROUTES, [25, 12, 21, 9]):
            trip = trip_for({}, route, 1000)
            self.assertEqual(trip.duration_label, f"cca {duration} min")
            self.assertIsNone(trip.at)
            self.assertIsNone(trip.delay)
            self.assertGreater(trip.km, 0)

    def test_live_time_expires_and_recovers_per_route(self):
        pair = BA
        estimate = trip_for({}, pair, 1000)
        routes = {pair: Trip(32, 7, 24, 1000)}
        self.assertEqual(trip_for(routes, pair, 999), estimate)
        self.assertEqual(trip_for(routes, pair, 2799).duration_label, "32 min")
        self.assertEqual(trip_for(routes, R7, 2799).duration_label, "cca 21 min")
        self.assertEqual(trip_for(routes, pair, 2800), estimate)
        routes[pair] = Trip(28, 3, 24, 2801)
        self.assertEqual(trip_for(routes, pair, 2802).duration_label, "28 min")

    def test_config_compatibility_and_key(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "config.json"
            p.write_text(
                json.dumps({"display": {"start_view": 2}, "traffic": {"tomtom_key": "secret-routing"}})
            )
            self.assertEqual(load_config(p).display.start_view, VIEW_HOME)
            self.assertNotIn("secret-routing", json.dumps(admin.settings(p)))
            admin.merge(p, {"display.views": [2, 1], "display.start_view": 2})
            self.assertEqual(load_config(p).display.views, [2, 1])
            admin.merge(p, {"display.views": list(range(19))})
            self.assertEqual(len(load_config(p).display.views), 32)
            admin.merge(p, {"display.menu_version": 2})
            self.assertEqual(len(load_config(p).display.views), 19)


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.s = AppState(start_view=VIEW_HOME)
        _populate_demo_state(self.s)
        self.ui = UIController(load_config().display, self.s)

    def tap(self, x, y):
        self.ui.render()
        self.ui.handle_event(TouchEvent("tap", x, y))

    def test_home_opens_travel_times_without_key(self):
        self.assertEqual(AppState().traffic_tab, 1)
        self.s.routes.clear()
        self.s.demo = self.s.has_routing = False
        self.s.traffic_tab = 0
        self.tap(220, 136)
        self.assertEqual(self.s.view_id, VIEW_TRAFFIC)
        self.assertEqual(self.s.traffic_tab, 1)
        self.tap(99, 75)
        self.assertEqual(self.s.info_card.tag, "cca 25 min")
        self.assertIn("25,7 km", self.s.info_card.body)
        self.assertIn("Odhad bez aktuálnej premávky", self.s.info_card.body)
        self.tap(40, 25)
        self.tap(393, 302)
        self.tap(99, 177)
        self.assertEqual(self.s.info_card.tag, "cca 21 min")
        self.assertIn("waypoints=", self.s.info_card.link)

    def test_cards_and_views(self):
        self.tap(220, 136)
        self.assertEqual(self.s.view_id, VIEW_TRAFFIC)
        self.tap(393, 302)
        self.assertTrue(self.s.traffic_wake.is_set())
        self.tap(99, 75)
        self.assertIn("google.com/maps", self.s.info_card.link)
        self.tap(40, 25)
        self.assertIsNone(self.s.info_card)
        self.ui.switch_to_view(VIEW_RELEASES)
        self.tap(170, 20)
        self.assertEqual(self.s.release_tab, 1)
        self.tap(77, 84)
        self.assertTrue(self.s.info_card.link.startswith(("https://www.cinemacity.sk/cinemas/aupark/1010", "https://www.tulicinema.com/")))
        self.assertEqual(self.ui.render().size, (480, 320))

    def test_notice_navigation_and_lightning(self):
        self.tap(441, 45)
        self.assertEqual(self.s.view_id, VIEW_INBOX)
        self.tap(390, 301)
        self.assertFalse(any(n.unread for n in self.s.notices))
        self.ui.switch_to_view(VIEW_RADAR_LOCAL)
        playing = self.s.radar_play
        self.tap(365, 262)
        self.assertFalse(self.s.show_lightning)
        self.assertEqual(playing, self.s.radar_play)
        self.tap(127, 157)
        self.assertNotEqual(playing, self.s.radar_play)
