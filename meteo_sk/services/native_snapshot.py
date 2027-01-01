"""One native-resolution printer camera snapshot, never the resized display frame."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from hashlib import sha256
from PIL import Image

MAX_JPEG = 12*1024**2
MAX_PIXELS = 32_000_000
C100 = "chuangmi.camera.077ac1"
# Loopback gateway requests must never inherit an HTTP proxy.
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None

LOCAL_HTTP=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())


def remaining(deadline,limit):
    seconds=min(limit,deadline-time.monotonic())
    if seconds<=0:raise TimeoutError("Snapshot deadline")
    return seconds

def decode(raw,rotate=0):
    if not raw or len(raw)>MAX_JPEG:return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>MAX_PIXELS or min(im.size)<2:return None
            img=im.convert("RGB")
        rot=int(rotate)%360
        if rot==90:img=img.transpose(Image.Transpose.ROTATE_270)
        elif rot==180:img=img.transpose(Image.Transpose.ROTATE_180)
        elif rot==270:img=img.transpose(Image.Transpose.ROTATE_90)
        return img
    except (OSError,ValueError,TypeError,Image.DecompressionBombError):return None

def http_jpeg(url,deadline,local=False):
    request=urllib.request.Request(url,headers={"User-Agent":"MeteoSK-Timelapse","Accept":"image/jpeg,multipart/x-mixed-replace"})
    opener=LOCAL_HTTP.open if local else urllib.request.urlopen
    with opener(request,timeout=remaining(deadline,12)) as response:
        if "multipart" not in (response.headers.get("Content-Type","").lower()):
            raw=response.read(MAX_JPEG+1)
            return raw if len(raw)<=MAX_JPEG else b""
        buf=bytearray()
        while time.monotonic()<deadline:
            chunk=response.read(32768)
            if not chunk:break
            buf.extend(chunk)
            soi=buf.find(b"\xff\xd8")
            if soi<0:
                if len(buf)>32768:del buf[:-1]
                continue
            if soi:del buf[:soi]
            end=buf.find(b"\xff\xd9",2)
            if end>=0:return bytes(buf[:end+2]) if end+2<=MAX_JPEG else b""
            if len(buf)>MAX_JPEG:break
        return b""

def c100_hd_source(payload):
    """Only update quality on the exact known C100 producer, not other cameras."""
    if not isinstance(payload,dict):return None
    producers=payload.get("producers")
    if not isinstance(producers,list):return None
    for producer in producers:
        if not isinstance(producer,dict):continue
        source=producer.get("url")
        if not isinstance(source,str) or len(source)>4096:continue
        try:
            u=urllib.parse.urlsplit(source)
            if u.scheme!="xiaomi" or not u.hostname or "*" in source:continue
            query=urllib.parse.parse_qsl(u.query,keep_blank_values=True)
            if dict(query).get("model")!=C100:continue
            query=[(k,v) for k,v in query if k!="subtype"]+[("subtype","3")]
            return urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(query)))
        except ValueError:continue
    return None

def gateway_hd(url,deadline,rotate):
    """Read only the configured loopback stream. Ask go2rtc for a temporary
    high-quality C100 snapshot; do not write its YAML or replace live streams.
    """
    u=urllib.parse.urlsplit(url)
    if u.scheme!="rtsp" or u.hostname not in ("127.0.0.1","localhost") or u.port not in (None,8554):return None
    name=urllib.parse.unquote(u.path.lstrip("/"))
    if not name or len(name)>200:return None
    try:
        query=urllib.parse.urlencode({"src":name})
        with LOCAL_HTTP.open("http://127.0.0.1:1984/api/streams?"+query,timeout=remaining(deadline,2)) as r:
            raw=r.read(128001)
        if len(raw)>128000:return None
        src=c100_hd_source(json.loads(raw))
        if not src:return None
        # The API's temporary name is scoped to the exact source; never put the
        # source credentials in a public portal, persistent config or app log.
        alias="meteo_tl_"+sha256(src.encode()).hexdigest()[:20]
        query=urllib.parse.urlencode({"src":src,"name":alias,"timeout":"9s"})
        img=decode(http_jpeg("http://127.0.0.1:1984/api/frame.jpeg?"+query,deadline,True),rotate)
        # A low stream or a startup SD frame isn't accepted as the HD upgrade.
        if img is not None and max(img.size)>=1920 and min(img.size)>=1080:return img
    except (OSError,ValueError,TypeError,TimeoutError):pass
    return None

def ffmpeg_jpeg(url,deadline):
    if not shutil.which("ffmpeg"):return b""
    cmd=["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-threads","1"]
    if urllib.parse.urlsplit(url).scheme.lower() in ("rtsp","rtsps"):cmd += ["-rtsp_transport","tcp"]
    cmd += ["-i",url,"-map","0:v:0","-an","-sn","-dn","-frames:v","1","-threads","1",
            "-c:v","mjpeg","-q:v","3","-f","image2pipe","pipe:1"]
    res=subprocess.run(cmd,check=True,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                       timeout=remaining(deadline,15))
    return res.stdout if len(res.stdout)<=MAX_JPEG else b""

def capture(url,deadline,rotate=0,explicit=False):
    if not url:return None
    try:
        if not explicit:
            frame=gateway_hd(url,deadline-4,rotate)
            if frame is not None:return frame
        scheme=urllib.parse.urlsplit(url).scheme.lower()
        raw=http_jpeg(url,deadline) if scheme in ("http","https") else ffmpeg_jpeg(url,deadline) if scheme in ("rtsp","rtsps") else b""
        return decode(raw,rotate)
    except (OSError,ValueError,TypeError,subprocess.SubprocessError,TimeoutError):return None
