#!/usr/bin/env python3
"""Package the verified Chaquopy 17.2 runtime and Android wheels.
Mirrors the asset layout documented by its PythonTasks.kt (MIT).
Artifact SHA-256 values are pinned; no network during build.
Build all supported ABI variants by default; METEO_ABIS may select one.
"""
import hashlib,json,os,pathlib,shutil,sys,zipfile
base=pathlib.Path(__file__).resolve().parent
repo=base.parent
src=pathlib.Path(sys.argv[1]).resolve();out=pathlib.Path(sys.argv[2]).resolve()
lock=json.loads((base/"python-runtime-lock.json").read_text())
version=lock["python"];short=".".join(version.split(".")[:2]);runtime=lock["chaquopy"]
abis=os.environ.get("METEO_ABIS",",".join(lock["abis"])).split(",")
assert abis and len(abis)==len(set(abis)) and set(abis)<=set(lock["abis"]), "Unsupported ABI"
def selected(name):
    if name.startswith("wheels/"):return name.split("/")[1] in abis
    if any(abi in name for abi in lock["abis"]):return any(abi in name for abi in abis)
    return True
for name,digest in lock["sha256"].items():
    if not selected(name):continue
    p=src/name
    assert hashlib.sha256(p.read_bytes()).hexdigest()==digest, f"Wrong dependency: {name}"
assets=out/"assets";py=assets/"chaquopy"
py.mkdir(parents=True,exist_ok=True)
dash=assets/"dashboard";dash.mkdir(exist_ok=True)
(dash/"portal.html").write_text((repo/"meteo_sk/portal.html").read_text().replace("<body>",'<body class="display-mode" data-packaged-display="1" data-apk-version="1.5">'),encoding="utf-8")
shutil.copyfile(repo/"meteo_sk/portal.js",dash/"portal.js")
shutil.copyfile(base/"CHAQUOPY-LICENSE.txt",assets/"CHAQUOPY-LICENSE.txt")
shutil.copyfile(base/"CPYTHON-LICENSE.txt",assets/"CPYTHON-LICENSE.txt")
shutil.copyfile(src/f"bootstrap-{runtime}-{short}.imy",py/"bootstrap.imy")
shutil.copyfile(src/f"target-{version}-0-stdlib-pyc.zip",py/"stdlib-common.imy")
# Python 3.11 imports _sha512 during bootstrap; 3.12 uses _sha2.
bootstrap={"_bz2","_ctypes","_datetime","_lzma","_random","_sha512","_struct","binascii","math","mmap","zlib"}
def zip_entry(z,name,b):
    dirs=pathlib.PurePosixPath(name).parents
    current=set(z.namelist())
    for d in reversed(dirs):
        if str(d)!="." and str(d)+"/" not in current:z.mkdir(str(d)+"/")
    z.writestr(name,b)

for abi in abis:
    lib=out/"lib"/abi;lib.mkdir(parents=True)
    native=py/"bootstrap-native"/abi;(native/"java").mkdir(parents=True)
    shutil.copyfile(src/f"chaquopy-{runtime}-{short}-{abi}.so",native/"java/chaquopy.so")
    shutil.copyfile(src/f"libchaquopy_java-{runtime}-{short}-{abi}.so",lib/"libchaquopy_java.so")
    with zipfile.ZipFile(src/f"target-{version}-0-{abi}.zip") as z, zipfile.ZipFile(py/f"stdlib-{abi}.imy","w",zipfile.ZIP_DEFLATED) as a:
        for name in z.namelist():
            if name.endswith("/"):continue
            if name.startswith(f"jniLibs/{abi}/"):
                (lib/pathlib.Path(name).name).write_bytes(z.read(name))
            elif name.startswith(f"lib-dynload/{abi}/"):
                fn=pathlib.Path(name).name
                if fn.split(".")[0] in bootstrap:(native/fn).write_bytes(z.read(name))
                else:zip_entry(a,fn,z.read(name))

with zipfile.ZipFile(py/"app.imy","w",zipfile.ZIP_DEFLATED) as app:
    for p in (repo/"meteo_sk").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix!=".pyc":
            zip_entry(app,p.relative_to(repo).as_posix(),p.read_bytes())
    for p in (base/"src/main/python").glob("*.py"):
        zip_entry(app,p.name,p.read_bytes())

# Pure wheels are identical for both ABI builds and included once. Native
# wheels are kept in their own ABI asset, including extension and support .so.
common={};native_reqs={abi:{} for abi in abis}
for name in lock["sha256"]:
    if not name.startswith("wheels/") or not selected(name):continue
    abi=name.split("/")[1]
    with zipfile.ZipFile(src/name) as wheel:
        target=native_reqs[abi] if "android_" in pathlib.Path(name).name else common
        for info in wheel.infolist():
            n=info.filename;p=pathlib.PurePosixPath(n)
            if info.is_dir():continue
            if p.is_absolute() or ".." in p.parts:raise ValueError(n)
            if len(p.parts)>2 and p.parts[0].endswith(".data"):
                kind=p.parts[1]
                if kind in ("purelib","platlib","data"):n="/".join(p.parts[2:])
                else:continue
            value=wheel.read(info)
            if n in target and target[n]!=value:raise ValueError("conflicting wheel file: "+n)
            target[n]=value
with zipfile.ZipFile(py/"requirements-common.imy","w",zipfile.ZIP_DEFLATED) as z:
    for n,value in sorted(common.items()):zip_entry(z,n,value)
for abi in abis:
    with zipfile.ZipFile(py/f"requirements-{abi}.imy","w",zipfile.ZIP_DEFLATED) as z:
        for n,value in sorted(native_reqs[abi].items()):zip_entry(z,n,value)
(py/"cacert.pem").write_bytes(common["certifi/cacert.pem"])
build={"python_version":short,"assets":{},"extract_packages":["meteo_sk"]}
for p in sorted(py.rglob("*")):
    if p.is_file():build["assets"][p.relative_to(py).as_posix()]=hashlib.sha1(p.read_bytes()).hexdigest()
(py/"build.json").write_text(json.dumps(build,indent=2))
shutil.copyfile(src/f"chaquopy_java-{runtime}.jar",out/"chaquopy_java.jar")
print(f"Official Python {version} runtime packaged: {', '.join(abis)}")
