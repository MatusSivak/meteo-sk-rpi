#!/usr/bin/env python3
"""Helper script to obtain a Spotify OAuth2 refresh_token for Meteo SK."""

from __future__ import annotations

import http.server
import json
import urllib.parse
import urllib.request

REDIRECT_URI = "http://127.0.0.1:8888/callback"
SCOPES = "user-read-playback-state user-modify-playback-state user-read-currently-playing"


def main() -> None:
    print("=== Spotify Refresh Token Generator (Meteo SK) ===")
    print(f"Uisti sa, že v Spotify Developer Dashboard máš pridané Redirect URI:\n  {REDIRECT_URI}\n")
    client_id = input("Spotify Client ID: ").strip()
    client_secret = input("Spotify Client Secret: ").strip()

    auth_url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "scope": SCOPES,
        }
    )
    print("\n1. Otvor túto adresu v prehliadači a prihlás sa:\n")
    print(auth_url)
    print("\n2. Čakám na callback na http://127.0.0.1:8888/callback (alebo skopíruj kód manuálne)...")

    code_box: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in qs:
                code_box["code"] = qs["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<h2>Hotovo! Mozes zavriet toto okno a vratit sa do terminalu.</h2>")
            else:
                self.send_response(400)
                self.end_headers()

        def log_message(self, format, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
    srv.handle_request()
    srv.server_close()

    code = code_box.get("code")
    if not code:
        code = input("Vlož parameter code z URL: ").strip()

    body = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    print("\n=== ÚSPECH! Skopíruj do config.json (sekcia spotify) ===")
    print(json.dumps({"client_id": client_id, "client_secret": client_secret, "refresh_token": data.get("refresh_token", "")}, indent=2))


if __name__ == "__main__":
    main()
