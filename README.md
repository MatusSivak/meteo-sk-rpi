# Meteo SK 8.0 — Raspberry Pi 3B + 3.5" 480×320 (XPT2046)

Full-featured port & landscape upgrade of **Meteo SK 8.0** from ESP32-C3 (240×240 round) to **Raspberry Pi 3B + 3.5" 480×320 SPI TFT + XPT2046 resistive touchscreen**.

Runs directly on the Linux framebuffer (`/dev/fb1` or `/dev/fb0`) with zero X11/Wayland desktop overhead (works great on **Raspberry Pi OS Lite**), and also supports Pygame/X11 for desktop testing.

## Features (All 13 Views + Quick Launcher)

| # | View | Highlights |
|---|---|---|
| 0 | **IP Kamera** | Hikvision / HiLook / Annke ISAPI (Digest & Basic auth), auto-discovery (SADP multicast, ONVIF WS-Discovery, fast `/24` LAN scan), auto sub-stream MJPEG switch, fullscreen 480×320 with translucent clock/temp/FPS HUD |
| 1 | **Hodiny** | Home dashboard: big digital clock, Slovak date & **366 Slovak Meniny** (with full diacritics), daylight length + Δmin, weather card, rendered Moon phase, barometric pressure + 3h trend, priority SHMÚ warning / waste / nearby rain banner |
| 2 | **Flight Radar Pro** | Split-screen 480×320: live ADS-B (`adsb.fi` + `adsb.lol` fallback), rotating phosphor sweep, Slovak border, regional airports, smooth dead-reckoning motion, tap-to-lock aircraft, live route lookup (`adsbdb.com`), `30/60/120 km` range toggle |
| 3 | **Tapo Zásuvky** | Standalone local **KLAP v2** (SHA-1/SHA-256/AES-128-CBC) for P100/P105/P110/P115, UDP 20002 TDP v2 + LAN discovery, live Wattage & daily kWh, responsive touch grid + *Všetko VYP* |
| 4 | **Spotify** | OAuth2 refresh token flow, **album cover art**, track marquee, animated equalizer, live progress bar, Play/Pause/Prev/Next/Shuffle + interactive Volume slider |
| 5 | **Odvoz Odpadu** | Hamuliakovo live iCal (`obechamuliakovo.sk`) + verified 2026/2027 offline fallback, big colored wheelie bin hero card, upcoming 5 pickups, `14D / 28D` ZKO toggle |
| 6 | **Počasie** | Open-Meteo current conditions, large vector weather icon, feels-like, humidity, wind speed & direction, pressure trend, sunrise/sunset |
| 7 | **12 Hodín** | Full-width 12-hour temperature line chart + mini weather icons + precipitation probability bar chart |
| 8 | **5 Dní** | Full-width 5-day Slovak forecast table with global min/max temperature range bars |
| 9 | **Ovzdušie** | Open-Meteo Air Quality: 250° EAQI arc gauge, PM2.5, PM10, UV index, O₃ / NO₂ & Pollen (Jelša, Breza, Trávy, Palina); tap **História** for hourly EAQI, PM2.5 and PM10 graphs for the last 24 hours or 7 days, supplied by [CAMS / Open-Meteo](https://open-meteo.com/en/docs/air-quality-api) (modelled values, not local sensor measurements). |
| 10 | **Radar SK** | Real SHMÚ CMAX precipitation radar PNGs animated over Slovakia with border, towns & dBZ legend |
| 11 | **Radar Obec** | Zoomed SHMÚ CMAX radar centered on your municipality with 25 km & 50 km rings + nearby rain alert |
| 12 | **Družica** | Real SHMÚ EUMETSAT satellite cloud imagery |
| — | **Rýchle Menu** | 4×4 touch launcher grid (all 13 views + `AUTO` slideshow toggle + Refresh) |

Plus:
- **Automatic Night Dimming** based on sunrise/sunset (uses sysfs/GPIO PWM backlight when wired, or instant software brightness scaling so it works on every 3.5" SPI TFT board; wakes to full brightness for 15 s on touch).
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
python3 main.py
```

Or start the systemd background service (enabled automatically by `install.sh`):
```bash
sudo systemctl start meteo-sk.service
sudo journalctl -u meteo-sk.service -f
```

### Desktop / Preview Mode
You can also render all 13 screens offline to PNG files:
```bash
python3 main.py --render-demo ./preview_shots
```
Or run in a desktop window (requires `pygame`):
```bash
python3 main.py --backend pygame
```

## Touch & Gesture Controls
- **Bottom bar**: `◀` / `▶` switch views, `MENU` opens 4×4 launcher, right pill runs the current view's context action (`SKEN`, `14D/28D`, `PLAY/PAUZA`, `30/60/120 KM`, `SHUFFLE`, `OBNOV`).
- **Swipe Left / Right**: Next / previous view.
- **Swipe Down** (or double-tap empty space): Open 4×4 Launcher menu.
- **Long Press** (0.65 s): Context action (Camera rescan, Flight range, Tapo rescan, Spotify shuffle, Waste 14d/28d, Radar play/pause, Weather refresh).
