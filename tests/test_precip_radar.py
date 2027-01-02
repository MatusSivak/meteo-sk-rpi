"""Rainfall amount is a distinct, real SHMÚ product; never relabel CMAX."""
import datetime
import io
import json
import time
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw
from main import _populate_demo_state
from meteo_sk import constants as c, portal
from meteo_sk.config import DisplayConfig
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.state import AppState, RadarFrame
from meteo_sk.services import shmu
from meteo_sk.ui.renderer import UIController


def png():
    image = Image.new("RGBA",(800,550),(0,0,0,0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0,0,100,100),fill=(230,230,230,255))
    draw.rectangle((160,120,360,240),fill=(0,255,255,255))
    draw.rectangle((380,240,600,350),fill=(255,85,0,255))
    out = io.BytesIO()
    image.save(out,"PNG")
    return out.getvalue()


def fname(t):
    return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).strftime("pcp.1h.%Y%m%d.%H%M.0.png")


class PrecipRadarTest(unittest.TestCase):
    def test_strict_real_product_utc_and_no_future_frames(self):
        now = int(time.time()//300)*300
        names = [fname(now),fname(now-300),fname(now-300),fname(now+300),
                 fname(now-172800),"cmax.kruh.20261220.1200.0.png","../"+fname(now-600)]
        raw = json.dumps([{"product":"data.cmax","items":[{"fname":fname(now-900)}]},
                         {"product":"data.1hrain","items":[{"fname":n,"dt":123} for n in names]}]).encode()
        self.assertEqual(shmu.list_precip_frames(raw,now),[(names[0],now),(names[1],now-300)])

    def test_decoder_preserves_amount_colors_and_coverage(self):
        for accelerated in (shmu.np,None):
            with patch.object(shmu,"np",accelerated):
                im = shmu.decode_precip(png())
                self.assertEqual(im.size,(800,550))
                self.assertEqual(im.getpixel((200,160)),(0,255,255,255))
                self.assertEqual(im.getpixel((400,300)),(255,85,0,255))
                self.assertEqual(im.getpixel((10,10)),(120,130,148,65))
                self.assertEqual(im.getpixel((110,110))[3],0)
        data = io.BytesIO();Image.new("RGBA",(10,10)).save(data,"PNG")
        with self.assertRaises(ValueError):
            shmu.decode_precip(data.getvalue())

    def test_refresh_retains_frames_on_failure_and_preserves_cmax(self):
        s = AppState()
        now = int(time.time()//300)*300
        s.radar.frames = [RadarFrame(stamp=now-300)]
        raw = json.dumps([{"product":"data.1hrain","items":[{"fname":fname(t)} for t in (now,now-300)]}]).encode()
        with patch.object(shmu,"_http_get_bytes",side_effect=[raw,png(),png()]) as get:
            self.assertTrue(shmu.refresh_precip(s))
        self.assertEqual([x.stamp for x in s.radar.precip_frames],[now,now-300])
        self.assertEqual(s.radar.frames[0].stamp,now-300)
        self.assertIn("data.1hrain/"+fname(now),get.call_args_list[1][0][0])
        with patch.object(shmu,"_http_get_bytes",side_effect=OSError):
            self.assertFalse(shmu.refresh_precip(s))
        self.assertEqual(len(s.radar.precip_frames),2)
        self.assertTrue(s.radar.precip_error)

    def test_native_selection_and_independent_portal_images(self):
        s = AppState();_populate_demo_state(s)
        im = shmu.decode_precip(png())
        now = time.time()
        s.radar.precip_frames = [RadarFrame(now-i*300,raw_png=im) for i in range(3)]
        ui=UIController(DisplayConfig(),s)
        for view in (c.VIEW_RADAR_SK,c.VIEW_RADAR_LOCAL):
            ui.switch_to_view(view);ui.render()
            if s.radar_product=="precip":
                ui.handle_event(TouchEvent("tap",88,22));ui.render()
            self.assertEqual(s.radar_product,"cmax")
            ui.handle_event(TouchEvent("tap",88,22));ui.render()
            self.assertEqual(s.radar_product,"precip")
            self.assertFalse(s.radar_play)
            hits=[h for h in ui.hits if h.action=="radar_frame"]
            self.assertEqual(len(hits),3)
            ui.handle_event(TouchEvent("tap",hits[0].x0+10,20))
            self.assertEqual(s.radar_selected_stamp,hits[0].payload)
            data=portal.overview(s,view,c.DEFAULT_ORDER)
            self.assertEqual(data["rainFrames"],[f.stamp for f in s.radar.precip_frames])
            self.assertEqual(data["frames"],[f.stamp for f in s.radar.frames])
            for hd in (1,2,3):
                rain=portal.picture(s,view,0,True,hd,"precip")
                reflect=portal.picture(s,view,0,True,hd,"cmax")
                self.assertNotEqual(rain,reflect)
                self.assertEqual(Image.open(io.BytesIO(rain)).size,(480*hd,284*hd))
            self.assertEqual(s.radar_selected_stamp,hits[0].payload)
