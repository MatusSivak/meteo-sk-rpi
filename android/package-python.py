#!/usr/bin/env python3
"""Package the official Chaquopy 17.2 runtime and Android wheels.
Mirrors the asset layout documented by its PythonTasks.kt (MIT).
Artifact SHA-256 values are pinned; no network during build.
"""
import hashlib,json, pathlib, shutil, sys, zipfile
base=pathlib.Path(__file__).resolve().parent
repo=base.parent
src=pathlib.Path(sys.argv[1]).resolve();out=pathlib.Path(sys.argv[2]).resolve()
lock=json.loads((base/"python-runtime-lock.json").read_text())
for name,digest in lock["sha256"].items():
    p=src/name
    assert hashlib.sha256(p.read_bytes()).hexdigest()==digest, f"Wrong dependency: {name}"
assets=out/"assets";py=assets/"chaquopy";lib=out/"lib"/"arm64-v8a"
py.mkdir(parents=True,exist_ok=True);lib.mkdir(parents=True,exist_ok=True)
dash=assets/"dashboard";dash.mkdir(exist_ok=True)
(dash/"portal.html").write_text((repo/"meteo_sk/portal.html").read_text().replace("<body>",'<body class="display-mode" data-packaged-display="1" data-apk-version="1.4">'),encoding="utf-8")
shutil.copyfile(repo/"meteo_sk/portal.js",dash/"portal.js")
shutil.copyfile(base/"CHAQUOPY-LICENSE.txt",assets/"CHAQUOPY-LICENSE.txt")
shutil.copyfile(base/"CPYTHON-LICENSE.txt",assets/"CPYTHON-LICENSE.txt")
shutil.copyfile(src/"bootstrap-17.2.0-3.12.imy",py/"bootstrap.imy")
shutil.copyfile(src/"target-3.12.15-0-stdlib-pyc.zip",py/"stdlib-common.imy")
native=py/"bootstrap-native"/"arm64-v8a";(native/"java").mkdir(parents=True,exist_ok=True)
shutil.copyfile(src/"chaquopy-17.2.0-3.12-arm64-v8a.so",native/"java/chaquopy.so")
shutil.copyfile(src/"libchaquopy_java-17.2.0-3.12-arm64-v8a.so",lib/"libchaquopy_java.so")
bootstrap={"_bz2","_ctypes","_datetime","_lzma","_random","_sha2","_struct","binascii","math","mmap","zlib"}
def zip_entry(z,name,b):
    # Explicit directory entries preserve Chaquopy AssetFinder package discovery.
    dirs=pathlib.PurePosixPath(name).parents
    current=set(z.namelist())
    for d in reversed(dirs):
        if str(d)!="." and str(d)+"/" not in current:z.mkdir(str(d)+"/")
    z.writestr(name,b)

with zipfile.ZipFile(src/"target-3.12.15-0-arm64-v8a.zip") as z, zipfile.ZipFile(py/"stdlib-arm64-v8a.imy","w",zipfile.ZIP_DEFLATED) as a:
    for name in z.namelist():
        if name.endswith("/"):continue
        if name.startswith("jniLibs/arm64-v8a/"):
            (lib/pathlib.Path(name).name).write_bytes(z.read(name))
        elif name.startswith("lib-dynload/arm64-v8a/"):
            fn=pathlib.Path(name).name
            if fn.split(".")[0] in bootstrap:(native/fn).write_bytes(z.read(name))
            else:zip_entry(a,fn,z.read(name))

with zipfile.ZipFile(py/"app.imy","w",zipfile.ZIP_DEFLATED) as app:
    for p in (repo/"meteo_sk").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix!=".pyc":
            zip_entry(app,p.relative_to(repo).as_posix(),p.read_bytes())
    for p in (base/"src/main/python").glob("*.py"):
        zip_entry(app,p.name,p.read_bytes())

# Third-party wheels are Android-compatible wheels from the official Chaquopy
# repository or platform-independent PyPI wheels, not host/Linux wheels.
# Put pure modules in common, extension-bearing distributions in the ABI zip.
common={};abi={}
for name in lock["sha256"]:
    if not name.startswith("wheels/"):continue
    with zipfile.ZipFile(src/name) as wheel:
        target=abi if "android_" in name else common
        for info in wheel.infolist():
            n=info.filename
            p=pathlib.PurePosixPath(n)
            if info.is_dir():continue
            if p.is_absolute() or ".." in p.parts:raise ValueError(n)
            # PEP 427 .data paths are placed at the actual installation target.
            if len(p.parts)>2 and p.parts[0].endswith(".data"):
                kind=p.parts[1]
                if kind in ("purelib","platlib","data"):n="/".join(p.parts[2:])
                else:continue
            value=wheel.read(info)
            if n in target and target[n]!=value:raise ValueError("conflicting wheel file: "+n)
            target[n]=value
with zipfile.ZipFile(py/"requirements-common.imy","w",zipfile.ZIP_DEFLATED) as z:
    for n,value in sorted(common.items()):zip_entry(z,n,value)
with zipfile.ZipFile(py/"requirements-arm64-v8a.imy","w",zipfile.ZIP_DEFLATED) as z:
    for n,value in sorted(abi.items()):zip_entry(z,n,value)
(py/"cacert.pem").write_bytes(common["certifi/cacert.pem"])
build={"python_version":"3.12","assets":{},"extract_packages":["meteo_sk"]}
for p in sorted(py.rglob("*")):
    if p.is_file():build["assets"][p.relative_to(py).as_posix()]=hashlib.sha1(p.read_bytes()).hexdigest()
(py/"build.json").write_text(json.dumps(build,indent=2))
shutil.copyfile(src/"chaquopy_java-17.2.0.jar",out/"chaquopy_java.jar")
print("Official Python runtime and",len(lock["sha256"])-6,"Android/Python wheels packaged")
