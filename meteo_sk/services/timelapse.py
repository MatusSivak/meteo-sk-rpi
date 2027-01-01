"""Private, bounded print time-lapses. Reuses the existing printer camera worker."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import uuid
from io import BytesIO
from dataclasses import dataclass
from tempfile import TemporaryDirectory

from PIL import Image, GifImagePlugin

from ..config import write_private

ID = re.compile(r"[0-9a-f]{32}")
LEGACY_FPS = 12
FPS = 24
FINAL_HOLD = 2
INTERVAL = 30
LAYER_FRESH = 300
LAYER_RETRY = 5
LAYER_GAP = 2
MAX_FRAMES = 2400
MAX_JOBS = 30
MAX_BYTES = 1024**3
RESERVE = 128*1024**2
FRESH = 35
REQUEST = 28
MAX_WIDTH = 3840
MAX_HEIGHT = 3840
OFFLINE_END = 3*3600


@dataclass(frozen=True)
class ClipPlan:
    indices: tuple[int,...]
    motion_frames: int
    @property
    def output_frames(self):return self.motion_frames+FPS*FINAL_HOLD
    @property
    def duration(self):return self.output_frames/FPS
    @property
    def rate(self):return f"{len(self.indices)*FPS}/{self.motion_frames}"

def clip_plan(count):
    """15–30 seconds for ordinary prints. Short prints remain short rather
    than inventing intermediate images. For long prints sample evenly while
    preserving the first and final captured image.
    """
    if type(count) is not int or count<1 or count>MAX_FRAMES:raise ValueError("Invalid frame count")
    motion=min(28.,max(1.,min(13.,count/5),count/18))
    motion_frames=round(motion*FPS)
    keep=min(count,motion_frames)
    indices=tuple(round(i*(count-1)/(keep-1)) for i in range(keep)) if keep>1 else (count-1,)
    return ClipPlan(indices,motion_frames)

def encode(folder: Path, count: int) -> str:
    """H.264 MP4 with adaptive cadence, last image held for two seconds."""
    plan=clip_plan(count)
    # Leave space for temporary output without risking the application SD card.
    if shutil.disk_usage(folder).free < RESERVE + min(512*1024**2, len(plan.indices)*350000):
        raise OSError("Insufficient encoding space")
    mp4 = folder/"clip.tmp.mp4"
    gif = folder/"clip.tmp.gif"
    try:
        if shutil.which("ffmpeg"):
            # Hard links avoid copying/decompressing unused high-resolution frames.
            # The temp directory is owned by this app and disappears after encoding.
            try:
                with TemporaryDirectory(prefix="selected-",dir=folder) as temp:
                    for n,index in enumerate(plan.indices):
                        source=folder/f"{index:06d}.jpg"
                        dest=Path(temp)/f"{n:06d}.jpg"
                        if source.is_symlink() or not source.is_file():raise OSError("Invalid source image")
                        try:os.link(source,dest)
                        except OSError:os.symlink(source.resolve(),dest)
                    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                           "-threads", "1", "-framerate", plan.rate, "-start_number", "0",
                           "-i", str(Path(temp)/"%06d.jpg"), "-vf",f"fps={FPS},tpad=stop_mode=clone:stop_duration={FINAL_HOLD}",
                           "-frames:v",str(plan.output_frames),"-an", "-c:v", "libx264",
                           "-threads", "1", "-preset", "ultrafast", "-crf", "26",
                           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4)]
                    if shutil.which("nice"):cmd=["nice","-n","10"]+cmd
                    subprocess.run(cmd, check=True, timeout=max(600,min(4*3600,plan.output_frames*6)), stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
                if 0<mp4.stat().st_size<=512*1024**2:
                    os.replace(mp4, folder/"clip.mp4")
                    return "mp4"
            except (OSError, subprocess.SubprocessError):
                pass
        mp4.unlink(missing_ok=True)
        # Memory-bounded animated GIF fallback. The last selected image is
        # held for the exact same ending interval, with centisecond rounding.
        motion_cs=round(plan.motion_frames/FPS*100)
        with gif.open("wb") as stream:
            for n,index in enumerate(plan.indices):
                source=folder/f"{index:06d}.jpg"
                if source.is_symlink():raise OSError("Invalid source image")
                with Image.open(source) as im:frame=im.convert("RGB").quantize(colors=128)
                if n==0:
                    header,_ = GifImagePlugin.getheader(frame,info={"loop":0})
                    for block in header:stream.write(block)
                delay=(round((n+1)*motion_cs/len(plan.indices))-round(n*motion_cs/len(plan.indices)))*10
                if n==len(plan.indices)-1:delay+=FINAL_HOLD*1000
                for block in GifImagePlugin.getdata(frame,duration=delay,disposal=2,include_color_table=True):
                    stream.write(block)
                if stream.tell()>512*1024**2:raise OSError("Clip too large")
            stream.write(b";")
        os.replace(gif, folder/"clip.gif")
        return "gif"
    finally:
        mp4.unlink(missing_ok=True)
        gif.unlink(missing_ok=True)


class Recorder:
    """Single recorder/encoder per app, metadata remains across app upgrades."""
    def __init__(self):
        self.lock=threading.RLock()
        self.root=None
        self.enabled=False
        self.jobs={}
        self.active=None
        self.message="Automatický záznam vypnutý"
        self.request=0.
        self.request_start=0.
        self.due=0.
        self.layer_due=0.
        self.finishing=None
        self.last_frame=0.
        self.ready=threading.Event()
        self.used=0

    def _folder(self, ident):
        if self.root is None or not isinstance(ident,str) or not ID.fullmatch(ident):
            raise ValueError("Invalid id")
        folder=self.root/ident
        if folder.is_symlink():raise ValueError("Invalid record")
        return folder

    def _write(self,j):
        write_private(self._folder(j["id"])/"meta.json",json.dumps(j,ensure_ascii=False,separators=(",",":")).encode())

    def attach(self, root, enabled):
        with self.lock:
            self.root=Path(root)
            self.enabled=enabled is True
            try:
                if self.root.is_symlink():raise OSError("Invalid storage")
                self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
                self.root.chmod(0o700)
                for folder in self.root.iterdir():
                    if not folder.is_dir() or folder.is_symlink() or not ID.fullmatch(folder.name):continue
                    try:
                        # A terminated encoder can leave hardlinks to JPEGs.
                        # Remove only its private temporary selection directories.
                        for temporary in folder.glob("selected-*"):
                            if temporary.is_dir() and not temporary.is_symlink():shutil.rmtree(temporary)
                        meta=folder/"meta.json"
                        if meta.is_symlink() or meta.stat().st_size>65536:continue
                        j=json.loads(meta.read_text())
                        if not isinstance(j,dict) or j.get("id")!=folder.name or j.get("state") not in ("recording","pending","encoding","done","error"):continue
                        if not isinstance(j.get("name"),str) or not all(type(j.get(k)) in (int,float) and math.isfinite(j[k]) and j[k]>=0 for k in ("start","last","elapsed","progress","frames")):continue
                        # Derive the frame count from actual contiguous files; tolerate a crash between frame and manifest.
                        if j["state"]!="done":
                            n=0
                            while n<MAX_FRAMES and (folder/f"{n:06d}.jpg").is_file() and not (folder/f"{n:06d}.jpg").is_symlink():n+=1
                            j["frames"]=n
                            if j["state"]=="encoding":j["state"]="pending"
                            if j["state"]=="recording":
                                if self.active is None:self.active=j["id"]
                                else:j.update(state="pending",outcome="Prerušené",end=j["last"])
                        else:
                            fmt=j.get("format")
                            if fmt not in ("mp4","gif") or not (folder/("clip."+fmt)).is_file() or (folder/("clip."+fmt)).is_symlink():
                                j.update(state="error",format=None)
                        if not (type(j.get("width")) is int and type(j.get("height")) is int and 2<=j["width"]<=MAX_WIDTH and 2<=j["height"]<=MAX_HEIGHT):
                            j["width"]=j["height"]=None
                            for imgfile in (folder/"000000.jpg",folder/"poster.jpg"):
                                try:
                                    if imgfile.is_symlink():continue
                                    with Image.open(imgfile) as im:
                                        w,h=im.size
                                    if 2<=w<=MAX_WIDTH and 2<=h<=MAX_HEIGHT:
                                        j.update(width=w,height=h);break
                                except (OSError,ValueError):pass
                        for key in ("layer_frames","time_frames","final_frames"):
                            value=j.get(key,0)
                            j[key]=value if type(value) is int and 0<=value<=j["frames"] else 0
                        if "capture_mode" not in j:
                            j["time_frames"]=j["frames"]
                            j["capture_mode"]="time"
                        if type(j.get("last_layer")) is not int or j["last_layer"]<0:
                            j["last_layer"]=None
                        if type(j.get("total_layers")) is not int or j["total_layers"]<0:
                            j["total_layers"]=0
                        duration=j.get("duration_s")
                        if type(duration) not in (int,float) or not math.isfinite(duration) or duration<=0:
                            j["duration_s"]=j["frames"]/LEGACY_FPS if j["state"]=="done" else None
                        self.jobs[j["id"]]=j
                    except (OSError,ValueError,TypeError,KeyError):continue
                self._size()
                self.message="Čakám na tlač" if self.enabled else "Automatický záznam vypnutý"
                self.ready.set()
            except OSError:
                self.message="Úložisko nedostupné"
                self.root=None
                self.enabled=False

    def _size(self):
        self.used=0
        if self.root:
            for ident in self.jobs:
                try:
                    self.used+=sum(f.stat().st_size for f in self._folder(ident).iterdir() if f.is_file() and not f.is_symlink())
                except OSError:pass
        return self.used

    def _space(self):
        return bool(self.root and self._size()<MAX_BYTES and shutil.disk_usage(self.root).free>RESERVE)

    def toggle(self,enabled):
        with self.lock:
            self.enabled=bool(enabled) and self.root is not None
            self.message="Čakám na tlač" if self.enabled else "Automatický záznam vypnutý"
            if not self.enabled and self.active:
                self._finish("Záznam zastavený",time.time())

    def _begin(self,ps,now):
        if len(self.jobs)>=MAX_JOBS or not self._space():
            self.message="Úložisko plné · uvoľni miesto"
            return None
        ident=uuid.uuid4().hex
        folder=self._folder(ident);folder.mkdir(mode=0o700)
        j=dict(id=ident,name=(ps.filename or "3D výtlačok")[:180],state="recording",
               start=now,last=now,end=None,elapsed=max(0,ps.time_elapsed_s),
               progress=max(0,min(100,ps.progress)),frames=0,outcome="",
               partial=ps.time_elapsed_s>90 or ps.progress>3,format=None,width=None,height=None,
               last_layer=None,total_layers=0,layer_frames=0,time_frames=0,final_frames=0,
               capture_mode="time",duration_s=None,clip_frames=None)
        self._write(j)
        self.jobs[ident]=j;self.active=ident
        self.due=0.;self.layer_due=0.;self.request=0.;self.finishing=None;self.last_frame=0.
        return j

    def _finish(self,outcome,now):
        if self.active is None:return
        j=self.jobs[self.active]
        j.update(state="pending" if j["frames"] else "error",outcome=outcome,end=now,partial=j.get("partial",False) or outcome!="Dokončené")
        self._write(j)
        self.active=None;self.request=0.;self.finishing=None
        self.message="Spracúvam video" if j["frames"] else "Žiadne snímky"
        self.ready.set()

    def _frame(self,j,image,now,mode="time",layer=None):
        if not self._space():
            self.message="Úložisko plné"
            j["partial"]=True;self._write(j);return False
        if j["frames"]>=MAX_FRAMES:
            self.message="Limit snímok dosiahnutý"
            j["partial"]=True;self._write(j);return False
        # Native optics/stream resolution, not the 480x320 screen crop.
        # Cap extreme inputs at 4K dimensions; retain aspect ratio and never upscale.
        image=image.convert("RGB")
        image.thumbnail((3840,2160) if image.width>=image.height else (2160,3840),Image.Resampling.LANCZOS)
        w,h=image.size
        w-=w%2;h-=h%2
        if w<2 or h<2:return False
        image=image.crop((0,0,w,h))
        if not j.get("width") or not j.get("height"):
            j.update(width=w,height=h)
        target=(j["width"],j["height"])
        if w<target[0] or h<target[1]:
            # Don't dilute an HD print with a low-resolution failover frame.
            j["partial"]=True;self.message="Zdroj znížil rozlíšenie";self._write(j)
            return False
        if image.size!=target:
            image.thumbnail(target,Image.Resampling.LANCZOS)
            fitted=Image.new("RGB",target)
            fitted.paste(image,((target[0]-image.width)//2,(target[1]-image.height)//2))
            image=fitted
        raw=BytesIO();image.save(raw,"JPEG",quality=88,optimize=False)
        if self.used+2*len(raw.getvalue())>MAX_BYTES:
            self.message="Úložisko plné";j["partial"]=True;self._write(j);return False
        folder=self._folder(j["id"])
        write_private(folder/f"{j['frames']:06d}.jpg",raw.getvalue())
        # Last frame is poster/thumbnail, kept after the temporary frames are removed.
        poster=image.copy();poster.thumbnail((480,320),Image.Resampling.LANCZOS)
        preview=BytesIO();poster.save(preview,"JPEG",quality=82)
        write_private(folder/"poster.jpg",preview.getvalue())
        j["frames"]+=1;j["last"]=now
        if mode=="layer":
            j["last_layer"]=layer
            j["layer_frames"]+=1
        elif mode=="final":j["final_frames"]+=1
        else:j["time_frames"]+=1
        self._write(j);self.used+=len(raw.getvalue())
        return True

    def tick(self,ps,frame,frame_ts,now,mono):
        """Return monotonic camera request deadline (zero means no background capture)."""
        with self.lock:
            if self.root is None:return 0.
            try:return self._tick(ps,frame,frame_ts,now,mono)
            except OSError:
                self.message="Úložisko nedostupné"
                self.request=0.
                return 0.

    def _tick(self,ps,frame,frame_ts,now,mono):
        if not self.enabled:
            if self.active:self._finish("Záznam zastavený",now)
            self.message="Automatický záznam vypnutý"
            return 0.
        fresh=ps.online and 0<=now-ps.updated_at<=FRESH
        active=fresh and ps.state in ("printing","paused")
        j=self.jobs.get(self.active)
        if j and active:
            # Do not splice a new file, or same filename restarted at zero, into an old print.
            different=bool(ps.filename and j["name"]!="3D výtlačok" and ps.filename[:180]!=j["name"])
            restarted=ps.time_elapsed_s+90<j["elapsed"] and ps.progress+5<j["progress"]
            if different or restarted:
                self._finish("Prerušené",now);j=None
        if j is None and active:
            j=self._begin(ps,now)
        if j is None:
            if not active:
                self.message="Spracúvam video" if any(x["state"] in ("pending","encoding") for x in self.jobs.values()) else ("Čakám na tlač" if fresh else "Čakám na tlačiareň")
            return 0.
        if not fresh:
            self.request=0.
            self.message="Čakám na tlačiareň"
            if now-j["last"]>OFFLINE_END:self._finish("Prerušené spojenie",now)
            return 0.
        if active:
            if j["name"]=="3D výtlačok" and ps.filename:j["name"]=ps.filename[:180]
            j["elapsed"]=max(j["elapsed"],ps.time_elapsed_s);j["progress"]=max(j["progress"],ps.progress)
            if ps.state=="paused":
                self.request=0.;self.message="Tlač pozastavená";return 0.
            self.finishing=None
        elif ps.state in ("complete","idle","error"):
            completed=ps.state=="complete" or (ps.state=="idle" and j["progress"]>=99.5)
            if not completed:
                self._finish("Tlač prerušená",now);return 0.
            if self.finishing is None:
                self.finishing=mono+REQUEST
                self.request=0.;self.due=0.
        else:
            self.request=0.;return 0.
        # A layer timestamp is distinct from general printer heartbeat freshness.
        # Creality may report only changed layers; allow long layers before fallback.
        layer_valid=(active and type(ps.layer) is int and ps.layer>=0 and
                     (ps.layer>0 or ps.total_layers>0) and
                     ps.layer_updated_at>0 and 0<=now-ps.layer_updated_at<=LAYER_FRESH and
                     ps.layer_updated_at>=j["start"]-LAYER_FRESH)
        if layer_valid and ps.total_layers>0 and ps.layer>ps.total_layers:layer_valid=False
        if ps.total_layers>0:j["total_layers"]=max(j["total_layers"],ps.total_layers)
        mode="final" if self.finishing is not None else "layer" if layer_valid else "time"
        j["capture_mode"]=mode
        if self.request and mono>=self.request:
            self.request=0.;self.due=mono+INTERVAL;self.layer_due=mono+LAYER_RETRY
            self.message="Čakám na kameru"
        # One capture per observed layer (or a bounded stride for exceptionally
        # long prints). A busy camera can skip layers; never create fake frames.
        stride=max(1,math.ceil(j["total_layers"]/max(1,MAX_FRAMES-1)))
        previous=j.get("last_layer")
        new_layer=(previous is None or ps.layer>=previous+stride or
                   (ps.layer==j["total_layers"] and ps.layer>previous))
        due=(self.finishing is not None or
             (mode=="layer" and new_layer and mono>=self.layer_due) or
             (mode=="time" and mono>=self.due))
        limit=MAX_FRAMES if self.finishing is not None else MAX_FRAMES-1
        if due and not self.request and j["frames"]<limit:
            self.request_start=mono
            self.request=mono+REQUEST
        if self.request and frame is not None and frame_ts>self.last_frame and frame_ts>=self.request_start and 0<=mono-frame_ts<=4:
            # The camera may have crossed a layer boundary while opening; use
            # the latest reported layer at capture time, never label lost layers.
            stored=False
            if mode!="layer" or new_layer:
                stored=self._frame(j,frame,now,mode,ps.layer if mode=="layer" else None)
            if stored:
                self.last_frame=frame_ts
                self.message="Nahrávam podľa vrstiev" if mode=="layer" else "Nahrávam časozber"
            self.request=0.
            self.layer_due=mono+(LAYER_GAP if stored else LAYER_RETRY)
            self.due=mono+max(INTERVAL,math.ceil(max(0,ps.time_elapsed_s+ps.time_left_s)/1800))
            if self.finishing is not None:
                if not stored:j["partial"]=True
                self._finish("Dokončené",now);return 0.
        if self.finishing is not None and mono>=self.finishing:
            j["partial"]=True
            self._finish("Dokončené",now);return 0.
        if j["frames"]>=limit:
            if self.finishing is None:
                j["partial"]=True;self.message="Limit snímok · čakám na koniec"
            self.request=0.
        elif self.request:self.message="Čakám na snímku" if not j["frames"] else ("Nahrávam podľa vrstiev" if mode=="layer" else "Nahrávam časozber")
        elif mode=="layer":self.message="Čakám na ďalšiu vrstvu"
        return self.request

    def process_one(self):
        with self.lock:
            j=next((x for x in self.jobs.values() if x["state"]=="pending"),None)
            if j is None:return False
            j["state"]="encoding";self._write(j)
            folder=self._folder(j["id"]);count=j["frames"]
        try:
            fmt=encode(folder,count)
        except (OSError,ValueError,subprocess.SubprocessError):
            with self.lock:
                j.update(state="error",format=None)
                self._write(j)
            return True
        with self.lock:
            # Final video replaces the temporary frames. Check final retained size
            # before deleting source frames; preserve footage for retry if too large.
            frame_bytes=sum((folder/f"{i:06d}.jpg").stat().st_size for i in range(count))
            if self._size()-frame_bytes>MAX_BYTES:
                (folder/("clip."+fmt)).unlink(missing_ok=True)
                j.update(state="error",format=None)
                self._write(j)
                return True
            plan=clip_plan(count)
            j.update(state="done",format=fmt,duration_s=plan.duration,clip_frames=len(plan.indices))
            self._write(j)
            for i in range(count):(folder/f"{i:06d}.jpg").unlink(missing_ok=True)
            self._size()
        return True

    def snapshot(self):
        with self.lock:
            return dict(enabled=self.enabled,status=self.message,used=self.used,limit=MAX_BYTES,
                        active=self.active,available=self.root is not None,jobs=[
                            {k:j.get(k) for k in ("id","name","state","start","end","frames","outcome","partial","format","width","height","capture_mode","last_layer","total_layers","layer_frames","time_frames","final_frames","duration_s","clip_frames")}
                            for j in sorted(self.jobs.values(),key=lambda x:x["start"],reverse=True)[:MAX_JOBS]])

    def media(self,ident,kind):
        with self.lock:
            j=self.jobs.get(ident) if isinstance(ident,str) else None
            if not j:raise ValueError("Unknown record")
            folder=self._folder(ident)
            if kind=="poster":p=folder/"poster.jpg"
            elif kind=="clip" and j["state"]=="done" and j["format"] in ("mp4","gif"):p=folder/("clip."+j["format"])
            else:raise ValueError("Media unavailable")
            if p.is_symlink() or not p.is_file():raise ValueError("Media unavailable")
            return p

    def delete(self,ident):
        with self.lock:
            j=self.jobs.get(ident) if isinstance(ident,str) else None
            if not j or j["state"] in ("recording","pending","encoding"):raise ValueError("Cannot delete")
            shutil.rmtree(self._folder(ident))
            del self.jobs[ident]
            self._size()

    def retry(self,ident):
        with self.lock:
            j=self.jobs.get(ident) if isinstance(ident,str) else None
            if not j or j["state"]!="error" or not j["frames"]:raise ValueError("Cannot retry")
            j["state"]="pending";self._write(j);self.ready.set()


def run(s,rec):
    from dataclasses import replace
    while not s.stop_event.is_set():
        with s.lock:
            ps=replace(s.printer_status)
            frame,frame_ts=s.timelapse_native_frame,s.timelapse_native_ts
        before=rec.snapshot()
        deadline=rec.tick(ps,frame,frame_ts,time.time(),time.monotonic())
        after=rec.snapshot()
        with s.lock:
            if not rec.snapshot()["enabled"]:deadline=0.
            if deadline>s.timelapse_capture_until:s.printer_cam_wake.set()
            s.timelapse_capture_until=deadline
            if not deadline:s.timelapse_native_frame=None
            if before!=after:s.generation+=1
        s.stop_event.wait(1)

def run_encoder(s,rec):
    while not s.stop_event.is_set():
        try:
            if rec.process_one():
                s.bump()
                continue
        except OSError:pass
        rec.ready.wait(3);rec.ready.clear()
