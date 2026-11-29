"""
Opens the dashboard, starting the server in the background if it is not running.
The server stops by itself 15 minutes after the last dashboard tab is closed.
"""
import ctypes
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).parent
URL = "http://127.0.0.1:8000"


def is_running() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/health", timeout=2) as res:
            return "problems" in json.load(res)
    except (OSError, ValueError):
        return False


def open_when_ready():
    for _ in range(60):
        if is_running():
            webbrowser.open(URL)
            return
        time.sleep(0.5)


def main():
    if is_running():
        webbrowser.open(URL)
        return
    os.chdir(BASE_DIR)
    (BASE_DIR / "logs").mkdir(exist_ok=True)
    log = BASE_DIR / "logs" / "dashboard.log"
    # pythonw has no console, so both streams must point at a file
    sys.stdout = sys.stderr = open(log, "w", encoding="utf-8", buffering=1)
    try:
        import uvicorn
        from app import app, idle_watchdog

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000))
        threading.Thread(target=open_when_ready, daemon=True).start()
        threading.Thread(target=idle_watchdog, args=(server,), daemon=True).start()
        server.run()
    except BaseException as e:  # uvicorn exits through SystemExit when the port is taken
        print(f"Dashboard stopped: {e!r}")
        ctypes.windll.user32.MessageBoxW(
            0, f"The dashboard could not start.\nSee {log}", "Job Radar", 0x10)


if __name__ == "__main__":
    main()
