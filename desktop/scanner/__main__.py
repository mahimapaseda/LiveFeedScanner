"""  python -m scanner           opens the window and keeps the engine running
  python -m scanner --serve   runs only the engine (used by the window)"""
from __future__ import annotations

import argparse
import logging
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .store import data_dir

ROOT = Path(__file__).resolve().parent.parent
PORT = 8765
log = logging.getLogger("scanner")


def set_up_log(name: str) -> None:
    folder = data_dir() / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / f"{name}.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def serve(port: int, key: str) -> None:
    import uvicorn

    from .alerts import Alerts, Speaker
    from .api import create_app
    from .engine import Engine
    from .identify.decide import Judge
    from .identify.embed import DinoEmbedder
    from .identify.ocr import Reader
    from .store import Store

    set_up_log("engine")
    # One core stays free for the camera and the screen.
    threads = max(1, min(4, (os.cpu_count() or 4) - 1))
    engine = Engine(Store(data_dir()), Alerts([Speaker()]),
                    lambda: Judge(DinoEmbedder(ROOT / "models" / "dinov2-small.onnx", threads), Reader(threads)))
    threading.Thread(target=_leave_with_parent, daemon=True).start()
    uvicorn.run(create_app(engine, key), host="127.0.0.1", port=port, log_config=None, access_log=False)


def _leave_with_parent() -> None:
    """The window holds our input pipe open. When it closes, the window is gone and so are we."""
    if sys.stdin is None or sys.stdin.isatty() or os.environ.get("LFS_ALONE"):
        return
    sys.stdin.read()
    os._exit(0)


class Supervisor:
    """Starts the engine, starts it again if it dies or hangs, and sounds the alarm meanwhile."""

    def __init__(self, key: str):
        from .alerts import Alerts, Speaker

        self.key = key
        self.port = PORT
        self.alarm = Alerts([Speaker()])
        self.process: subprocess.Popen | None = None
        self.closing = threading.Event()
        self.up = threading.Event()

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.port}/open?given={self.key}"

    def run(self) -> None:
        failures, was_up = 0, False
        self._launch()
        started = time.monotonic()
        while not self.closing.wait(1):
            if self._answers():
                failures, was_up = 0, True
                self.up.set()
                self.alarm.fault(False)
                continue
            failures += 1
            dead = self.process.poll() is not None
            slow_start = not was_up and time.monotonic() - started < 60
            if not dead and (slow_start or failures < 8):
                continue
            log.error("The engine stopped (exit code %s); starting it again", self.process.poll())
            self.alarm.fault(True)
            self._kill()
            self._launch()
            started, failures, was_up = time.monotonic(), 0, False

    def close(self) -> None:
        self.closing.set()
        self.alarm.fault(False)
        self._kill()

    def _launch(self) -> None:
        command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "scanner"]
        self.process = subprocess.Popen(
            [*command, "--serve", "--port", str(self.port)], stdin=subprocess.PIPE, cwd=ROOT,
            env=os.environ | {"LFS_KEY": self.key}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _kill(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.stdin.close()  # asks it to leave
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def _answers(self) -> bool:
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/state", headers={"Cookie": f"lfs_key={self.key}"})
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                return response.status == 200
        except OSError:
            return False


def window(full_screen: bool) -> int:
    set_up_log("window")
    # Holding this port marks that the app is already open.
    single = socket.socket()
    try:
        single.bind(("127.0.0.1", PORT + 1))
    except OSError:
        log.warning("The app is already open")
        return 1

    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    supervisor = Supervisor(secrets.token_urlsafe(24))
    watcher = threading.Thread(target=supervisor.run, daemon=True)
    watcher.start()
    screen = webview.create_window("LiveFeed Dashboard", html=WAITING, width=1280, height=800, min_size=(960, 640),
                                   fullscreen=full_screen, background_color="#0f1418", confirm_close=True)

    def show() -> None:
        while not supervisor.up.wait(1):
            if supervisor.closing.is_set():
                return
        screen.load_url(supervisor.address)

    webview.start(show)
    supervisor.close()
    single.close()
    return 0


WAITING = """<body style="background:#0f1418;color:#e8eef2;font:24px 'Nirmala UI','Segoe UI';display:grid;place-items:center;height:95vh">
<div>ආරම්භ වෙමින් පවතී… / Starting…</div></body>"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--fullscreen", action="store_true")
    args = parser.parse_args()
    if args.serve:
        serve(args.port, os.environ.get("LFS_KEY") or secrets.token_urlsafe(24))
        return 0
    return window(args.fullscreen)


if __name__ == "__main__":
    sys.exit(main())
