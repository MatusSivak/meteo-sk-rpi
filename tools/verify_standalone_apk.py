"""Verifies the actual APK bytes and exercises its bundled Python API/HTML.
The Android native runtime itself requires an Android device; host tests use the exact
bundled source. Browser rendering uses actual APK resources,
not a separate design mockup and not a Pi server.
"""
import base64,hashlib,io,json,os,pathlib,subprocess,sys,tempfile,zipfile
from playwright.sync_api import sync_playwright
apkfile=pathlib.Path(sys.argv[1]).resolve()
with zipfile.ZipFile(apkfile) as apk:
    names=apk.namelist()
    abis={n.split("/")[1] for n in names if n.startswith("lib/") and n.endswith("/libpython3.11.so")}
    assert abis and abis<={"armeabi-v7a","arm64-v8a"}
    for abi in abis: assert f"lib/{abi}/libchaquopy_java.so" in names
    assert "assets/dashboard/portal.html" in names
    assert "assets/dashboard/portal.js" in names
    manifest=json.loads(apk.read("assets/chaquopy/build.json"))
    for name,digest in manifest["assets"].items():
        assert hashlib.sha1(apk.read("assets/chaquopy/"+name)).hexdigest()==digest,name
    for name in names:
        if name.endswith('.imy'):assert apk.getinfo(name).compress_type==zipfile.ZIP_STORED,name
    html=apk.read("assets/dashboard/portal.html").decode()
    script=apk.read("assets/dashboard/portal.js").decode()
    code=apk.read("assets/chaquopy/app.imy")
    assert 'data-packaged-display="1"' in html
with tempfile.TemporaryDirectory() as temp:
    root=pathlib.Path(temp)
    with zipfile.ZipFile(io.BytesIO(code)) as archive:archive.extractall(root)
    sys.path.insert(0,str(root))
    import standalone
    from meteo_sk.services import weather
    # Same packaged backend implementation, isolated private app data directory.
    engine=standalone.LocalDashboard(root/"data",False)
    standalone._session=engine
    assert engine.menu()["standalone"]
    assert engine.state.place_name=="Hamuliakovo"
    for i in range(31):
        response=engine.request("GET",f"/api/portal/{i}")
        assert response["status"]==200,(i,response)
        json.loads(response["body"])
    assert engine.request("GET","/api/settings")["status"]==404
    assert engine.request("GET","/portal.js")["status"]==404
    assert engine.request("POST","/api/update","{}")["status"]==403
    response=standalone.request("GET","/api/portal")
    assert response.status==200 and response.mime=="application/json"
    if os.getenv("METEO_LIVE_WEATHER"):
        ok=weather.refresh_forecast(engine.state)
        assert ok,"Direct Open-Meteo weather request could not be completed"
        print("Direct forecast retrieved without Pi",flush=True)
    # No server HTML/script is fetched. The route intercept returns exactly
    # the assets from the signed APK and calls the local in-process backend.
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("CHROME_EXECUTABLE"),args=["--no-sandbox"])
        for w,h in ((800,360),(720,320),(960,432)):
            page=browser.new_page(viewport={"width":w,"height":h},device_scale_factor=2,has_touch=True,is_mobile=True)
            errors=[];page.on("pageerror",lambda e: errors.append(str(e)))
            calls=[]
            def local_call(source,method,path,body):
                calls.append((method,path))
                r=engine.request(method,path,body)
                return dict(code=r["status"],raw=r["body"].decode("utf-8"))
            page.expose_binding("nativeLocal",local_call)
            page.add_init_script("""window.MeteoNative={
              displayMode:()=>true,standaloneMode:()=>true,rememberView:()=>{},
              get:(seq,path)=>nativeLocal('GET',path,'').then(x=>window.meteoNativeResponse(seq,x.code,x.raw)),
              post:(seq,path,data)=>nativeLocal('POST',path,data).then(x=>window.meteoNativeResponse(seq,x.code,x.raw))
            }""")
            def route(r):
                from urllib.parse import urlsplit
                url=urlsplit(r.request.url)
                if url.hostname!="dashboard.meteosk.invalid":return r.abort()
                if url.path=="/portal":return r.fulfill(body=html,content_type="text/html")
                if url.path=="/portal.js":return r.fulfill(body=script,content_type="application/javascript")
                result=engine.request("GET",url.path+("?" + url.query if url.query else ""))
                return r.fulfill(status=result["status"],body=result.get("body",b""),content_type=result["mime"])
            page.route("**/*",route)
            page.goto("https://dashboard.meteosk.invalid/portal#19")
            page.wait_for_selector(".display-home")
            assert page.evaluate("document.body.classList.contains('display-mode')")
            assert page.evaluate("standaloneMode()")
            assert page.locator("footer").evaluate("(e)=>getComputedStyle(e).display")=="none"
            assert page.evaluate("getComputedStyle(document.querySelector('header')).visibility")== "hidden"
            assert page.evaluate("quietDisplay()")
            assert page.locator("main button[data-action='cast']").count()==0
            assert page.evaluate("document.documentElement.scrollHeight===innerHeight && content.scrollHeight<=content.clientHeight+1")
            # Navigate to the camera as seen in the user's screenshot. It stays
            # fixed, with explicit setup information rather than a Pi control.
            page.evaluate("location.hash='#0'")
            page.wait_for_function("view===0 && data!==null")
            assert page.locator("[data-action='cast']").count()==0
            assert page.evaluate("content.scrollHeight<=content.clientHeight+1 && window.scrollY===0")
            assert calls[0]==("GET","/api/portal")
            assert all(p.startswith("/api/portal") for m,p in calls)
            if w==800:
                for v in range(31):
                    page.evaluate("v=>location.hash='#'+v",v)
                    page.wait_for_function("v=>view===v && data!==null && $('#offline').hidden",arg=v,timeout=10000)
                    assert page.evaluate("content.scrollHeight<=content.clientHeight+1 && window.scrollY===0"),v
                print("All 31 actual packaged cold-state screens rendered",flush=True)
            assert not errors,errors
            print(f"Actual APK startup, home and camera, {w}×{h}: no Pi and no scrolling",flush=True)
            page.close()
        browser.close()
    # Opt-in native IP inventory: actual packaged Python receives observations.
    assert engine.request("POST","/api/portal/29",'{"action":"enable","enabled":true}')["status"]==200
    assert standalone.lan_apply("192.168.10.0/24","192.168.10.1",'[{"ip":"192.168.10.1","ms":1}]')
    assert len(json.loads(engine.request("GET","/api/portal/29")["body"])["lan"]["devices"])==1
    assert engine.request("POST","/api/portal/29",'{"action":"enable","enabled":false}')["status"]==200
    assert not standalone.lan_apply("192.168.10.0/24","192.168.10.1","[]")
print("Signed APK asset integrity and packaged standalone API verified.")
