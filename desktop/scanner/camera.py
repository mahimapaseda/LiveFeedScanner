"""Reads a camera on its own thread and keeps only the newest frame."""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path

# Must be set before OpenCV opens a stream: TCP avoids torn frames, the timeout (microseconds)
# stops a dead camera from blocking forever.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|timeout;5000000|fflags;nobuffer")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

log = logging.getLogger(__name__)
STREAM = re.compile(r"^(rtsp|rtsps|http|https)://", re.I)


def hide_password(source: str) -> str:
    return re.sub(r"(://[^:/@\s]*):[^@\s]*@", r"\1:***@", source)


def is_file(source: str) -> bool:
    return not source.isdigit() and not STREAM.match(source)


def open_source(source: str) -> cv2.VideoCapture:
    if source.isdigit():
        return cv2.VideoCapture(int(source), cv2.CAP_DSHOW)
    capture = cv2.VideoCapture(source, cv2.CAP_FFMPEG)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


class Camera:
    """[read] waits for a frame newer than the last one it returned."""

    STALE_AFTER = 3.0

    def __init__(self, source: str):
        self.source = source.strip()
        self._new = threading.Condition()
        self._frame: np.ndarray | None = None
        self._number = 0
        self._at = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)

    def start(self) -> "Camera":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=6)

    @property
    def alive(self) -> bool:
        return self._frame is not None and time.monotonic() - self._at < self.STALE_AFTER

    def read(self, after: int, timeout: float = 0.5) -> tuple[int, np.ndarray | None]:
        with self._new:
            self._new.wait_for(lambda: self._number > after, timeout)
            return (self._number, self._frame) if self._number > after else (after, None)

    def _run(self) -> None:
        wait = 1.0
        while not self._stop.is_set():
            capture = None
            try:
                if is_file(self.source) and not Path(self.source).is_file():
                    raise FileNotFoundError(self.source)
                capture = open_source(self.source)
                if capture.isOpened():
                    log.info("Camera connected: %s", hide_password(self.source))
                    wait = 1.0
                    self._pump(capture)
                if not self._stop.is_set():
                    log.warning("Camera lost: %s", hide_password(self.source))
            except Exception:
                log.exception("Camera error")
            finally:
                if capture is not None:
                    capture.release()
            self._stop.wait(wait)
            wait = min(wait * 2, 10.0)

    def _pump(self, capture: cv2.VideoCapture) -> None:
        # Files are played at their own speed and repeated; live streams come at camera speed.
        step = 1 / (capture.get(cv2.CAP_PROP_FPS) or 25) if is_file(self.source) else 0
        due = time.monotonic()
        while not self._stop.is_set():
            ok, frame = capture.read()
            if not ok:
                if not step or not capture.set(cv2.CAP_PROP_POS_FRAMES, 0):
                    return
                ok, frame = capture.read()
                if not ok:
                    return
            if step:
                due = max(due + step, time.monotonic() - 1)
                self._stop.wait(max(0.0, due - time.monotonic()))
            with self._new:
                self._frame, self._at = frame, time.monotonic()
                self._number += 1
                self._new.notify_all()
