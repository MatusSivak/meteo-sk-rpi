"""Route endpoints are documented ADSBDB coordinates, not guessed headings."""
import math
import time
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageDraw

from meteo_sk import constants as c, portal
from meteo_sk.services import flights
from meteo_sk.state import AppState, Flight, RouteInfo
from meteo_sk.ui.views.flight_view import _clip_route_leg, _draw_route_leg, render_flights


class FlightRoutesTest(unittest.TestCase):
    def setUp(self):
        self.state = AppState()
        self.plane = Flight(call="EXM123", route_callsign="EXM123", lat=48.1486, lon=17.1077, alt_m=1000)
        self.state.flights.aircraft = [self.plane]
        self.state.flights.valid = True
        self.state.flights.updated_at = time.monotonic()

    def test_api_parse_no_guesses(self):
        origin={"iata_code":"BTS","latitude":48.1702,"longitude":17.2127}
        dest={"iata_code":"VIE","latitude":48.1103,"longitude":16.5697}
        fr={"origin":origin,"destination":dest,"airline":{"name":"Example"}}
        with patch.object(flights,"_http_get_json",return_value={"response":{"flightroute":fr}}):
            self.assertTrue(flights.fetch_flight_route(self.state,self.plane.call))
            r=flights.get_cached_route(self.state,self.plane.call)
            self.assertEqual(r.origin_coords,(48.1702,17.2127))
            self.assertEqual(r.dest_coords,(48.1103,16.5697))
            self.assertTrue(flights.route_legs(self.plane,r)["origin_leg"][0]>0)
            self.assertTrue(flights.route_legs(self.plane,r)["dest_leg"][0]<0)
            dest["latitude"] = "unknown"
            self.assertTrue(flights.fetch_flight_route(self.state,self.plane.call))
            r=flights.get_cached_route(self.state,self.plane.call)
            self.assertIsNone(r.dest_coords)
            self.assertIsNone(flights.route_legs(self.plane,r)["dest_leg"])
            fr["midpoint"]={"iata_code":"PRG"}
            flights.fetch_flight_route(self.state,self.plane.call)
            self.assertEqual(flights.route_legs(self.plane,flights.get_cached_route(self.state,self.plane.call)),
                             {"origin_leg":None,"dest_leg":None})
        for v in (None, float("nan"), 91, True, "48.1"):
            self.assertIsNone(flights.airport_coords({"latitude":v,"longitude":17}))
        self.assertIsNone(flights.airport_coords(None))
        self.assertIsNone(flights.airport_offset_km(0,0,(0,180)))
        self.assertAlmostEqual(flights.airport_offset_km(0,179,(0,-179))[0],222.39,places=1)

    def test_candidates_and_cache(self):
        ac,_=flights._parse_aircraft({"ac":[
            {"lat":48.15,"lon":17.1,"flight":" ABC123 ","alt_baro":3000},
            {"lat":48.15,"lon":17.2,"hex":"AA1234","alt_baro":3000},
            {"lat":48.15,"lon":17.3,"flight":"ABC456","alt_baro":3000},
            {"lat":48.15,"lon":17.4,"flight":"ABC789","alt_baro":"ground"},
        ]},48.15,17.1,100)
        self.state.flights.aircraft=ac
        self.state.flights.route_req_call="ABC456"
        self.assertEqual(flights.next_route_request(self.state),"ABC456")
        self.state.flights.route_cache["ABC456"]=RouteInfo(call="ABC456",fetched_at=time.monotonic())
        self.state.flights.route_req_call="AA1234"
        self.assertEqual(flights.next_route_request(self.state),"ABC123")
        self.state.flights.route_cache["ABC123"]=RouteInfo(call="ABC123",fetched_at=time.monotonic())
        self.assertEqual(flights.next_route_request(self.state),"")
        self.state.flights.route_cache["ABC123"].fetched_at-=301
        self.assertEqual(flights.next_route_request(self.state),"ABC123")

    def test_payload_and_legacy_render(self):
        r=RouteInfo(self.plane.call,"BTS","VIE","Example",True,time.monotonic(),
                    (48.1702,17.2127),(48.1103,16.5697))
        self.state.flights.route_cache[self.plane.call]=r
        data=portal.overview(self.state,c.VIEW_FLIGHTS,c.DEFAULT_ORDER)["planes"][0]["route"]
        self.assertEqual(data["origin"],"BTS")
        self.assertEqual(data["dest"],"VIE")
        self.assertNotIn("origin_leg",data)
        self.assertNotIn("dest_leg",data)
        a,b=[Image.new("RGBA",(480,320)) for _ in range(2)]
        render_flights(a,self.state,[])
        # Old route must not be exposed; picture still renders.
        r.fetched_at-=1801
        self.assertIsNone(portal.overview(self.state,c.VIEW_FLIGHTS,c.DEFAULT_ORDER)["planes"][0]["route"])
        render_flights(b,self.state,[])
        self.assertIsNotNone(ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox())

    def test_draw_and_clip(self):
        end=_clip_route_leg(20,20,1000,20,20,20,10)
        self.assertAlmostEqual(end[0],30)
        self.assertEqual(end[1],20)
        self.assertIsNone(_clip_route_leg(31,20,40,20,20,20,10))
        self.assertEqual(_clip_route_leg(20,20,25,25,20,20,10),(25,25))
        im=Image.new("RGBA",(32,32))
        _draw_route_leg(ImageDraw.Draw(im),2,2,28,2,(255,255,255,255),True,1)
        self.assertEqual(im.getpixel((4,2))[3],255)
        self.assertEqual(im.getpixel((9,2))[3],0)
        self.assertEqual(im.getpixel((14,2))[3],255)


if __name__=="__main__":
    unittest.main()
