#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_NAME="${SUDO_USER:-$USER}"

echo "=== Meteo SK 8.0 Installer for Raspberry Pi 3B + 3.5\" 480x320 XPT2046 ==="

echo "[1/4] Installing system dependencies via apt..."
sudo apt-get update
sudo apt-get install -y \
  git python3 python3-pil python3-numpy python3-cryptography python3-evdev \
  python3-dev python3-venv build-essential python3-aiohttp python3-qrcode iputils-ping fonts-dejavu-core
sudo apt-get install -y fonts-inter || true
/usr/bin/python3 -m venv --system-site-packages "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/python" -m pip install 'ephem>=4.1,<5'

echo "[2/4] Adding $USER_NAME to video, input & spi groups (for /dev/fb*, /dev/input/event*, /dev/spidev0.1)..."
sudo usermod -aG video,input,spi "$USER_NAME"

if [ ! -f "$APP_DIR/config.json" ]; then
  echo "[3/4] Creating config.json from config.example.json..."
  cp "$APP_DIR/config.example.json" "$APP_DIR/config.json"
  chmod 600 "$APP_DIR/config.json"
  echo "  -> Edit $APP_DIR/config.json with your camera / Tapo / Spotify credentials!"
else
  echo "[3/4] config.json already exists, leaving untouched."
fi

if [[ "${1:-}" == "--auto-update" ]]; then
  (cd "$APP_DIR" && "$APP_DIR/.venv/bin/python" -c 'from meteo_sk.config import merge, DEFAULT_CONFIG_PATH; merge(DEFAULT_CONFIG_PATH, {"updates.automatic": True})')
fi

echo "[4/4] Installing systemd service (meteo-sk.service)..."
sed "s|__USER__|$USER_NAME|g; s|__APP_DIR__|$APP_DIR|g" "$APP_DIR/meteo-sk.service" \
  | sudo tee /etc/systemd/system/meteo-sk.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable meteo-sk.service

echo ""
echo "Done! Next steps:"
echo "  1. Edit $APP_DIR/config.json"
echo "  2. Calibrate your XPT2046 touchscreen: python3 $APP_DIR/calibrate_touch.py"
echo "  3. Start now: sudo systemctl start meteo-sk.service"
echo "     (or test interactively: $APP_DIR/.venv/bin/python $APP_DIR/main.py)"
