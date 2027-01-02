"""Browser regression for saved BGG archives. Real user archives remain private.
Optional BGG_HOT_MHT / BGG_BEST_MHT environment variables test local originals.
Set CHROME_EXECUTABLE for an existing Chromium/Chrome. No external network."""
import base64
import os
from pathlib import Path
import quopri
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
html=(root/"meteo_sk/portal.html").read_text()
js=(root/"meteo_sk/portal.js").read_text().rsplit("start();",1)[0]
BASE="https://dashboard.meteosk.invalid"
def fixture(tab,encoding="binary",wrong_rank=False,evil=False):
    uri="https://boardgamegeek.com/"+("trends/bestsellers" if tab else "hotness")
    source=f"""<html><head><script>window.archiveExecuted=true</script></head><body>
    <a href="https://boardgamegeek.com/boardgame/999/sponsor">Sponsor, not ranked</a>
    <img src="https://never.invalid/private.jpg">
    <ol class="numbered-game-list">
    <li class="numbered-game-list__item"><h2 class="numbered-game-list__position"><span>Position </span>1</h2>
    <h3><a class="stretched-link" href="https://{'evil.invalid' if evil else 'boardgamegeek.com'}/boardgame/123/demo">Évora &amp; Ocean</a></h3></li>
    <li class="numbered-game-list__item"><h2 class="numbered-game-list__position"><span>Position </span>{3 if wrong_rank else 2}</h2>
    <h3><a class="stretched-link" href="https://boardgamegeek.com/boardgameexpansion/456/demo">Demo Expansion</a></h3></li></ol></body></html>"""
    if encoding=="quoted-printable":source=quopri.encodestring(source.encode("utf-8")).decode()
    elif encoding=="base64":source=base64.b64encode(source.encode()).decode()
    boundary="----SyntheticBoundary42"
    return f"""From: <Saved by Blink>
Snapshot-Content-Location: {uri}
MIME-Version: 1.0
Content-Type: multipart/related;
    type="text/html";
    boundary="{boundary}"

--{boundary}
Content-Type: text/html
Content-Transfer-Encoding: {encoding}
Content-Location: {uri}

{source}
--{boundary}--
""".replace("\n","\r\n")

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get("CHROME_EXECUTABLE"),args=["--no-sandbox"])
    page=browser.new_page(viewport={"width":390,"height":844},has_touch=True,is_mobile=True)
    requests=[];errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    def route(r):
        url=r.request.url
        if url==BASE+"/portal":r.fulfill(body=html,content_type="text/html")
        elif url==BASE+"/portal.js":r.fulfill(body=js,content_type="application/javascript")
        elif url==BASE+"/api/portal/25":
            payload=r.request.post_data_json;requests.append(payload)
            games=[{"title":line.split(" | ",1)[1]} for line in payload["text"].splitlines()]
            r.fulfill(json={"text":payload["text"],"games":games,"count":len(games)})
        else:
            errors.append("Unexpected request "+url);r.abort()
    page.route("**/*",route)
    page.goto(BASE+"/portal")
    for enc in ("binary","quoted-printable","base64"):
        assert page.evaluate("raw=>bggArchive(raw,0)",fixture(0,enc))=="123 | Évora & Ocean\n456 | Demo Expansion",enc
    for raw,tab in [(fixture(0),1),(fixture(0,wrong_rank=True),0),(fixture(0,evil=True),0),("not MHT",0)]:
        assert page.evaluate("([raw,tab])=>{try{bggArchive(raw,tab);return false}catch{return true}}",[raw,tab])
    # Fixture-independent test using both actual user-saved page files when supplied.
    for tab,key,n in [(0,"BGG_HOT_MHT",50),(1,"BGG_BEST_MHT",25)]:
        path=os.environ.get(key)
        if path:
            extracted=page.evaluate("([raw,tab])=>bggArchive(raw,tab)",[Path(path).read_text(encoding="utf-8",errors="replace"),tab])
            rows=extracted.splitlines()
            assert len(rows)==n and len({row.split(" | ")[0] for row in rows})==n
            print(key,n,rows[0],rows[-1])
    # Exercise actual browser file chooser and portal preview flow. Only extracted
    # ID + name rows may become a JSON request, and save requires another click.
    page.evaluate("()=>{tab=1;view=25;bggImport()}")
    selected=Path(os.environ["BGG_BEST_MHT"]).read_bytes() if os.environ.get("BGG_BEST_MHT") else fixture(1,"quoted-printable").encode()
    page.locator("#bgg-file").set_input_files({"name":"saved.mht","mimeType":"application/octet-stream","buffer":selected})
    page.locator("#bgg-save").wait_for(state="visible")
    assert len(requests)==1 and requests[0]["action"]=="import_preview"
    assert requests[0]["tab"]==1 and "Snapshot-Content-Location" not in requests[0]["text"] and "Sponsor" not in requests[0]["text"]
    assert page.locator("#bgg-preview li").count()==(25 if os.environ.get("BGG_BEST_MHT") else 2)
    assert not page.evaluate("Boolean(window.archiveExecuted)")
    # Prevent refresh from making unrelated requests in this focused test.
    page.evaluate("refresh=async()=>{}")
    page.locator("#bgg-save").click()
    assert len(requests)==2 and requests[1]["action"]=="import"
    assert requests[1]["text"]==requests[0]["text"]
    assert not errors,errors
    browser.close()
    print("MHT encodings, ranked integrity, inert HTML, real file selection/preview/save, no raw archive upload passed.")
