"""Use synthetic camera footage and real MP4/GIF encoding; no printer/network access."""
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image,ImageDraw
from meteo_sk import constants as c, portal
from meteo_sk.config import merge, load_config, DisplayConfig, PrinterCameraConfig
from meteo_sk.services import timelapse as tl
from meteo_sk.services.printer_camera import PrinterCameraWorker
from meteo_sk.state import AppState,PrinterStatus
from meteo_sk.ui.renderer import UIController

class TimeLapseTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"clips"
        self.r=tl.Recorder();self.r.attach(self.root,True)
        self.wall=1700000000.;self.mono=100.
        self.ps=PrinterStatus(online=True,state="printing",filename="Bench test")
        self.image=Image.new("RGB",(480,320),"#294957")

    def tick(self,dt=0,state=None,frame=False):
        self.wall+=dt;self.mono+=dt
        if state:self.ps.state=state
        self.ps.updated_at=self.wall
        return self.r.tick(self.ps,self.image if frame else None,self.mono if frame else 0,self.wall,self.mono)

    def test_lifecycle_and_camera_wake(self):
        self.assertGreater(self.tick(),self.mono)
        self.assertEqual(self.r.snapshot()["jobs"][0]["frames"],0)
        self.assertEqual(self.tick(1,frame=True),0)
        self.assertEqual(self.r.snapshot()["jobs"][0]["frames"],1)
        self.tick(10,frame=True)
        self.assertEqual(self.r.snapshot()["jobs"][0]["frames"],1)
        self.assertEqual(self.tick(60,"paused",True),0)
        self.assertEqual(self.r.snapshot()["jobs"][0]["frames"],1)
        self.ps.online=False
        self.assertEqual(self.tick(1),0)
        self.assertIsNotNone(self.r.active)
        self.ps.online=True
        self.tick(1,"printing",True)
        self.assertEqual(self.r.snapshot()["jobs"][0]["frames"],2)
        self.tick(1,"complete",True)
        j=self.r.snapshot()["jobs"][0]
        self.assertEqual(j["state"],"pending");self.assertEqual(j["frames"],3)
        self.assertIsNone(self.r.active)
        app=AppState();worker=PrinterCameraWorker(PrinterCameraConfig(),app)
        self.assertFalse(worker._is_active())
        app.timelapse_capture_until=time.monotonic()+2
        self.assertTrue(worker._is_active())
        app.timelapse_capture_until=0
        self.assertFalse(worker._is_active())

    def test_real_encoding_and_reload(self):
        for n in range(5):
            ImageDraw.Draw(self.image).rectangle((30+n*60,60,55+n*60,100),fill="orange")
            self.tick(40,frame=True)
        self.tick(1,"complete",True)
        j=self.r.snapshot()["jobs"][0];count=j["frames"]
        self.assertTrue(self.r.process_one())
        job=self.r.snapshot()["jobs"][0]
        self.assertEqual(job["state"],"done")
        clip=self.r.media(j["id"],"clip")
        self.assertTrue(clip.stat().st_size>0)
        if shutil.which("ffmpeg"):
            self.assertEqual(job["format"],"mp4")
            subprocess.run(["ffmpeg","-v","error","-i",str(clip),"-f","null","-"],check=True,capture_output=True)
        else:
            with Image.open(clip) as im:self.assertGreater(im.n_frames,1)
        self.assertFalse(list((self.root/j["id"]).glob("[0-9]*.jpg")))
        other=tl.Recorder();other.attach(self.root,True)
        self.assertEqual(other.snapshot()["jobs"][0]["frames"],count)
        self.assertEqual(other.media(j["id"],"clip"),clip)
        with self.assertRaises(ValueError):other.media("../config","clip")
        other.delete(j["id"]);self.assertFalse(clip.exists())

    def test_fallback_gif(self):
        self.tick(frame=True)
        ImageDraw.Draw(self.image).rectangle((40,60,80,120),fill="orange")
        self.tick(40,frame=True)
        self.tick(1,"complete",True)
        with patch.object(tl.shutil,"which",return_value=None):self.r.process_one()
        j=self.r.snapshot()["jobs"][0]
        self.assertEqual(j["format"],"gif")
        with Image.open(self.r.media(j["id"],"clip")) as im:
            self.assertEqual(im.n_frames,j["frames"])
            self.assertEqual(im.size,(480,320))

    def test_restart_print_identity_quota_and_disable(self):
        self.ps.progress=25;self.ps.time_elapsed_s=1200
        self.tick(frame=True);old=self.r.active
        other=tl.Recorder();other.attach(self.root,True)
        self.r=other
        self.tick(40,frame=True)
        self.assertEqual(self.r.active,old)
        self.assertTrue(self.r.snapshot()["jobs"][0]["partial"])
        self.ps.progress=1;self.ps.time_elapsed_s=10
        self.tick(40,frame=True)
        self.assertNotEqual(self.r.active,old)
        self.assertEqual(self.r.jobs[old]["state"],"pending")
        self.r.toggle(False);self.assertIsNone(self.r.active)
        self.assertEqual(self.tick(40,frame=True),0)
        self.r.toggle(True)
        with patch.object(tl,"MAX_JOBS",2):
            self.tick(40,frame=True);self.assertIsNone(self.r.active)
            self.assertIn("plné",self.r.message)

    def test_stale_frame_and_timeout(self):
        self.tick()
        self.assertGreater(self.r.request,0)
        self.r.tick(self.ps,self.image,self.mono-20,self.wall,self.mono)
        self.assertEqual(self.r.jobs[self.r.active]["frames"],0)
        self.tick(20,frame=False)
        self.assertEqual(self.r.request,0)
        self.tick(31,frame=True)
        self.assertEqual(self.r.jobs[self.r.active]["frames"],1)
        self.tick(1,"complete",False)
        self.tick(20,"idle",False)
        self.assertIsNone(self.r.active)

    def test_menu_and_native(self):
        p=Path(self.temp.name)/"config.json"
        old=[x for x in c.DEFAULT_ORDER if x!=c.VIEW_TIMELAPSE]
        merge(p,{"display.views":old,"display.menu_version":8})
        self.assertEqual(load_config(p).display.views,c.DEFAULT_ORDER)
        merge(p,{"display.views":[c.VIEW_HOME,c.VIEW_PRINTER_CAM],"display.menu_version":8})
        self.assertEqual(load_config(p).display.views,[c.VIEW_HOME,c.VIEW_PRINTER_CAM])
        self.assertFalse(load_config(p).printer_camera.timelapse_enabled)
        app=AppState();app.timelapse=self.r
        ui=UIController(DisplayConfig(),app);ui.switch_to_view(c.VIEW_TIMELAPSE)
        before=ui.render().tobytes()
        self.tick(frame=True)
        self.assertNotEqual(before,ui.render().tobytes())
        self.assertEqual(portal.overview(app,c.VIEW_TIMELAPSE,c.DEFAULT_ORDER)["timelapse"]["active"],self.r.active)
