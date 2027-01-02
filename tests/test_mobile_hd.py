import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from main import _populate_demo_state
from meteo_sk import admin, portal, constants as c
from meteo_sk.config import CameraConfig, PrinterCameraConfig, LocalCache
from meteo_sk.state import AppState, RadarFrame
from meteo_sk.services.camera import CameraWorker
from meteo_sk.services.printer_camera import PrinterCameraWorker

def jpeg(size):
    b=io.BytesIO()
    Image.new("RGB",size,"blue").save(b,"JPEG")
    return b.getvalue()

class MobileHDTest(unittest.TestCase):
    def test_pairing_fingerprint_only(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"config.json"
            with patch("getpass.getpass", return_value="example-test-password"),patch("builtins.print"):
                admin.setup(path)
            cert=x509.load_pem_x509_certificate((path.parent/".meteo-admin"/"tls.pem").read_bytes())
            code=admin.settings(path)["android_pairing"]
            self.assertEqual(code,cert.fingerprint(hashes.SHA256()).hex(":").upper())
            self.assertEqual(len(code),95)
            self.assertNotIn("PRIVATE KEY",str(admin.settings(path)))

    def test_actual_hd_radar_and_original_panel(self):
        s=AppState();_populate_demo_state(s)
        frame=RadarFrame(stamp=time.time(),raw_png=Image.new("RGBA",(800,550),(0,128,255,90)),strikes=[(17.25,48.04)])
        s.radar.frames=[frame]
        for view in (c.VIEW_RADAR_LOCAL,c.VIEW_RADAR_SK):
            for quality in (1,2,3):
                raw=portal.picture(s,view,0,True,quality)
                self.assertEqual(Image.open(io.BytesIO(raw)).size,(480*quality,284*quality))
            a=portal.picture(s,view,0,True,3);b=portal.picture(s,view,0,False,3)
            # Map of Slovakia and local rendering are valid; lightning may be outside map.
            self.assertGreater(len(a),10000);self.assertGreater(len(b),10000)

    def test_camera_preserve_native_resolution(self):
        s=AppState()
        with tempfile.TemporaryDirectory() as root:
            normal=CameraWorker(CameraConfig(),LocalCache(Path(root)/"cache.json"),s)
            printer=PrinterCameraWorker(PrinterCameraConfig(),s)
            for view,worker,cam in ((c.VIEW_CAMERA,normal,s.camera),(c.VIEW_PRINTER_CAM,printer,s.printer_camera)):
                s.portal_until[view]=time.monotonic()+60
                for size in ((848,480),(2304,1296),(1920,1080)):
                    self.assertTrue(worker._publish_jpeg(jpeg(size)))
                    self.assertEqual(cam.frame_img.size,(480,320))
                    expected=size if size[0]<=1920 else (1920,1080)
                    self.assertEqual(cam.portal_frame_img.size,expected)
                    self.assertEqual(Image.open(io.BytesIO(portal.picture(s,view,0,False))).size,expected)
                    self.assertEqual(portal.overview(s,view,c.DEFAULT_ORDER)["cameraSize"],list(expected))
                s.portal_until[view]=0
                self.assertTrue(worker._publish_jpeg(jpeg((848,480))))
                self.assertIsNone(cam.portal_frame_img)
