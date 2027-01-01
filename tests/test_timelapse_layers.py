"""Layer scheduling, trustworthy telemetry, bounded duration and held ending."""
import io
import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

from PIL import Image
from meteo_sk.services import timelapse as tl
from meteo_sk.services.printer_telemetry import apply_creality_payload,_optional_layer
from meteo_sk.state import PrinterStatus

class LayersTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"clips"
        self.r=tl.Recorder();self.r.attach(self.root,True)
        self.ps=PrinterStatus(online=True,state="printing",filename="Layers",total_layers=150)
        self.wall=1700000000.;self.mono=100.
        self.im=Image.new("RGB",(96,64),"orange")

    def tick(self,dt=0,layer=None,frame=True,state=None):
        self.wall+=dt;self.mono+=dt
        if layer is not None:
            self.ps.layer=layer;self.ps.layer_updated_at=self.wall
        if state is not None:self.ps.state=state
        self.ps.updated_at=self.wall
        return self.r.tick(self.ps,self.im if frame else None,self.mono if frame else 0,self.wall,self.mono)

    def test_layer_trigger_not_fixed_interval_and_no_duplicates(self):
        self.tick(layer=0)
        self.assertEqual(self.r.jobs[self.r.active]["last_layer"],0)
        self.tick(45,layer=0)
        self.assertEqual(self.r.jobs[self.r.active]["frames"],1)
        self.tick(3,layer=1)
        self.tick(3,layer=4)
        j=self.r.jobs[self.r.active]
        self.assertEqual((j["frames"],j["layer_frames"],j["last_layer"]),(3,3,4))
        self.tick(20,layer=5,state="paused")
        self.assertEqual(j["frames"],3)
        self.tick(3,layer=5,state="printing")
        self.assertEqual(j["frames"],4)
        # Reboot: last captured layer must not be captured again.
        old=self.r.active
        self.r=tl.Recorder();self.r.attach(self.root,True)
        self.tick(45,layer=5)
        self.assertEqual(self.r.active,old)
        self.assertEqual(self.r.jobs[old]["frames"],4)
        # Stale/absent layer input triggers interval fallback (still a real frame).
        self.tick(tl.LAYER_FRESH+1)
        self.assertEqual(self.r.jobs[old]["time_frames"],1)
        self.tick(3,layer=6)
        self.assertEqual(self.r.jobs[old]["layer_frames"],5)
        self.tick(1,state="complete")
        self.assertEqual(self.r.jobs[old]["final_frames"],1)
        self.assertIsNone(self.r.active)

    def test_zero_without_total_is_not_proof_of_layer_support(self):
        self.ps.total_layers=0
        self.tick(layer=0)
        self.tick(31,layer=0)
        j=self.r.jobs[self.r.active]
        self.assertEqual((j["frames"],j["time_frames"],j["layer_frames"]),(2,2,0))
        self.tick(3,layer=1)
        self.assertEqual((j["frames"],j["layer_frames"]),(3,1))

    def test_layer_retry_and_stale_frame(self):
        deadline=self.tick(layer=1,frame=False)
        self.assertGreater(deadline,self.mono)
        self.tick(tl.REQUEST+1,layer=1,frame=False)
        self.assertEqual(self.r.request,0)
        self.tick(tl.LAYER_RETRY-1,layer=2,frame=True)
        self.assertEqual(self.r.jobs[self.r.active]["frames"],0)
        self.tick(1,layer=2,frame=True)
        self.assertEqual(self.r.jobs[self.r.active]["last_layer"],2)

    def test_final_frame_reserved_at_limit(self):
        self.ps.total_layers=2
        with patch.object(tl,"MAX_FRAMES",3):
            self.tick(layer=0)
            self.tick(3,layer=1)
            self.tick(3,layer=2)
            j=self.r.jobs[self.r.active];self.assertEqual(j["frames"],2)
            self.tick(1,state="complete")
            self.assertEqual(j["frames"],3)
            self.assertEqual(j["final_frames"],1)

    def test_telemetry_distinguishes_valid_zero_from_heartbeat(self):
        ps=PrinterStatus(online=True,state="printing",filename="Old",layer=20,layer_updated_at=100)
        apply_creality_payload(ps,{"printFileName":"New.gcode"},101)
        self.assertEqual(ps.layer_updated_at,0)
        apply_creality_payload(ps,{"layer":0},102)
        self.assertEqual((ps.layer,ps.layer_updated_at),(0,102))
        apply_creality_payload(ps,{"nozzleTemp":200},103)
        self.assertEqual(ps.layer_updated_at,102)
        for v in (None,True,"NaN","Inf",1.3,-1):
            self.assertIsNone(_optional_layer(v))
            apply_creality_payload(ps,{"layer":v},104)
            self.assertEqual(ps.layer_updated_at,102)
        self.assertEqual(_optional_layer("123"),123)

    def test_clip_plan_bounds_and_order(self):
        for count in (1,5,20,64,65,120,350,504,1000,2400):
            p=tl.clip_plan(count)
            self.assertEqual(p.indices[0],0);self.assertEqual(p.indices[-1],count-1)
            self.assertEqual(list(p.indices),sorted(set(p.indices)))
            self.assertGreaterEqual(p.duration,3)
            self.assertLessEqual(p.duration,30)
            self.assertEqual(p.output_frames-p.motion_frames,48)
            if count>=65:self.assertGreaterEqual(p.duration,15)
            if count>672:self.assertEqual(len(p.indices),672)

    def test_actual_mp4_and_gif_duration_final_hold(self):
        folder=Path(self.temp.name)/"source";folder.mkdir()
        count=120
        for i in range(count):
            rgb=(245,20,20) if i==count-1 else (10,30+i,180)
            Image.new("RGB",(96,64),rgb).save(folder/f"{i:06d}.jpg")
        plan=tl.clip_plan(count)
        if tl.shutil.which("ffmpeg") and tl.shutil.which("ffprobe"):
            self.assertEqual(tl.encode(folder,count),"mp4")
            clip=folder/"clip.mp4"
            meta=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=duration,nb_frames,r_frame_rate","-of","json",str(clip)],text=True))["streams"][0]
            self.assertEqual(meta["r_frame_rate"],"24/1")
            self.assertAlmostEqual(float(meta["duration"]),plan.duration,delta=1/24)
            self.assertEqual(int(meta["nb_frames"]),plan.output_frames)
            def pixel(t):
                data=subprocess.check_output(["ffmpeg","-v","error","-ss",str(t),"-i",str(clip),"-frames:v","1","-f","image2pipe","-c:v","png","pipe:1"])
                return Image.open(io.BytesIO(data)).convert("RGB").getpixel((48,32))
            self.assertGreater(pixel(plan.duration-1.9)[0],200)
            self.assertGreater(pixel(plan.duration-.15)[0],200)
            self.assertGreater(pixel(plan.duration/2)[2],120)
        with patch.object(tl.shutil,"which",return_value=None):
            self.assertEqual(tl.encode(folder,count),"gif")
        with Image.open(folder/"clip.gif") as im:
            duration=0
            for i in range(im.n_frames):
                im.seek(i);duration+=im.info["duration"]
            self.assertGreaterEqual(im.info["duration"],2000)
            self.assertAlmostEqual(duration/1000,plan.duration,delta=.011)
            self.assertEqual(im.n_frames,len(plan.indices))
