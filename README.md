# Meteo SK 8.0 — Raspberry Pi 3B + 3.5" 480×320 (XPT2046)

Full-featured port & landscape upgrade of **Meteo SK 8.0** from ESP32-C3 (240×240 round) to **Raspberry Pi 3B + 3.5" 480×320 SPI TFT + XPT2046 resistive touchscreen**.

Runs directly on the Linux framebuffer (`/dev/fb1` or `/dev/fb0`) with zero X11/Wayland desktop overhead (works great on **Raspberry Pi OS Lite**), and also supports Pygame/X11 for desktop testing.

## Dashboard, monitoring and mobile administration

[Slovenský návod na aktualizáciu a nastavenie](PREHLAD.md)

Default speed tests transfer 16 MiB down and 2 MiB up every ten minutes (2.53 GiB/day plus overhead), even with an existing config. Set `internet.enabled` to `false` to disable both tests and minute connectivity checks. Use `internet.upload_mib` of zero for download only.

Run `bash install.sh` after updating to install the new dependencies. Mobile administration is disabled by default. Run `.venv/bin/python main.py --setup-admin` as the service user, restart the service and verify the displayed SHA-256 certificate fingerprint before logging in from your private network. Keep the port private. The live preview can include camera and calendar data. See [PREHLAD.md](PREHLAD.md) for all settings and data sources.

Open apps on the display from the mobile overview or touchscreen. The home screen adapts to commuting hours and evenings. On a Git installation of `main`, opt into nightly application updates using `bash install.sh --auto-update` or the mobile settings. This runs code from that branch as the service user. The launcher checks out separate Git worktrees and falls back if the new app fails its startup check. The original checkout stays at the manually installed version. See [PREHLAD.md](PREHLAD.md) for rollback and configuration backup details.

## Features (30 views + Quick Launcher)

| # | View | Highlights |
|---|---|---|
| 0 | **IP Kamera** | Hikvision / HiLook / Annke ISAPI (Digest & Basic auth), auto-discovery (SADP multicast, ONVIF WS-Discovery, fast `/24` LAN scan), auto sub-stream MJPEG switch, fullscreen 480×320 with translucent clock/temp/FPS HUD |
| 1 | **3D Tlač** | Printer camera and live telemetry |
| 2 | **Hodiny** | Large digital clock, Slovak date & **366 Slovak Meniny** (with full diacritics), daylight length + Δmin, weather card, rendered Moon phase, barometric pressure + 3h trend, priority SHMÚ warning / waste / nearby rain banner |
| 3 | **Kalendár** | Seven-day iCal calendar |
| 4 | **Flight Radar Pro** | Split-screen 480×320: live ADS-B (`adsb.fi` + `adsb.lol` fallback), rotating phosphor sweep, Slovak border, regional airports, observed 5-min track, dashed 2-min speed/track projection (when fresh), tap-to-lock aircraft, route details lookup (`adsbdb.com`), selected aircraft photo from Wikimedia Commons, `30/60/120 km` range toggle |
| 5 | **Tapo Zásuvky** | Standalone local **KLAP v2** (SHA-1/SHA-256/AES-128-CBC) for P100/P105/P110/P115, UDP 20002 TDP v2 + LAN discovery, live Wattage & daily kWh, responsive touch grid + *Všetko VYP* |
| 6 | **Spotify** | OAuth2 refresh token flow, **album cover art**, track marquee, animated equalizer, live progress bar, Play/Pause/Prev/Next/Shuffle + interactive Volume slider |
| 7 | **Odvoz Odpadu** | Hamuliakovo live iCal (`obechamuliakovo.sk`) + verified 2026/2027 offline fallback, big colored wheelie bin hero card, upcoming 5 pickups, `14D / 28D` ZKO toggle |
| 8 | **Počasie** | Open-Meteo current conditions, large vector weather icon, feels-like, humidity, wind speed & direction, pressure trend, sunrise/sunset |
| 9 | **12 Hodín** | Full-width 12-hour temperature line chart + mini weather icons + precipitation probability bar chart |
| 10 | **5 Dní** | Full-width 5-day Slovak forecast table with global min/max temperature range bars |
| 11 | **Ovzdušie** | Open-Meteo Air Quality: 250° EAQI arc gauge, PM2.5, PM10, UV index, O₃ / NO₂ & Pollen (Jelša, Breza, Trávy, Palina); hourly 24-hour and 7-day EAQI, PM2.5 and PM10 graphs on the touchscreen and web portal ([CAMS / Open-Meteo](https://open-meteo.com/en/docs/air-quality-api), modelled values, not local sensor measurements). |
| 12 | **Radar SK** | Real SHMÚ CMAX precipitation radar PNGs animated over Slovakia with border, towns, dBZ legend and timestamp-matched LINET lightning |
| 13 | **Radar okolia** | Zoomed SHMÚ CMAX radar centered on your municipality with 25 km and 50 km rings, nearby rain, lightning and approximate strike distance |
| 14 | **Družica** | Real SHMÚ EUMETSAT satellite cloud imagery |
| 15 | **Filmy a seriály** | 48-hour ranking, daily movement, tap for poster, rating, description, streaming providers and trailer QR when available |
| 16 | **Internet** | Download/upload history from 1 hour to 30 days, latency, jitter, loss and observed outages |
| 17 | **ISS a satelity** | Day/night world map, orbital tracks, local viewing predictions and selected Starlinks |
| 18 | **Ceny palív** | Weekly Slovak petrol/diesel, 12/52-week chart and 50 L estimate; Brent oil and gold spot prices; tap any of the four prices for its own large 30/90/365-day history chart. |
| 19 | **Domov** | Local time, weather, internet, traffic to Bratislava, printer, calendar and latest notice |
| 20 | **Oznamy** | Local inbox for printing, connectivity, weather warnings, nearby lightning and waste reminders |
| 21 | **Doprava** | SSC road reports and Google Maps QR codes for Hamuliakovo, Bratislava, Šamorín and Rovinka. Outbound OSRM times from Hamuliakovo including two routes to Rovinka (© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)). Optional TomTom traffic, budget and weekday departure planner |
| 22 | **V kinách** | Upcoming CINEMAX premieres and current films with detail QR codes |
| 23 | **Večer** | Slovak subscription movie picks via TMDB and JustWatch, upcoming episodes only for explicitly followed TVmaze shows |
| 24 | **Fotorámik** | Send one photo or a slideshow via the authenticated mobile **Fotky** tab. Full-screen playback, touch controls and optional Home photo tile. Up to 100 resized photos in the local private album. |
| 29 | **Sieťový radar** | Opt-in private LAN inventory, ICMP response time, device labels, new-device notices and local change history |
| 31 | **TV program** | Current-only television listings for 57 selected Slovak/Czech/film/sports channels, via [EPGShare01](https://epgshare01.online/). Progress, optional verified IMDb/TMDB scores, and source links. Actual availability depends on your CANAL+/Skylink package. No streams or account credentials. |
| 32 | **Parkovisko** | Original offline daily 6×6 sliding-car puzzles: 364 BFS-verified levels, exact minimum moves, undo, records and streaks. |
| 33 | **Hashi** | Original offline daily Bridges puzzles: 364 uniquely solved 7×7 layouts, tap aligned islands, one or two bridges, undo, records and streaks. |
| 34 | **Nonogram** | Original offline daily 5×5 picture-logic puzzle, 364 uniquely solved images, fill and X modes, records and streaks. |
| — | **Rýchle Menu** | 34 default apps in six tabs shared with the mobile dashboard. Edit order and visibility in **Menu**. |

Plus:
- **Obľúbené skratky:** až štyri spoločné skratky na Domove a vo webovom portáli. V mobilnej správe **Menu** označ hviezdičky pri aplikáciách, ulož a reštartuj. Skryté aplikácie nie sú dostupné ako skratky.
- **Automatic Night Dimming** toggled by **Stmievanie** in the launcher or in mobile settings. The choice is saved immediately. When enabled it follows sunrise/sunset (uses sysfs/GPIO PWM backlight when wired, or instant software brightness scaling so it works on every 3.5" SPI TFT board; wakes to full brightness for 15 s on touch).
- **XPT2046 Resistive Touch Driver** with median noise filtering, 4-point calibration tool, tap / double-tap / long-press / 4-way swipes, and large dedicated bottom navigation buttons.

---

## 1. Enable your 3.5" SPI TFT + XPT2046 on Raspberry Pi 3B

On Raspberry Pi OS (Bookworm/Bullseye/Trixie), edit `/boot/firmware/config.txt` (or `/boot/config.txt` on older OS):

```ini
dtparam=spi=on
# Pick the overlay matching your 3.5" display (most common ILI9486 + XPT2046 boards):
dtoverlay=waveshare35a:rotate=90
# Alternatives for other 3.5" boards:
# dtoverlay=piscreen,drm,speed=24000000,rotate=90
# dtoverlay=tft35a:rotate=90
```

Reboot (`sudo reboot`), then verify the framebuffer and touch device exist:
```bash
ls -l /dev/fb* /dev/input/event*
cat /sys/class/input/event*/device/name
```
You should see `/dev/fb1` (or `/dev/fb0` at 480×320) and an input device named `ADS7846 Touchscreen` (the Linux kernel driver for XPT2046).

---

## 2. Install & Configure

Use Raspberry Pi OS Bookworm or newer. Run the installer as the regular Raspberry Pi user. It calls sudo where needed.

```bash
chmod +x install.sh calibrate_touch.py main.py get_spotify_token.py
./install.sh
```

Edit `config.json` and fill in your credentials (camera password, Tapo email/password, Spotify keys).
> **Note:** Raspberry Pi manages Wi-Fi at the OS level (`nmtui` or `raspi-config`), so no Wi-Fi credentials are needed in `config.json`.
> **Tip for Tapo:** In the Tapo app, enable *Me → Third-Party Services → Third-Party Compatibility = ON*.
> **Tip for Spotify:** Run `python3 get_spotify_token.py` if you ever need a fresh `refresh_token`.

---

## 3. Calibrate the XPT2046 Touchscreen

```bash
python3 calibrate_touch.py
```
Tap each of the 4 corner crosshairs with your finger or stylus. This creates `touch_calibration.json` with the exact `swap_xy`, `invert_x`, `invert_y`, and raw min/max bounds for your specific 3.5" display.

---

## 4. Run & Auto-Start on Boot

Run interactively to test:
```bash
.venv/bin/python main.py
```

Or start the systemd background service (enabled automatically by `install.sh`):
```bash
sudo systemctl start meteo-sk.service
sudo journalctl -u meteo-sk.service -f
```

### Desktop / Preview Mode
You can also render all screens offline to PNG files:
```bash
.venv/bin/python main.py --render-demo ./preview_shots
```
Or run in a desktop window (requires `pygame`):
```bash
.venv/bin/python main.py --backend pygame
```

## Local web portal

Once mobile administration is enabled, open **Prehľad → Otvoriť webový portál** or append `/portal` to the local HTTPS origin. It uses the same login, server and configured app order. Browsing on a phone or desktop leaves the Pi screen alone. Use **Zobraziť na Pi** to open an app there. Plug switches, playback commands, measurements and read receipts act on shared services.

The fuel page also shows [EIA/FRED daily Europe Brent spot](https://fred.stlouisfed.org/series/DCOILBRENTEU) (USD/barrel, latest published observation, not a live contract price) and [Gold API XAU/USD spot](https://gold-api.com/faqs) (USD/troy ounce). No API key is required. Each quotation retains its source timestamp; an error or stale observation is explicitly marked. Tap either commodity to open the daily chart (30/90/365 days) with an interactive observation cursor. Brent uses EIA/FRED; gold uses [AlyawmGold](https://alyawmgold.com/developers) public daily averages of actual Gold API spot observations, excluding calculated fallbacks and market-closure rows. Its source is visible on the chart; the daily gold average is never substituted for the current spot quote. Demo prices are illustrative only.

The responsive pages use the Pi's existing data and workers. A visible camera, flight, satellite, plug or player page renews a 15-second activity window. The flight radius and satellite selection follow the device. Radar playback and lightning visibility are local to the browser. The portal remains on the private network.

## Live control from a phone

In the authenticated local HTTPS panel, tap the preview or **Ovládať displej** in **Prehľad**. Tap, hold or swipe on the enlarged image to control the physical dashboard, including its device controls. Rotate the phone for a larger target. **Zavrieť** returns to the overview without changing the displayed app.

The dialog polls for changed frames roughly every 400 ms while visible. The display loop rejects stale gestures when controls change and prioritizes local input. No additional port or cloud service is needed.

## Touch & Gesture Controls
- **Bottom bar**: `◀` / `▶` switch views, `Menu` opens the launcher, `Domov` returns home, right pill runs the current view's context action (`SKEN`, `14D/28D`, `PLAY/PAUZA`, `30/60/120 KM`, `SHUFFLE`, `OBNOV`).
- **Swipe Left / Right**: Next / previous view.
- **Swipe Down** (or double-tap empty space): Open the launcher. Swipe horizontally or tap **Denne**, **Počasie a obloha** or **Dom a zábava** to change groups.
- Tap the time on **Domov** to open **Hodiny**. By default this detail is outside the swipe and auto-cycle sequence. The mobile **Menu** can enable a standalone clock or restore all three groups with **Použiť odporúčané menu**. Save and restart to apply.
- **Long Press** (0.65 s): Context action (Camera rescan, Flight range, Tapo rescan, Spotify shuffle, Waste 14d/28d, Radar play/pause, Weather refresh).

### Fotografia lietadla

Ťukni na lietadlo na radare. Meteo vyhľadá voľne licencovanú fotografiu na
[Wikimedia Commons](https://commons.wikimedia.org/) podľa registrácie a známého
typu; ak tá chýba, môže ukázať ilustračnú fotografiu rovnakého typu, jasne označenú.
Fotografia sa načítava iba po výbere, v pamäti Pi; vyhľadáva sa registrácia alebo
model, nie tvoje súradnice. Názov autora, licencia a odkaz na pôvodný súbor sú
zachované; ťuknutím na náhľad na displeji otvoríš väčšiu fotografiu s QR zdrojom.

### Stolové hry (iHRYsko)

Na Raspberry Pi v **Zábava → Stolové hry** sa zobrazujú novinky z [iHRYska](https://www.ihrysko.sk/novinky), výhradne položky označené obchodom „skladom“ alebo „skladom posledné kusy“. Z verejného katalógu sa automaticky každé 3 hodiny načíta najviac 20 takýchto položiek v poradí obchodu z prvých dvoch strán. Zobrazuje sa názov, aktuálna cena s DPH, dostupnosť, obal (ak sa podarí načítať) a čas kontroly. Dotyk karty vedie na oficiálny detail produktu (na fyzickom displeji QR). Na webe netreba token, prihlásenie v obchode ani upload.

Pri chybe zdroja zostanú posledné úspešné údaje výslovne označené ako staršie. Sťahujú sa len verejné HTML stránky povolené v [robots.txt](https://www.ihrysko.sk/robots.txt) a malé obrázky z oficiálneho katalógového CDN. Medzi požiadavkami je pauza, obaly sa držia iba v pamäti. Nevykonávajú sa nákupy ani automatické rezervácie. Nejde o BGG rebríček.

Pôvodné nastavenia BGG a ručné snímky sa nemažú, ale Pi už BGG worker nespúšťa; staršia samostatná Android verzia môže naďalej využívať svoju pôvodnú konfiguráciu.

### Šachová úloha dňa (Lichess)

V **Hry → Šachy** je oficiálna denná úloha z [Lichess](https://lichess.org/training/daily), načítaná cez [verejné API](https://lichess.org/api#tag/Puzzles/operation/apiPuzzleDaily) bez registrácie. Figurky a cieľové polia sa vyberajú dotykom, orientácia je podľa riešiacej farby. Správny ťah automaticky zahrá publikovanú odpoveď súpera; nápoveda zvýrazní figúrku a následne cieľ. Možnosť „Ukáž ťah” označí použitie riešenia.

Úloha a lokálny priebeh sa zdieľajú medzi displejom a prihláseným portálom. Ukladajú sa do súkromného súboru `.chess-daily.json` vedľa lokálnej aplikačnej cache. Pri výpadku ostáva posledná overená úloha a je takto označená. Nová úloha automaticky vynuluje priebeh. Výsledky sa **neposielajú** na Lichess a nemenia Lichess rating. Nepribudla žiadna produkčná závislosť.

### Daily Sokoban

Open **Hry → Sokoban** on the Pi or authenticated mobile portal.
Tap a reachable floor tile to walk without pushing; tap an adjacent crate
or use the direction buttons (arrow keys on the web). Undo and restart
are available. A new original level is selected each day at Bratislava
midnight; Monday/Tuesday are easy, Wednesday/Thursday medium, Friday–Sunday
hard. The bundled 364-level rotation has independently checked optimal
move counts. Personal bests, streak and current moves are shared locally
between the Pi and portal, stored privately next to the cache. No API,
network or account is required for playing on the Pi. To regenerate the
catalog during development, run `python tools/generate_sokoban.py`.

### Automatic 3D print time-lapse

In the mobile portal open **Domácnosť → Timelapse** and enable automatic
recording once (off by default for privacy). Recording uses the configured
printer camera and confirmed Creality/Moonraker print status, including
when the printer screen is not open. No background camera stream is kept
open between snapshot requests. During a pause/offline period recording
waits; a completed job is encoded locally to H.264 MP4, or animated GIF
if ffmpeg/H.264 is unavailable. Mid-print starts and interruptions are
marked partial. The app preserves recordings across restarts and updates.
Play or download them in the authenticated portal; delete individual
clips or disable recording there. Storage is limited to 30 records and
approximately 1 GiB with a free-space reserve; no old clips are silently
deleted. Recording captures a fresh image when the printer reports a new layer,
with a 30-second fallback if layer telemetry is unavailable or stale.
Very fast layers can be skipped while the camera connects; exceptionally
long prints use a bounded stride to reserve a final image within the
2,400-frame limit. New clips play at 24 fps and are typically 15–30 seconds
(short prints can be shorter), uniformly selecting original frames if
needed; the final available image is held for an additional 2 seconds.
No motion interpolation or printer movement commands are used. No cloud uploads or additional accounts.

Time-lapse frames now use the native camera source instead of the
480×320 display image. For a known Xiaomi C100 behind local go2rtc, a
temporary high-quality snapshot requests `subtype=3` (2304×1296 on the
supported model, see [go2rtc camera compatibility](https://github.com/AlexxIT/go2rtc/blob/master/internal/xiaomi/DEVICES.md)).
No persistent go2rtc configuration is changed. Set the optional
`printer_camera.timelapse_stream_url` in mobile settings/API keys to a
dedicated main-stream RTSP or HTTP JPEG/MJPEG URL if necessary. The
recording gallery reports real dimensions, and warns if the source is
below Full HD instead of upscaling. A recording keeps its first frame's
dimensions; a later lower-resolution frame is skipped. Existing clips
retain their original resolution. Live camera display remains 480×320.


## Local network radar

Open **Domácnosť → Sieťový radar** in the authenticated mobile portal and
choose **Zapnúť** only on your own home network. The radar is off by default.
Every five minutes it uses a single numeric ICMP ping per address on the
directly attached RFC1918 IPv4 subnet (/24–/30) and reads the kernel's
neighbour table. It needs the standard Linux `ip` and `ping` commands,
not root, packet capture, port scans or an external service. The gateway's
MAC pins the first network; on a different network, scanning stops until
the old inventory is explicitly reset while disabled.

The first successful scan is the baseline. The entire retained inventory
(up to 512 devices) stays visible as one adaptive grid on the Pi without
pagination, and a compact grid in the portal. Names (or IP addresses) use
four colors: green online, orange unverified, red not responding, blue new.
New devices also receive a Home card until acknowledged. Known devices
are retained indefinitely until the inventory is explicitly reset; the
last 60 status changes within 30 days remain available in the detail.
Tap a device to inspect it; the portal still supports custom names and icons. Three completed unsuccessful
checks mark a device "Neodpovedá", not proof of disconnection. Stale data
are marked unverified; sleeping devices may not answer. Hostnames from
local hosts records and manufacturer names from an installed IEEE OUI
database are optional; randomized MACs have no inferred vendor. The
private `.lan-radar.json` file stays on the Pi across updates. No MAC, IP,
name or history is sent to any external service.

### Komiksy a karikatúry

V sekcii **Zábava → Komiksy** sú najnovšie publikované kresby Shootyho, Danglára, Cyanide & Happiness (Explosm), xkcd a SMBC. Používajú sa výhradne verejné RSS kanály vydavateľov, bez API kľúča, účtu či scrapovania článkov. Ťukni na kresbu pre fullscreen bez ovládacích prvkov, ďalším ťuknutím sa vráť. Vodorovné potiahnutie zmení komiks a obnoví ovládanie; dlhý komiks sa číta zvislým posunom. QR vedie na pôvodný článok. Mobilný portál využíva fullscreen prehliadača, ak ho podporuje, inak celú plochu aplikácie. Denník N poskytuje náhľady 450×300; plné kresby sú na stránkach vydavateľa. Zdroje sa obnovujú každé tri hodiny, pri chybách skôr; nové komiksy za posledných 24 hodín sa zobrazia v Oznamoch a po ťuknutí sa otvorí príslušný zdroj a kresba. Prvé načítanie nevytvára oznamy za staré vydania. Lokálny zoznam známych vydaní zabraňuje duplicitám aj po reštarte; staršie kresby majú skutočný dátum publikovania. História obsahuje maximálne 16 položiek na zdroj počas behu, obrázky sú len v obmedzenej pamäťovej cache, nie v repozitári. Autorské práva zostávajú autorom; xkcd je pod [CC BY-NC 2.5](https://creativecommons.org/licenses/by-nc/2.5/).

### Týždenný TOP 10

V **Filmy a seriály → 7 dní** sú dva samostatné rebríčky (filmy a seriály) z oficiálneho TMDB Trending API za posledných sedem dní, s hodnotením TMDB a aktualizáciou každé tri hodiny. Používa existujúci súkromný kľúč TMDB v3 (Nastavenia → API kľúče); ak chýba, aplikácia ho neobchádza. Pôvodný 48-hodinový prehľad ostáva nezmenený. Detaily používajú presné TMDB ID a z jeho external_ids otvoria IMDb titul (ak ID chýba, dostupné je jasne označené IMDb vyhľadávanie). QR/odkazy na oficiálne IMDb rebríčky sú samostatné; TMDB poradie nie je vydávané za IMDb rebríček.

This product uses the TMDB API but is not endorsed or certified by TMDB. [The Movie Database](https://www.themoviedb.org/).

Logo TMDB: Travis Bell, [pôvodný schválený znak TMDB](https://www.themoviedb.org/assets/2/v4/logos/v2/blue_square_2-d537fb228cf3ded904ef09b136fe3fec72548ebc1fea3fbbd1ad9e36364db38b.svg), [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Tmdb.new.logo.svg), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). SVG zachovaný bez zmien; PNG je iba rasterizovaná verzia v pôvodnom pomere strán a farbách pod rovnakou licenciou. Trademark patrí TMDB.

### Meteo SK 1.6 – samostatný Android displej

Aplikácia beží **samostatne na mobile**, aj keď je Raspberry Pi vypnuté. Rozhranie (HTML/CSS/JS) aj lokálne Python služby sú zabalené v podpísanej APK. Android volá lokálny dátový backend priamo v procese, bez webového servera, párovania, účtu alebo hesla Pi. Počasie/ovzdušie, SHMÚ, komiksy, úlohy, hry a ostatné zdroje sa načítavajú priamo z internetu alebo domácej siete podľa konfigurácie. Súbory, kľúče, história a nastavenia sú uložené súkromne v mobile. Pi webový portál zostáva samostatný.

Domov a 31 obrazoviek sú na šírku, bez systémových líšt a scrollovania obsahu; dlhé prehľady a detaily používajú stránky. Sieťový radar zisťuje dostupnosť iba po povolení na aktívnej súkromnej Wi-Fi /24–/30; Android inventár má identitu podľa IP, nie MAC, a pri zmene siete sa vypne. Kamera a tlačiareň potrebujú vlastný priamy HTTP(S) JPEG/MJPEG zdroj a IP tlačiarne. RTSP/go2rtc a videá uložené v starom Pi sa automaticky neprenášajú; pri časozbere bez FFmpeg je dostupná GIF alternatíva. Tapo, Spotify, BGG, TMDB a kalendár potrebujú vlastné údaje v nastaveniach aplikácie. Týždenný TMDB rebríček je predvolený; starý 48-hodinový rebríček nie je v samostatnej verzii zapnutý. Kľúče sa neprenášajú z Pi a nevymýšľajú sa žiadne dáta.

APK 1.6 podporuje ARM32 (armeabi-v7a, vrátane starších 32-bitových systémov Redmi 9C) aj ARM64 a Android 8+. Pre Redmi 9C je dostupný menší samostatný ARM32 build s rovnakým podpisom. Balík je podpísaný rovnakým kľúčom ako predchádzajúca verzia; nainštaluj ho cez starú APK (nie je potrebný webový update Pi). Prvý štart môže trvať dlhšie pri inicializácii zabaleného Pythonu. Kompatibilita so 16 kB pamäťovými stránkami na Android 16 využíva systémový backcompat režim; fyzické zariadenie treba overiť.

**Reprodukovateľný build:** Android SDK 36 a build-tools 36, Python 3.11 alebo novší, Java/ECJ. Získaj verifikované knižnice príkazom `python3 android/fetch-python-runtime.py <adresár>` (Chaquopy 17.2, CPython 3.11.17 a Android/PyPI wheels, SHA-256 lock v `android/python-runtime-lock.json`). Nastav `METEO_PYTHON_ARTIFACTS` na tento adresár, `ANDROID_JAR`, `ANDROID_BUILD_TOOLS`, `METEO_SIGN_KEYSTORE`, `METEO_SIGN_PASSWORD_FILE` a prípadne `ECJ_JAR`. Predvolene sa zostavia oba ARM ABI. Pre menšiu APK nastav `METEO_ABIS=armeabi-v7a` (Redmi 9C) alebo `METEO_ABIS=arm64-v8a`. Potom `bash android/build-apk.sh` vytvorí `android/build/Meteo-SK.apk` už bez siete. Podpisový kľúč a heslo nikdy nepatria do Git. Chaquopy a CPython licencie sú priložené, licencie wheel balíkov ostávajú v ich metadátach.

Voliteľné browser kontroly používajú skutočný obsah APK: `METEO_APK=android/build/Meteo-SK.apk python tools/verify_display_pages.py` a `python tools/verify_standalone_apk.py android/build/Meteo-SK.apk` (vyžaduje Playwright a Chromium). Nie je to náhrada testu na fyzickom Androide.

**Minimalistický režim 1.6:** Domov zobrazuje veľký čas, teplotu, predpoveď, dôležité merania a výstrahu bez trvalej navigačnej lišty. Samostatné hodiny, počasie, radar, kamera, satelit, fotky a komiksy používajú celú plochu; obrázky sa neorezávajú. Ťuknutie na voľnú plochu alebo tri bodky odhalí krátkodobé ovládanie, ktoré po približne 6,5 s nečinnosti zmizne. Vodorovne listuješ medzi obrazovkami (pri komiksoch a fotkách medzi obrázkami), zvisle medzi dátovými stranami; ak ďalšia strana nie je k dispozícii, potiahnutie nahor otvorí aplikácie a nadol Domov. Obľúbené sú v prvom tabe menu. Zostávajú dostupné všetky ovládacie prvky, pričom overlay neovplyvňuje veľkosť obsahu. Kamera a radar stále zobrazujú čas/freshness aj po schovaní ovládania. Komiks zostáva pri čítaní bez ovládacích prvkov.

### Daily Parkovisko, Hashi and Nonogram

Open **Hry → Parkovisko**, **Hry → Hashi** or **Hry → Nonogram** on the Pi or authenticated mobile portal.
Each game has 364 original verified daily puzzles; selection follows the local
Bratislava date, with more complex levels later in the week. No API or connection
is required for gameplay. Tap a car and then a highlighted destination to free
the red car, tap aligned neighbouring islands to add/remove bridges in Hashi, or fill and mark
5×5 Nonogram cells using the numeric row/column clues.
The same Pi session is used by the touchscreen and web clients, with local
history, undo, reset, records and streaks. The standalone Android APK is unchanged.
