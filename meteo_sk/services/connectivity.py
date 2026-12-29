"""One-minute connectivity samples, independent of the bandwidth test."""

import os
import re
import socket
import sqlite3
import struct
import subprocess
import time
from pathlib import Path
from statistics import mean

from ..constants import VIEW_INTERNET


def gateway():
    try:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            fields = line.split()
            if fields[1] == "00000000" and int(fields[3], 16) & 2:
                return socket.inet_ntoa(struct.pack("<I", int(fields[2], 16)))
    except (OSError, ValueError, IndexError):
        pass
    return None


def ping(host, count=4):
    if not host:
        return None
    try:
        proc = subprocess.run(
            ["ping", "-n", "-c", str(count), "-i", "0.5", "-W", "1", host],
            env={**os.environ, "LC_ALL": "C"},
            capture_output=True,
            timeout=6,
            text=True,
        )
        if proc.returncode in (0, 1):
            return [float(t) for t in re.findall(r"time[=<]([\d.]+)\s*ms", proc.stdout)]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def external_reachable():
    # A network filtering ICMP may still provide working internet.
    for ip in ("1.1.1.1", "8.8.8.8"):
        try:
            with socket.create_connection((ip, 443), timeout=2):
                return True
        except OSError:
            continue
    return False


def probe():
    values = ping("1.1.1.1")
    if values:
        status = "Online"
    elif external_reachable():
        status = "Online • bez ICMP"
    else:
        router = ping(gateway(), 2)
        status = (
            "Internet nedostupný"
            if router
            else "Router neodpovedá"
            if router == []
            else "Spojenie nedostupné"
        )
    loss = None if values is None else (4 - len(values)) * 25
    jitter = mean(abs(a - b) for a, b in zip(values, values[1:])) if values and len(values) > 1 else None
    return dict(
        status=status,
        online=status.startswith("Online"),
        ping=mean(values) if values else None,
        loss=loss,
        jitter=jitter,
        at=time.time(),
    )


def summarize(rows, now):
    """Count only sampled time. Never charge reboots or long gaps as downtime."""
    total = down = episodes = 0
    for i, (stamp, ok) in enumerate(rows):
        end = rows[i + 1][0] if i + 1 < len(rows) else now
        duration = min(max(end - stamp, 0), 65)
        total += duration
        if not ok:
            down += duration
            if not i or rows[i - 1][1] or stamp - rows[i - 1][0] > 90:
                episodes += 1
    return dict(
        outages=episodes,
        down=round(down),
        observed=round(total),
        uptime=100 * (total - down) / total if total else None,
    )


def run_connectivity(state, path):
    rows = []
    while not state.stop_event.is_set():
        start = time.monotonic()
        result = probe()
        now = result["at"]
        row = (now, result["online"])
        try:
            db = sqlite3.connect(path, timeout=4)
            try:
                with db:
                    db.execute("CREATE TABLE IF NOT EXISTS checks(at REAL PRIMARY KEY, online INTEGER)")
                    db.execute("INSERT INTO checks VALUES(?,?)", row)
                    db.execute("DELETE FROM checks WHERE at < ? OR at > ?", (now - 86400, now))
                    rows = db.execute("SELECT at,online FROM checks ORDER BY at").fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            rows = [r for r in rows if now - 86400 <= r[0] < now] + [row]
        result.update(summarize(rows, now))
        with state.lock:
            state.net_stats = result
            if state.view_id == VIEW_INTERNET:
                state.generation += 1
        state.stop_event.wait(max(1, 60 - (time.monotonic() - start)))
