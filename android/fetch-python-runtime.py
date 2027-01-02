#!/usr/bin/env python3
"""Download exact, pinned official runtime dependencies into a chosen directory."""
import concurrent.futures, hashlib, html.parser, json, pathlib, sys, urllib.parse, urllib.request
base=pathlib.Path(__file__).resolve().parent
lock=json.loads((base/"python-runtime-lock.json").read_text())
dest=pathlib.Path(sys.argv[1]).resolve();(dest/"wheels").mkdir(parents=True,exist_ok=True)
maven="https://repo.maven.apache.org/maven2/com/chaquo/python/"
class Links(html.parser.HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=="a":
            href=dict(attrs).get("href")
            if href:self.links.append(href)
def url_for(name):
    if not name.startswith("wheels/"):
        filename=pathlib.Path(name).name
        if filename.startswith("target-"):return maven+"target/"+lock["python"]+"-0/"+filename
        artifact=filename.split("-"+lock["chaquopy"])[0]
        return maven+"runtime/"+artifact+"/"+lock["chaquopy"]+"/"+filename
    filename=pathlib.Path(name).name
    dist,version,*_=filename.split("-");dist=dist.replace("_","-")
    if "android_" in filename:
        index="https://chaquo.com/pypi-13.1/"+dist+"/"
        with urllib.request.urlopen(index,timeout=60) as r:data=r.read().decode()
        parser=Links();parser.feed(data)
        for link in parser.links:
            target=urllib.parse.urljoin(index,link)
            if urllib.parse.unquote(urllib.parse.urlsplit(target).path).split("/")[-1]==filename:
                return target
    else:
        with urllib.request.urlopen("https://pypi.org/pypi/"+dist+"/"+version+"/json",timeout=60) as r:data=json.load(r)
        for item in data["urls"]:
            if item["filename"]==filename:return item["url"]
    raise ValueError("Missing pinned artifact: "+name)
def fetch(entry):
    name,digest=entry;path=dest/name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()==digest:return
    with urllib.request.urlopen(url_for(name),timeout=120) as r:data=r.read()
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError("Wrong artifact hash: "+name)
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);print(name,flush=True)
with concurrent.futures.ThreadPoolExecutor(5) as pool:list(pool.map(fetch,lock["sha256"].items()))
