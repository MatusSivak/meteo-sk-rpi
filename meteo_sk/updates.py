"""Install unprivileged application snapshots without changing the installed Git checkout.

The systemd launcher stays in the original installation. Only a child that has
drawn the screen and started the configured admin server can confirm a trial.
"""

import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from zoneinfo import ZoneInfo

from .config import load_config, merge, write_private

REMOTE = "https://github.com/MatusSivak/meteo-sk-rpi.git"
BRANCH = "tuya-internet"
SHA = re.compile("[0-9a-f]{40}")
ERRORS = (OSError, ValueError, subprocess.SubprocessError)
NON_APP = ("meteo-sk.service", "install.sh", "requirements.txt", "meteo_sk/updates.py")
LOCAL = ZoneInfo("Europe/Bratislava")


def git(root, *args):
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        capture_output=True,
        check=True,
        text=True,
        timeout=90,
    ).stdout.strip()


def directory(path):
    return path.parent / ".meteo-updates"


def read_state(path):
    filename = directory(path) / "state.json"
    if not filename.exists():
        return {}
    data = json.loads(filename.read_text())
    if not isinstance(data, dict):
        raise ValueError
    for key in ("base", "active", "previous", "trial", "blocked"):
        if key in data and not SHA.fullmatch(str(data[key])):
            raise ValueError
    return data


def save_state(path, data):
    write_private(directory(path) / "state.json", json.dumps(data, ensure_ascii=False).encode())


def update_status(path):
    try:
        data = read_state(path)
    except ERRORS:
        data = {}
    return dict(
        enabled=bool(os.environ.get("METEO_LAUNCHER") and data.get("base")),
        version=data.get("active", "Lokálna verzia")[:14],
        message=data.get("message", "Vyžaduje inštaláciu z vetvy tuya-internet"),
        busy=bool(data.get("trial") or (directory(path) / "request").exists()),
        rollback=bool(data.get("previous")),
    )


def request_update(path, action):
    status = update_status(path)
    if not status["enabled"] or status["busy"] or (action == "rollback" and not status["rollback"]):
        return False
    write_private(directory(path) / "request", action.encode())
    return True


def source(path, data, rev):
    if not SHA.fullmatch(rev):
        raise ValueError
    return path.parent if rev == data["base"] else directory(path) / rev


def prepare(path, data, target):
    root = path.parent
    if not SHA.fullmatch(target):
        raise ValueError
    git(root, "merge-base", "--is-ancestor", data["active"], target)
    # A new launcher, system unit or dependency list requires an explicit installation.
    if git(root, "diff", "--name-only", data["base"], target, "--", *NON_APP):
        raise ValueError("installer")
    folder = source(path, data, target)
    if not folder.exists():
        git(root, "worktree", "add", "--detach", str(folder), target)
    if (
        folder.is_symlink()
        or git(folder, "rev-parse", "HEAD") != target
        or git(folder, "status", "--porcelain")
    ):
        raise ValueError
    if any(
        (folder / f).is_symlink() or (folder / f).exists()
        for f in ("config.json", ".meteo-admin", "touch_calibration.json")
    ):
        raise ValueError
    with tempfile.TemporaryDirectory() as output:
        subprocess.run(
            [sys.executable, "main.py", "--config", str(path), "--render-demo", output],
            cwd=folder,
            check=True,
            timeout=120,
            capture_output=True,
            env={**os.environ, "PYTHONPATH": "", "METEO_DATA_DIR": str(root)},
        )
        if not (Path(output) / "view_launcher.png").is_file():
            raise ValueError


def change(path, data, action, lock):
    root = path.parent
    if (
        git(root, "branch", "--show-current") != BRANCH
        or git(root, "rev-parse", "HEAD") != data["base"]
        or git(root, "status", "--porcelain", "--untracked-files=no")
    ):
        raise ValueError("checkout")
    installed = source(path, data, data["active"])
    if git(installed, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("checkout")
    if action == "rollback":
        target = data["previous"]
        if not (source(path, data, target) / "main.py").is_file():
            raise ValueError
        with lock:
            merge(path, {"updates.automatic": False})
        data["active"] = data.pop("previous")
        data["message"] = "Návrat na predošlú verziu"
        return True
    ref = "refs/meteo-updates/" + BRANCH
    git(root, "fetch", "--no-tags", "--no-write-fetch-head", REMOTE, "refs/heads/" + BRANCH + ":" + ref)
    target = git(root, "rev-parse", ref + "^{commit}")
    if target == data["active"]:
        data["message"] = "Používaš aktuálnu verziu"
    elif action == "check":
        data["message"] = "Dostupná verzia " + target[:10]
    elif action == "auto" and target == data.get("blocked"):
        data["message"] = "Neúspešná verzia preskočená"
    else:
        prepare(path, data, target)
        with lock:
            write_private(directory(path) / "config.backup.json", path.read_bytes())
        data["trial"] = target
        data["message"] = "Overujem novú verziu"
        return True
    return False


def worker(path, state):
    flag = directory(path) / "request"
    while not state.stop_event.wait(3):
        try:
            data = read_state(path)
            if not data.get("active") or data.get("trial"):
                continue
            now = dt.datetime.now(LOCAL)
            day = now.date().isoformat()
            if flag.exists():
                action = flag.read_text()
                if action not in ("check", "install", "rollback"):
                    flag.unlink()
                    continue
            elif now.hour == 3 and data.get("day") != day and load_config(path).updates.automatic is True:
                data["day"] = day
                action = "auto"
                write_private(flag, b"auto")
            else:
                continue
            restart = False
            try:
                data["message"] = "Kontrolujem GitHub…"
                save_state(path, data)
                restart = change(path, data, action, state.lock)
            except ERRORS as exc:
                data["message"] = {
                    "installer": "Nová verzia vyžaduje inštaláciu cez SSH",
                    "checkout": "Skontroluj vetvu a miestne úpravy",
                }.get(str(exc), "Kontrola alebo skúška zlyhala")
            save_state(path, data)
            flag.unlink(missing_ok=True)
            if restart:
                state.update_restart.set()
                return
        except ERRORS:
            state.stop_event.wait(60)


def start(path, state):
    if os.environ.get("METEO_LAUNCHER"):
        threading.Thread(target=worker, args=(path, state), daemon=True, name="updates").start()


def ready():
    marker = os.environ.pop("METEO_TRIAL_READY", None)
    if marker:
        Path(marker).touch()


def trial(path, data, command, env, timeout=120):
    marker = directory(path) / "ready"
    marker.unlink(missing_ok=True)
    child = subprocess.Popen(command, env={**env, "METEO_TRIAL_READY": str(marker)})
    end = time.monotonic() + timeout
    while child.poll() is None and time.monotonic() < end:
        if marker.exists():
            data["previous"] = data["active"]
            data["active"] = data.pop("trial")
            data.pop("blocked", None)
            data["message"] = "Aktualizácia prebehla úspešne"
            save_state(path, data)
            marker.unlink(missing_ok=True)
            # Remove only obsolete, clean worktrees managed by this launcher.
            for old in directory(path).iterdir():
                if SHA.fullmatch(old.name) and old.name not in (data["active"], data["previous"]):
                    try:
                        git(path.parent, "worktree", "remove", str(old))
                    except ERRORS:
                        pass
            return child.wait()
        time.sleep(1)
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    data["blocked"] = data.pop("trial")
    data["message"] = "Štart zlyhal, beží pôvodná verzia"
    save_state(path, data)
    return None


def launch():
    root = Path(__file__).resolve().parent.parent
    path = root / "config.json"
    env = {**os.environ, "METEO_DATA_DIR": str(root), "PYTHONPATH": ""}

    def command(folder):
        return [sys.executable, str(folder / "main.py"), "--config", str(path)]

    folder = root
    try:
        if git(root, "branch", "--show-current") == BRANCH and os.geteuid() != 0:
            directory(path).mkdir(exist_ok=True, mode=0o700)
            base = git(root, "rev-parse", "HEAD")
            data = read_state(path)
            if data.get("base") != base:
                data = dict(base=base, active=base, message="Pripravené")
                save_state(path, data)
            env["METEO_LAUNCHER"] = "1"
            folder = source(path, data, data["active"])
            if "trial" in data:
                candidate = source(path, data, data["trial"])
                result = trial(path, data, command(candidate), env)
                if result is not None:
                    return result
            if not (folder / "main.py").is_file():
                folder = root
    except ERRORS:
        env.pop("METEO_LAUNCHER", None)
    os.execve(sys.executable, command(folder), env)


if __name__ == "__main__":
    sys.exit(launch())
