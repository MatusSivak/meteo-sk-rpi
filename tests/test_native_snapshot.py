import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

from PIL import Image,ImageDraw
from meteo_sk.services import native_snapshot as ns
from meteo_sk.services.printer_camera import PrinterCameraWorker
from meteo_sk.state import AppState
from meteo_sk.config import PrinterCameraConfig
from meteo_sk import admin

def jpeg(size=(2304,1296)):
    im=Image.new("RGB",size,"#456172")
    ImageDraw.Draw(im).rectangle((size[0]-80,20,size[0]-20,100),fill="orange")
    b=io.BytesIO();im.save(b,"JPEG");return b.getvalue()

class Response(io.BytesIO):
    headers={"Content-Type":"image/jpeg"}

class NativeSnapshotTest(unittest.TestCase):
    def test_c100_automatic_temporary_quality(self):
        source="xiaomi://example:de@192.168.10.5?did=123&model=chuangmi.camera.077ac1&subtype=sd"
        payload={"producers":[{"url":source}]}
        high=ns.c100_hd_source(payload)
        self.assertEqual(parse_qs(urlsplit(high).query)["subtype"],["3"])
        self.assertIsNone(ns.c100_hd_source({"producers":[{"url":source.replace("077ac1","other") }]}))
        self.assertIsNone(ns.c100_hd_source({"producers":[{"url":source.replace("example","***")}]}))
        def gateway(path,timeout):
            self.assertIn("/api/streams?src=printer",path)
            return Response(json.dumps(payload).encode())
        def snapshot(path,deadline,local):
            self.assertTrue(local)
            u=urlsplit(path);q=parse_qs(u.query)
            self.assertEqual(u.netloc,"127.0.0.1:1984")
            self.assertEqual(q["src"],[high])
            self.assertTrue(q["name"][0].startswith("meteo_tl_"))
            return jpeg()
        with patch.object(ns.LOCAL_HTTP,"open",side_effect=gateway),patch.object(ns,"http_jpeg",side_effect=snapshot):
            img=ns.capture("rtsp://127.0.0.1:8554/printer",time.monotonic()+25)
        self.assertEqual(img.size,(2304,1296))
    def test_http_and_rtsp_fallback_no_resize(self):
        raw=jpeg((1920,1080))
        with patch.object(ns.urllib.request,"urlopen",return_value=Response(raw)):
            img=ns.capture("http://camera.local/snapshot",time.monotonic()+10,90,explicit=True)
        self.assertEqual(img.size,(1080,1920))
        with patch.object(ns,"gateway_hd",return_value=None),patch.object(ns,"ffmpeg_jpeg",return_value=raw):
            img=ns.capture("rtsp://192.168.1.5:554/stream1",time.monotonic()+10)
        self.assertEqual(img.size,(1920,1080))
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"sample.jpg";p.write_bytes(raw)
            if ns.shutil.which("ffmpeg"):
                self.assertEqual(ns.decode(ns.ffmpeg_jpeg(str(p),time.monotonic()+10)).size,(1920,1080))
    def test_camera_single_capture_request_and_explicit_source(self):
        app=AppState();worker=PrinterCameraWorker(PrinterCameraConfig(timelapse_stream_url="rtsp://cam.local/high"),app)
        app.timelapse_capture_until=time.monotonic()+20
        deadline=worker._native_pending();self.assertGreater(deadline,0)
        with patch("meteo_sk.services.printer_camera.capture",return_value=Image.new("RGB",(2304,1296))) as capt:
            worker._capture_native(deadline)
            capt.assert_called_once_with("rtsp://cam.local/high",deadline,0,explicit=True)
        self.assertEqual(app.timelapse_native_frame.size,(2304,1296))
        self.assertEqual(app.printer_camera.frame_img.size,(480,320))
        self.assertEqual(worker._native_pending(),0)
        self.assertFalse(worker._is_active())
        # No private URL in the admin settings response.
        with tempfile.TemporaryDirectory() as t:
            from meteo_sk.config import merge
            p=Path(t)/"config.json";merge(p,{"printer_camera.timelapse_stream_url":"rtsp://user:pass@camera.local/full"})
            self.assertNotIn("user:pass",json.dumps(admin.settings(p)))
    def test_low_resolution_gateway_falls_back(self):
        payload={"producers":[{"url":"xiaomi://id:de@192.168.10.5?did=1&model=chuangmi.camera.077ac1"}]}
        with patch.object(ns.LOCAL_HTTP,"open",return_value=Response(json.dumps(payload).encode())),patch.object(ns,"http_jpeg",return_value=jpeg((848,480))),patch.object(ns,"ffmpeg_jpeg",return_value=jpeg((1920,1080))):
            img=ns.capture("rtsp://127.0.0.1:8554/printer",time.monotonic()+25)
        self.assertEqual(img.size,(1920,1080))
