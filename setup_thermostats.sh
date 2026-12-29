#!/usr/bin/env bash
# Run as the dashboard user. The wizard prints credentials in the terminal.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
umask 077
mkdir -p .tuya
chmod 700 .tuya
cd .tuya
/usr/bin/python3 -m venv --system-site-packages venv
venv/bin/python -m pip install 'tinytuya==1.22.0'
echo "Sprievodca môže zobraziť súkromné kľúče. Nezdieľaj jeho výstup."
venv/bin/python -m tinytuya wizard
if [ ! -s devices.json ]; then
  echo "Chýba devices.json. Skontroluj prepojenie aplikácie s účtom Tuya." >&2
  exit 1
fi
chmod 600 devices.json
echo "Doplň názvy do config.json podľa TERMOSTATY.md, spusti bash install.sh a reštartuj službu."
