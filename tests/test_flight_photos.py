import io
import time
import unittest
from unittest.mock import patch
from PIL import Image
from meteo_sk.state import AppState,Flight
from meteo_sk.services import flight_photos as fp
from meteo_sk.services.flights import _parse_aircraft

def page(title="File:Airbus A321neo N123AB.jpg",license_url="https://creativecommons.org/licenses/by-sa/4.0",thumb="https://upload.wikimedia.org/wikipedia/commons/thumb/fixture.jpg"):
    return {"query":{"pages":[{"title":title,"index":1,"imageinfo":[{"mime":"image/jpeg","thumburl":thumb,"extmetadata":{
        "Artist":{"value":"<a href='https://commons.wikimedia.org/wiki/User:Demo'>Demo Artist</a>"},
        "LicenseShortName":{"value":"CC BY-SA 4.0"},"LicenseUrl":{"value":license_url}}}]}]}}

class FlightPhotoTest(unittest.TestCase):
    def raw(self):
        buf=io.BytesIO();Image.new("RGB",(640,360),"#789abc").save(buf,"JPEG");return buf.getvalue()

    def test_registration_parse_and_exact_licence(self):
        aircraft,_=_parse_aircraft({"aircraft":[{"lat":48,"lon":17,"t":"A21N","r":"N123AB","hex":"123abc","flight":"TST42"}]},48,17,60,now=100)
        self.assertEqual(aircraft[0].registration,"N123AB")
        self.assertEqual(fp.registration("evil/path"),"")
        with patch.object(fp,"_search",return_value=page()) as search,patch.object(fp,"_bytes",return_value=self.raw()):
            photo=fp.lookup(aircraft[0],fp.photo_key(aircraft[0]),100)
        self.assertEqual(photo.label,"Registrácia N123AB")
        self.assertEqual(photo.artist,"Demo Artist")
        self.assertEqual(photo.licence,"CC BY-SA 4.0")
        self.assertEqual(photo.licence_url,"https://creativecommons.org/licenses/by-sa/4.0/")
        self.assertTrue(photo.source.startswith("https://commons.wikimedia.org/wiki/File:"))
        self.assertLessEqual(photo.image.width,480)
        self.assertEqual(search.call_args.args[0],"N123AB")

    def test_fallback_only_for_same_type_no_fabricated_registration(self):
        f=Flight(registration="N123AB",aircraft_type="A21N")
        with patch.object(fp,"_search",side_effect=[page("File:Unrelated N123AB Boeing 737.jpg"),page("File:Airbus A321neo N999ZZ.jpg")]),patch.object(fp,"_bytes",return_value=self.raw()):
            photo=fp.lookup(f,fp.photo_key(f),0)
        self.assertEqual(photo.label,"Ilustračná · Airbus A321neo")
        self.assertFalse(fp._type_match("Airbus A321neo","Airbus A321"))
        self.assertEqual(list(fp._candidates(page(thumb="http://evil.invalid/image.jpg"),"N123AB","Airbus A321neo",True)),[])
        self.assertEqual(list(fp._candidates(page(license_url="https://evil.invalid/"),"N123AB","Airbus A321neo",True)),[])

    def test_request_dedup_selection_and_native_render(self):
        from meteo_sk.ui.views.flight_view import render_flights
        s=AppState();f=Flight(call="TEST1",registration="N123AB",aircraft_type="A21N",lat=48.2,lon=17.1,heading=314)
        s.flights.aircraft=[f];s.flights.valid=True;s.flights.locked_call="TEST1"
        key=fp.photo_key(f)
        self.assertTrue(fp.request(s,f,now=100))
        self.assertTrue(fp.request(s,f,now=101))
        self.assertEqual(len(s.flights.photo_queue),1)
        self.assertFalse(fp.request(s,Flight(aircraft_type="UNKN"),now=101))
        with patch.object(fp,"_search",return_value=page()),patch.object(fp,"_bytes",return_value=self.raw()):
            s.flights.photos[key]=fp.lookup(f,key,time.monotonic())
        self.assertNotIn("raw",fp.public(s.flights.photos[key]))
        im=Image.new("RGBA",(480,320));hits=[];render_flights(im,s,hits)
        self.assertTrue(any(h.action=="flight_photo_full" and h.payload==key for h in hits))
        s.flights.photo_full_key=key;hits=[];render_flights(im,s,hits)
        self.assertEqual([h.action for h in hits],["flight_photo_close"])
