"""Read-only local Tuya telemetry using a private TinyTuya device inventory."""
from __future__ import annotations

import ipaddress
import json
import math
import time
from pathlib import Path

from ..config import ThermostatConfig
from ..constants import VIEW_THERMOSTATS
from ..state import AppState, Thermostat


def decode_room(name: str, dps: dict, mapping: dict, options: dict) -> Thermostat:
    # A model's DP numbers and temperature multipliers are not universal.
    codes = {item.get("code"): dp for dp, item in mapping.items() if isinstance(item, dict)}

    def lookup(field, code):
        return str(options.get(field + "_dp", codes.get(code, "")))

    def temperature(field, code):
        dp = lookup(field, code)
        raw = dps.get(dp)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        values = mapping.get(dp, {}).get("values") or {}
        if field + "_factor" in options:
            factor = float(options[field + "_factor"])
        elif isinstance(values, dict) and values.get("scale") in (0, 1, 2):
            factor = 10 ** -int(values["scale"])
        else:
            return None
        value = raw * factor
        if isinstance(values, dict) and values.get("unit") in ("°F", "℉", "F"):
            value = (value - 32) / 1.8
        return value if factor > 0 and math.isfinite(value) and -100 < value < 100 else None

    current = temperature("current", "temp_current")
    target = temperature("target", "temp_set")
    power = dps.get(lookup("power", "switch"))
    work = dps.get(lookup("work", "work_state"))
    action = {"heating": "heating", "heat": "heating", "idle": "idle",
              "standby": "idle", "cooling": "cooling"}.get(str(work).lower(), "")
    if power is False:
        action = "off"
    return Thermostat(name, current, target, action, "Over DP" if current is None or target is None else "")


def read_room(factory, inventory: list, name: str, options) -> Thermostat:
    if isinstance(options, str):
        options = {"device": options}
    if not isinstance(options, dict) or not options.get("device"):
        return Thermostat(name, error="Over názov")
    matches = [d for d in inventory if isinstance(d, dict) and options["device"] in (d.get("name"), d.get("id"))]
    if len(matches) != 1:
        return Thermostat(name, error="Over názov")
    info = matches[0]
    try:
        # Never pass an empty address to TinyTuya, which would trigger discovery.
        ip = ipaddress.IPv4Address(info["ip"])
        version = float(info["version"])
        if not ip.is_private or ip.is_loopback or ip.is_unspecified or version not in (3.1, 3.2, 3.3, 3.4, 3.5):
            raise ValueError
        if not info.get("key") or not info.get("id"):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return Thermostat(name, error="Over údaje")
    try:
        device = factory(info["id"], str(ip), info["key"], version=version,
                         connection_timeout=3, connection_retry_limit=1, send_retry_limit=0)
        try:
            result = device.status()
        finally:
            device.close()
    except Exception:  # Contain SDK failures per room. Never log the device key.
        return Thermostat(name, error="Bez spojenia")
    if not isinstance(result, dict) or not isinstance(result.get("dps"), dict):
        return Thermostat(name, error="Bez spojenia")
    try:
        return decode_room(name, result["dps"], info.get("mapping") or {}, options)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return Thermostat(name, error="Over DP")


def run_thermostats(cfg: ThermostatConfig, state: AppState) -> None:
    while not state.stop_event.is_set():
        state.force_thermostats.clear()
        rooms = []
        try:
            import tinytuya
            inventory = json.loads(Path(cfg.devices_file).read_text(encoding="utf-8"))
            if not isinstance(inventory, list) or not isinstance(cfg.rooms, dict):
                raise ValueError
            for name, options in cfg.rooms.items():
                if state.stop_event.is_set():
                    return
                rooms.append(read_room(tinytuya.Device, inventory, name, options))
            status = time.strftime("Kontrola %H:%M")
        except ImportError:
            status = "Chýba knižnica TinyTuya"
        except (OSError, ValueError, TypeError):
            status = "Over súbor devices.json a miestnosti"
        with state.lock:
            state.thermostats = rooms
            state.thermostat_status = status
            if state.view_id == VIEW_THERMOSTATS:
                state.generation += 1
        state.force_thermostats.wait(60)
