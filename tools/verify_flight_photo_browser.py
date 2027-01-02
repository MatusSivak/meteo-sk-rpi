"""Actual portal browser test with a simulated Commons result; no location requests."""
import io,os
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
repo=Path(__file__).resolve().parents[1]
html=(repo/"meteo_sk/portal.html").read_text()
js=(repo/"meteo_sk/portal.js").read_text().rsplit("start();",1)[0]
BASE="https://dashboard.meteosk.invalid"
ident="a"*20
plane=dict(call="DEMO314",icao="123abc",aircraft_type="A21N",registration="N123AB",lat=48.15,lon=17.1,
           heading=314,dist_km=5,speed_kmh=350,alt_m=3000,photo_key=ident,photo=None,observed=[],predicted=None)
photo=dict(id=ident,status="ok",label="Ilustračná · Airbus A321neo",artist="Example Artist",licence="CC BY-SA 4.0",
           licence_url="https://creativecommons.org/licenses/by-sa/4.0/",source="https://commons.wikimedia.org/wiki/File:Demo.jpg",title="Demo")
buf=io.BytesIO();Image.new("RGB",(400,230),"#5689ab").save(buf,"JPEG");jpg=buf.getvalue()
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROME_EXECUTABLE"),args=["--no-sandbox"])
    for w,h in [(390,844),(800,360)]:
        page=browser.new_page(viewport={"width":w,"height":h},has_touch=True,is_mobile=True)
        calls=[];errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        def route(r):
            u=r.request.url
            if u==BASE+"/portal":r.fulfill(body=html,content_type="text/html")
            elif u==BASE+"/portal.js":r.fulfill(body=js,content_type="application/javascript")
            elif u==BASE+"/api/portal/4" and r.request.method=="POST":
                calls.append(r.request.post_data_json);r.fulfill(json={})
            elif u==BASE+"/api/flight-photo/"+ident:r.fulfill(body=jpg,content_type="image/jpeg")
            else:r.abort();errors.append("unexpected request "+u)
        page.route("**/*",route);page.goto(BASE+"/portal")
        page.evaluate("d=>{view=4;data=d;selectedFlight=undefined;paint=()=>{content.innerHTML=flights(data).value};refresh=async()=>{data.planes[0].photo=window.demoPhoto;paint()};paint()}",dict(center=[48.15,17.1],range=60,age=2,planes=[plane]))
        page.evaluate("p=>window.demoPhoto=p",photo)
        assert not calls and not page.locator(".flight-photo").count()
        page.locator('[data-flight="0"]').first.click()
        page.locator(".flight-photo img").wait_for()
        assert calls==[{"action":"aircraft_photo","id":ident}]
        assert page.locator(".flight-photo").get_by_text("Example Artist",exact=False).count()==1
        assert page.locator(".flight-photo a").first.get_attribute("href")==photo["source"]
        assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+2")
        assert not errors,errors
        print(w,h,"explicit selection, photo, source and attribution passed")
        page.close()
    browser.close()
