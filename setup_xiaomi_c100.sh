#!/usr/bin/env bash
set -euo pipefail

# One-command setup for Xiaomi Smart Camera C100 (chuangmi.camera.077ac1)
# via go2rtc + ffmpeg on Raspberry Pi 3B/4/5 (32-bit armhf or 64-bit arm64).

USER_NAME="${SUDO_USER:-$USER}"
ARCH="$(uname -m)"
case "$ARCH" in
  aarch64|arm64) GO2RTC_ASSET="go2rtc_linux_arm64" ;;
  armv7l|armv6l|armhf) GO2RTC_ASSET="go2rtc_linux_arm" ;;
  x86_64|amd64) GO2RTC_ASSET="go2rtc_linux_amd64" ;;
  *)
    echo "ERROR: Unsupported architecture: $ARCH"
    exit 1
    ;;
esac

echo "=== Xiaomi Smart Camera C100 (go2rtc + ffmpeg) Setup ($ARCH) ==="

echo "[1/4] Installing ffmpeg & curl..."
sudo apt-get update
sudo apt-get install -y ffmpeg curl

echo "[2/4] Downloading latest go2rtc ($GO2RTC_ASSET)..."
TMP_BIN="/tmp/go2rtc"
curl -fL "https://github.com/AlexxIT/go2rtc/releases/latest/download/${GO2RTC_ASSET}" -o "$TMP_BIN"
chmod +x "$TMP_BIN"
sudo mv "$TMP_BIN" /usr/local/bin/go2rtc

echo "[3/4] Creating /etc/go2rtc/go2rtc.yaml..."
sudo mkdir -p /etc/go2rtc
if [ ! -f /etc/go2rtc/go2rtc.yaml ]; then
  cat <<'EOF' | sudo tee /etc/go2rtc/go2rtc.yaml >/dev/null
api:
  listen: ":1984"

rtsp:
  listen: ":8554"

streams: {}
EOF
fi
sudo chown -R "$USER_NAME:$USER_NAME" /etc/go2rtc

echo "[4/4] Installing & starting go2rtc.service..."
cat <<EOF | sudo tee /etc/systemd/system/go2rtc.service >/dev/null
[Unit]
Description=go2rtc Camera Gateway (Xiaomi Smart Camera C100)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${USER_NAME}
WorkingDirectory=/etc/go2rtc
ExecStart=/usr/local/bin/go2rtc -config /etc/go2rtc/go2rtc.yaml
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now go2rtc.service

RPI_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
RPI_IP="${RPI_IP:-<IP_RASPBERRY_PI>}"

echo ""
echo "=================================================================="
echo "go2rtc bezi! Teraz pridaj svoju Xiaomi Smart Camera C100 v prehliadaci:"
echo ""
echo "  1. Otvor v prehliadaci na PC/mobile:  http://${RPI_IP}:1984"
echo "  2. Klikni hore na 'Add' -> 'Xiaomi' a prihlas sa Xiaomi Home uctom"
echo "     (vyber region, napr. 'de' pre Europu / Slovensko)."
echo "  3. Klikni 'Add' pri kamere Xiaomi Smart Camera C100 — skopiruj"
echo "     vygenerovany 'xiaomi://...' riadok."
echo "  4. Klikni hore na 'Config', vloz pod 'streams:' ako 'printer':"
echo ""
echo "     streams:"
echo "       printer: xiaomi://..."
echo ""
echo "     (Predvolena kvalita C100 je 848x480 - idealna pre 480x320 displej!)"
echo "  5. Klikni 'Save & Restart'."
echo "=================================================================="
