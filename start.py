"""
Meowdy launcher 🐾

Starts the bot and, if it is present, the web dashboard in the same server
(handy on Pterodactyl, where a server runs a single startup file).

- The bot is the main process: when it exits, everything exits
  (so the panel can restart the server).
- The dashboard runs alongside it and is restarted automatically if it crashes.
- The dashboard only starts once dashboard/settings.json exists (see the README).
- Before starting, new settings from the example files are added to your
  settings.json files without changing your values (see config_sync.py).

Usage: set the startup file to `start.py` in your panel, or run `python start.py`.
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time

import config_sync

ROOT = os.path.dirname(os.path.abspath(__file__))
DASHBOARD_DIR = os.path.join(ROOT, "dashboard")
PY = sys.executable
DASHBOARD_RESTART_DELAY = 10  # seconds

stopping = False
dashboard_proc = None


def log(msg: str) -> None:
    print(f"[meowdy] {msg}", flush=True)


def run_dashboard() -> None:
    global dashboard_proc
    while not stopping:
        log("Starting dashboard...")
        dashboard_proc = subprocess.Popen([PY, "-u", "main.py"], cwd=DASHBOARD_DIR)
        code = dashboard_proc.wait()
        if stopping:
            return
        log(f"Dashboard exited (code {code}). Restarting in {DASHBOARD_RESTART_DELAY}s...")
        time.sleep(DASHBOARD_RESTART_DELAY)


def missing_required_settings() -> list:
    """Settings the bot can't start without (they can also come from environment variables)."""
    try:
        with open(os.path.join(ROOT, "settings.json"), encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    required = {"token": "TOKEN", "client_id": "CLIENT_ID", "mongodb_url": "MONGODB_URL", "mongodb_name": "MONGODB_NAME"}
    return [key for key, env in required.items() if not str(settings.get(key, "")).strip() and not os.getenv(env)]


def main() -> None:
    global stopping
    config_sync.sync_all()

    missing = missing_required_settings()
    if missing:
        log(f"Fill in {', '.join(missing)} in settings.json and restart the server. 🐾")
        sys.exit(1)

    if not os.path.isfile(os.path.join(DASHBOARD_DIR, "main.py")):
        log("No ./dashboard folder found, starting the bot only.")
    elif not os.path.isfile(os.path.join(DASHBOARD_DIR, "settings.json")):
        log("Dashboard not configured (no dashboard/settings.json), starting the bot only.")
    else:
        threading.Thread(target=run_dashboard, daemon=True).start()
        time.sleep(3)  # let the dashboard open its port before the bot connects over IPC

    log("Starting bot...")
    bot = subprocess.Popen([PY, "-u", "main.py"], cwd=ROOT)

    def shutdown(*_):
        global stopping
        stopping = True
        for proc in (bot, dashboard_proc):
            if proc and proc.poll() is None:
                proc.terminate()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    code = bot.wait()
    stopping = True
    if dashboard_proc and dashboard_proc.poll() is None:
        dashboard_proc.terminate()
        try:
            dashboard_proc.wait(10)
        except subprocess.TimeoutExpired:
            dashboard_proc.kill()
    log(f"Bot exited (code {code}). Bye! 🐱")
    sys.exit(code)


if __name__ == "__main__":
    main()
