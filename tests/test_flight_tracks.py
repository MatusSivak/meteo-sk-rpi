"""Actual ADS-B history and near-future direction, never airport-route guesses."""
import math
import time
import unittest
from dataclasses import replace
from PIL import Image
from meteo_sk import constants as c, portal
from meteo_sk.services import flights as f
from meteo_sk.state import AppState, Flight, RouteInfo
from meteo_sk.ui.theme import draw_flight_jet
from meteo_sk.ui.views.flight_view import render_flights, _clip_track_segment


class FlightTracks(unittest.TestCase):
    def setUp(self):
        self.state=AppState()
        self.now=time.monotonic()
        self.plane=Flight(call="WZZ1TW",icao="abc123",lat=48.1486,lon=17.1077,alt_m=9000,
                          speed_kmh=720,heading=314,position_at=self.now,position_age_known=True)

    def test_heading_parse_and_prediction(self):
        def parsed(**kw):
            return f._parse_aircraft({"ac":[dict(lat=48.15,lon=17.1,hex="ABC123",alt_baro=30000,gs=390,**kw)]},
                                     48.15,17.1,60,self.now)[0][0]
        self.assertEqual(parsed(track=0,true_heading=90,seen_pos=3).heading,0)
        self.assertEqual(parsed(track=314,seen_pos=3).heading,314)
        self.assertEqual(parsed(track=314,seen_pos=3).icao,"abc123")
        self.assertEqual(parsed(track=314,seen_pos=3).position_at,self.now-3)
        p=parsed(track=float("nan"),true_heading=45,seen_pos=3)
        self.assertEqual((p.heading,p.heading_source),(45,"true_heading"))
        self.assertIsNone(f.prediction(p,self.now))
        for trk in (None, float("inf"), -1, 361, True, "314"):
            self.assertIsNone(parsed(track=trk,seen_pos=0).heading)
        for degrees in (0,45,90,135,180,225,270,314):
            p=replace(self.plane,heading=degrees)
            east,north=f.prediction(p,self.now)
            self.assertAlmostEqual(east,24*math.sin(math.radians(degrees)))
            self.assertAlmostEqual(north,24*math.cos(math.radians(degrees)))
        self.assertIsNone(f.prediction(replace(self.plane,on_ground=True),self.now))
        self.assertIsNone(f.prediction(replace(self.plane,heading=None),self.now))
        self.assertIsNone(f.prediction(replace(self.plane,position_age_known=False),self.now))
        self.assertIsNone(f.prediction(self.plane,self.now+31))

    def test_icao_identity_history_window_and_gaps(self):
        t=self.now
        p=self.plane
        # Three real samples from the same ICAO, including a callsign change.
        for i in range(3):
            current=replace(p,call=("NEW" if i else "OLD"),lon=p.lon+0.01*i,position_at=t+12*i)
            f.remember_tracks(self.state,[current],t+12*i)
        self.assertEqual(len(f.observed_track(self.state,current,t+24)),3)
        # Repeated coordinates and out-of-order probe do not grow the polyline.
        repeat=replace(current,position_at=t+36)
        f.remember_tracks(self.state,[repeat],t+36)
        self.assertEqual(len(f.observed_track(self.state,repeat,t+36)),3)
        f.remember_tracks(self.state,[replace(current,position_at=t+20)],t+36)
        self.assertEqual(len(self.state.flights.tracks[p.icao]),3)
        self.assertEqual(f.observed_track(self.state,replace(repeat,icao="def321"),t+36),[])
        for i in range(4,30):
            current=replace(p,lon=p.lon+.01*i,position_at=t+12*i)
            f.remember_tracks(self.state,[current],t+12*i)
        samples=self.state.flights.tracks[p.icao]
        self.assertLessEqual(len(samples),26)
        self.assertTrue(all(0 <= t+348-sample[0] <= 300 for sample in samples))
        # Massive discontinuity or long gap starts a new track, not a joined line.
        jumped=replace(current,lat=49.5,position_at=t+360)
        f.remember_tracks(self.state,[jumped],t+360)
        self.assertEqual(len(f.observed_track(self.state,jumped,t+360)),1)
        gap=replace(jumped,lon=jumped.lon+.01,position_at=t+450)
        f.remember_tracks(self.state,[gap],t+450)
        self.assertEqual(len(f.observed_track(self.state,gap,t+450)),1)
        f.remember_tracks(self.state,[replace(gap,on_ground=True)],t+451)
        self.assertNotIn(p.icao,self.state.flights.tracks)
        f.remember_tracks(self.state,[replace(p,icao="")],t)
        self.assertNotIn("",self.state.flights.tracks)

    def test_nose_follows_all_headings_at_native_size(self):
        for prop in (False,True):
            for deg in (0,45,90,135,180,225,270,314):
                im=Image.new("RGBA",(64,64))
                draw_flight_jet(im,32,32,deg,(30,120,190),is_prop=prop)
                bright=[(x-32,y-32) for y in range(64) for x in range(64)
                        if (lambda q:q[0]>165 and q[1]>175 and q[2]>185 and q[3]>80)(im.getpixel((x,y)))]
                self.assertTrue(bright,(prop,deg))
                x=sum(px for px,py in bright)/len(bright)
                y=sum(py for px,py in bright)/len(bright)
                # Pixel centroid of distinct bright nose must sit in true track direction.
                self.assertGreater((x*math.sin(math.radians(deg))-y*math.cos(math.radians(deg)))/math.hypot(x,y),.97,(prop,deg,x,y))

    def test_payload_and_render(self):
        old=replace(self.plane,lon=self.plane.lon+.1,lat=self.plane.lat-.1,position_at=self.now-40)
        f.remember_tracks(self.state,[old],self.now-40)
        f.remember_tracks(self.state,[self.plane],self.now)
        self.state.flights.aircraft=[self.plane]
        self.state.flights.valid=True
        self.state.flights.updated_at=self.now
        self.state.flights.route_cache[self.plane.call]=RouteInfo(self.plane.call,"BTS","VIE","Test",True,self.now)
        data=portal.overview(self.state,c.VIEW_FLIGHTS,c.DEFAULT_ORDER)["planes"][0]
        self.assertEqual(len(data["observed"]),2)
        self.assertLess(data["predicted"][0],0)
        self.assertGreater(data["predicted"][1],0)
        self.assertEqual(data["route"]["origin"],"BTS")
        self.assertNotIn("origin_leg",data["route"])
        im=Image.new("RGBA",(480,320))
        render_flights(im,self.state,[])
        # Marker is exactly at reported location, not smeared by render time.
        self.assertEqual(self.state.flight_screen_pts[0][1:],(144,142))
        self.assertEqual(tuple(round(x,6) for x in _clip_track_segment(-100,0,100,0,0,0,10)),(-10,0,10,0))
        self.assertIsNone(_clip_track_segment(-100,11,100,11,0,0,10))
        self.state.flights.aircraft=[replace(self.plane,heading=None)]
        render_flights(im,self.state,[])


if __name__=="__main__":
    unittest.main()
