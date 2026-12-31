"""Runs the camera, the item finder and the judge, and keeps the state the screen shows."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .alerts import Alerts
from .camera import Camera, hide_password
from .detect import Belt, Detector
from .identify.decide import Decision, Judge, Verdict
from .identify.product import Product
from .office import Office
from .identify.teach import MIN_PASSES, Pass, TeachError, from_passes, from_photo
from .store import Store
from .track import Item, Tracker

log = logging.getLogger(__name__)

COLORS = {"ok": (80, 170, 40), "wrong": (40, 40, 220), "unsure": (0, 170, 240), None: (230, 230, 230)}


class EngineError(ValueError):
    """The message is a code the screen translates."""


class Engine:
    QUEUE = 6  # more waiting items than this means the PC cannot keep up
    TEACH_MAX = 30
    LONGEST_GAP = 0.5  # seconds without a picture after which an item could have been missed
    COVERED_FOR = 3.0  # seconds before a changed belt view counts as a fault

    def __init__(self, store: Store, alerts: Alerts, make_judge: Callable[[], Judge]):
        self.store = store
        self.alerts = alerts
        self._make_judge = make_judge
        self.judge: Judge | None = None
        self._lock = threading.RLock()
        self._ai = threading.Lock()  # one AI job at a time keeps a small PC responsive
        self._stop = threading.Event()
        self._jobs: queue.Queue[tuple[int, Item]] = queue.Queue(self.QUEUE)
        self._listeners: list[Callable[[], None]] = []
        self._threads: list[threading.Thread] = []

        self.settings = store.settings()
        self.products = store.products()
        self.belt = store.belt()
        self.alerts.sound = self.settings["sound"]
        self.camera: Camera | None = None
        self.detector: Detector | None = None
        self.tracker = Tracker()
        self.running = False
        self._run_id = 0
        self.teaching: dict | None = None
        self.last: dict | None = None
        self.fault: str | None = "starting"
        self._covered_since: float | None = None
        self._recent: deque[np.ndarray] = deque(maxlen=25)
        self._picture: bytes | None = None
        self._picture_number = 0
        self._watched_at = 0.0
        self._busy_since: float | None = None
        self._beat = time.monotonic()
        self._frame_at: float | None = None
        self.office = Office(self)
        self._broken: dict[str, float] = {}  # problem -> when to forget it

    # Life cycle ----------------------------------------------------------------------------

    def start(self) -> None:
        self._reset_detector()
        self._open_camera()
        for work in (self._watch, self._decide, self._guard):
            thread = threading.Thread(target=self._keep_going, args=(work,), name=work.__name__, daemon=True)
            thread.start()
            self._threads.append(thread)
        self.office.start()

    def stop(self) -> None:
        self._stop.set()
        self.office.stop()
        for thread in self._threads:
            thread.join(timeout=5)
        if self.camera:
            self.camera.stop()
        self.alerts.fault(False)

    def _keep_going(self, work: Callable[[], None]) -> None:
        while not self._stop.is_set():
            try:
                work()
            except Exception:
                log.exception("%s failed and is starting again", work.__name__)
                self._broken["internal"] = time.monotonic() + 5
                self._stop.wait(1)

    def listen(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback)

    def changed(self) -> None:
        for callback in list(self._listeners):
            callback()

    # Camera thread -------------------------------------------------------------------------

    def _open_camera(self) -> None:
        old, self.camera = self.camera, None
        if old:
            old.stop()
        if self.settings["source"]:
            self.camera = Camera(self.settings["source"]).start()

    def _reset_detector(self) -> None:
        self.detector = Detector(self.belt, tuple(self.settings["area"])) if self.belt else None
        self.tracker = Tracker()
        self._covered_since = None

    def _watch(self) -> None:
        number, current = 0, None
        while not self._stop.is_set():
            self._beat = time.monotonic()
            camera = self.camera
            if camera is None:
                self._stop.wait(0.2)
                continue
            if camera is not current:
                current, number = camera, 0
            number, frame = camera.read(number)
            if frame is not None:
                with self._lock:
                    self._frame(frame, time.monotonic())

    def _frame(self, frame: np.ndarray, now: float) -> None:
        self._recent.append(frame)
        since, self._frame_at = self._frame_at, now
        if self.running and since is not None and now - since > self.LONGEST_GAP:
            # Items may have gone by unseen, and old tracks could swallow the packets that follow.
            log.warning("No pictures for %.1f s while scanning", now - since)
            self.tracker = Tracker()
            self._finish(Item(0, None, now), Decision(Verdict.UNSURE, "gap"), 0)
        if self.detector:
            blobs = self.detector.find(frame)
            if not self.detector.covered:
                self._covered_since = None
            elif self._covered_since is None:
                self._covered_since = now
            for item in self.tracker.update(frame, blobs, now):
                self._ready(item)
        if now - self._watched_at < 5:
            self._draw(frame)

    def _ready(self, item: Item) -> None:
        if self.teaching and self.teaching["state"] == "collecting":
            if item.images and len(self.teaching["passes"]) < self.TEACH_MAX:
                self.teaching["passes"].append(Pass(item.images[0], self._real_size(item.size)))
                item.verdict = "ok"
                self.changed()
        elif self.running:
            try:
                self._jobs.put_nowait((self._run_id, item))
            except queue.Full:
                # Never let an item pass in silence because the PC is behind.
                self._finish(item, Decision(Verdict.UNSURE, "too_fast"), 0)

    def _real_size(self, size: tuple[float, float] | None) -> tuple[float, float] | None:
        scale = self.settings["mm_per_px"] or 1.0
        return (size[0] * scale, size[1] * scale) if size else None

    # Judge thread --------------------------------------------------------------------------

    def _decide(self) -> None:
        if self.judge is None:
            self.judge = self._make_judge()
            self.changed()
        while not self._stop.is_set():
            try:
                run_id, item = self._jobs.get(timeout=0.3)
            except queue.Empty:
                continue
            if run_id != self._run_id:
                continue
            self._busy_since = begin = time.monotonic()
            try:
                with self._ai:
                    decision = self.judge.judge(item.images, self._real_size(item.size), self.expected(), self.products)
            except Exception:
                log.exception("Judging an item failed")
                decision = Decision(Verdict.UNSURE, "internal")
            finally:
                self._busy_since = None
            with self._lock:
                if run_id == self._run_id:
                    self._finish(item, decision, round(1000 * (time.monotonic() - begin)))

    def expected(self) -> list[Product]:
        active = set(self.settings["active"])
        return [p for p in self.products if p.id in active]

    def _finish(self, item: Item, decision: Decision, took_ms: int) -> None:
        verdict = decision.verdict.value
        item.verdict = verdict
        item.label = decision.product.name if decision.product and verdict == "ok" else ""
        self.alerts.item(verdict)  # first: nothing below may delay or prevent the alert
        names = ", ".join(p.name for p in self.expected())
        self.last = {"id": None, "at": time.time(), "verdict": verdict, "reason": decision.reason, "detail": decision.detail,
                     "expected": names, "name": item.label, "took_ms": took_ms}
        try:
            picture = item.images[0] if item.images else None
            self.last["id"] = self.store.add_event(verdict, decision.reason, decision.detail, names, picture, took_ms)
        except Exception:
            log.exception("Could not save the event")
            self._broken["disk"] = float("inf")
        else:
            self._broken.pop("disk", None)
        self.changed()

    # Guard thread --------------------------------------------------------------------------

    def _guard(self) -> None:
        cleaned = 0.0
        while not self._stop.wait(0.5):
            fault = self._find_fault()
            if fault != self.fault:
                log.info("State: %s", fault or "fine")
                self.fault = fault
                self.changed()
            # Before scanning starts nobody relies on the system, so it stays quiet.
            self.alerts.fault(self.running and fault is not None)
            if time.monotonic() - cleaned > 3600 or not cleaned:
                cleaned = time.monotonic()
                self.store.clean_up(self.settings["keep_days"], self.settings["keep_gb"])

    def _find_fault(self) -> str | None:
        now = time.monotonic()
        if self.judge is None:
            return "starting"
        if not self.settings["source"]:
            return "no_camera"
        if self.camera is None or not self.camera.alive:
            return "camera_lost"
        if now - self._beat > 5 or (self._busy_since and now - self._busy_since > 20):
            return "stuck"
        for problem, until in list(self._broken.items()):
            if now < until:
                return problem
        if self.belt is None:
            return "no_belt"
        if self._recent and (self._recent[-1].shape[1], self._recent[-1].shape[0]) != self.belt.frame_size:
            return "camera_changed"
        if self._covered_since and now - self._covered_since > self.COVERED_FOR:
            return "view_changed"
        return None

    # Commands ------------------------------------------------------------------------------

    def scan(self, on: bool) -> None:
        with self._lock:
            if on == self.running:
                return
            if on:
                if self.teaching:
                    raise EngineError("teaching")
                if self.belt is None:
                    raise EngineError("no_belt")
                expected = self.expected()
                if not expected or not all(p.ready for p in expected):
                    raise EngineError("no_product")
                self.tracker = Tracker()
                self._frame_at = None
                self.last = None
            else:
                for item in self.tracker.flush():
                    self._finish(item, Decision(Verdict.UNSURE, "stopped"), 0)
            self._run_id += 1
            self.running = on
            self.store.set(running=on)
        self.changed()

    def resume(self) -> None:
        """Continues scanning after a restart, if it was on before."""
        if self.settings["running"]:
            try:
                self.scan(True)
            except EngineError as error:
                log.warning("Could not continue scanning: %s", error)
                self.store.set(running=False)

    def _idle(self) -> None:
        if self.running:
            raise EngineError("stop_first")

    def choose(self, product_ids: list[str]) -> None:
        with self._lock:
            self._idle()
            known = {p.id for p in self.products}
            self.configure(active=[i for i in product_ids if i in known])

    def configure(self, **values) -> None:
        with self._lock:
            before = self.settings
            if self.running and values.keys() & {"source", "area", "mm_per_px"}:
                raise EngineError("stop_first")
            self.store.set(**values)
            self.settings = self.store.settings()
            self.alerts.set_sound(self.settings["sound"])
            if self.settings["area"] != before["area"]:
                self._reset_detector()
        if self.settings["source"] != before["source"]:
            self._open_camera()
        self.changed()

    def learn_belt(self) -> None:
        with self._lock:
            self._idle()
            if not self.camera or not self.camera.alive or len(self._recent) < 10:
                raise EngineError("camera_lost")
            size = self._recent[-1].shape
            self.belt = Belt.learn([f for f in self._recent if f.shape == size])
            self.store.save_belt(self.belt)
            self._reset_detector()
        self.changed()

    def calibrate(self, millimetres: float) -> float:
        """Uses the one item now lying on the belt, whose real long side is known."""
        with self._lock:
            self._idle()
            full = [i for i in self.tracker.items if i.blob.full and i.sizes]
            if len(full) != 1:
                raise EngineError("need_one_item")
            scale = millimetres / full[0].size[0]
        self.configure(mm_per_px=scale)
        return scale

    def reload_products(self) -> None:
        with self._lock:
            self.products = self.store.products()
            known = {p.id for p in self.products}
            active = [i for i in self.settings["active"] if i in known]
            if active != self.settings["active"]:
                self.store.set(active=active)
                self.settings = self.store.settings()
        self.changed()

    def edit(self, change: Callable[[], object]):
        """Changes products while scanning is off, so a batch is judged by one set of rules."""
        with self._lock:
            self._idle()
            result = change()
        self.reload_products()
        return result

    def add_photo(self, product_id: str, photo: np.ndarray) -> str:
        if self.judge is None:
            raise EngineError("starting")
        self._idle()
        with self._ai:
            view = from_photo(self.judge, photo)
        self.edit(lambda: self.store.add_view(product_id, view))
        return view.id

    def restore(self, source: Path) -> None:
        with self._lock:
            self._idle()
            if self.teaching:
                raise EngineError("teaching")
            before = self.settings["source"]
            self.store.restore(source)
            self.store.set(running=False)
            self.settings = self.store.settings()
            self.belt = self.store.belt()
            self.alerts.set_sound(self.settings["sound"])
            self._reset_detector()
        if self.settings["source"] != before:
            self._open_camera()
        self.reload_products()

    # Teaching ------------------------------------------------------------------------------

    def teach_start(self, product_id: str) -> None:
        with self._lock:
            self._idle()
            if self.judge is None:
                raise EngineError("starting")
            if self.fault:
                raise EngineError(self.fault)
            if self.teaching and self.teaching["state"] == "working":
                raise EngineError("teaching")
            self.tracker = Tracker()
            self.teaching = {"product": product_id, "state": "collecting", "passes": [], "error": None, "odd": 0}
        self.changed()

    def teach_cancel(self) -> None:
        with self._lock:
            if self.teaching and self.teaching["state"] != "working":
                self.teaching = None
        self.changed()

    def teach_finish(self) -> None:
        with self._lock:
            session = self.teaching
            if not session or session["state"] != "collecting":
                raise EngineError("not_teaching")
            if len(session["passes"]) < MIN_PASSES:
                raise EngineError("too_few_passes")
            session["state"] = "working"
        threading.Thread(target=self._teach, args=(session,), name="teach", daemon=True).start()
        self.changed()

    def _teach(self, session: dict) -> None:
        try:
            with self._ai:
                view, odd = from_passes(self.judge, session["passes"])
            self.edit(lambda: self.store.add_view(session["product"], view))
            session.update(state="done", odd=odd)
        except TeachError as error:
            session.update(state="failed", error=str(error))
        except Exception:
            log.exception("Teaching failed")
            session.update(state="failed", error="internal")
        self.changed()

    # Screen --------------------------------------------------------------------------------

    def _draw(self, frame: np.ndarray) -> None:
        zoom = min(1.0, 960 / frame.shape[1])
        view = cv2.resize(frame, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)
        h, w = view.shape[:2]
        x0, y0, x1, y1 = self.settings["area"]
        cv2.rectangle(view, (int(x0 * w), int(y0 * h)), (int(x1 * w) - 1, int(y1 * h) - 1), (200, 160, 60), 1)
        for item in self.tracker.items:
            corners = (item.blob.corners() * zoom).astype(np.int32)
            cv2.polylines(view, [corners], True, COLORS[item.verdict], 4 if item.verdict else 2, cv2.LINE_AA)
        self._picture = cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
        self._picture_number += 1

    def picture(self) -> tuple[int, bytes | None]:
        self._watched_at = time.monotonic()
        return self._picture_number, self._picture

    def state(self) -> dict:
        with self._lock:
            midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
            teaching = self.teaching and {k: v for k, v in self.teaching.items() if k != "passes"} | {
                "count": len(self.teaching["passes"]), "need": MIN_PASSES, "good": 10}
            return {
                "running": self.running, "fault": self.fault, "last": self.last, "teaching": teaching,
                "active": self.settings["active"], "today": self.store.counts(midnight), "sound": self.settings["sound"],
                "soundFailed": self.alerts.failed, "office": self.office.status, "language": self.settings["language"], "belt": self.belt is not None,
                "source": hide_password(self.settings["source"]), "calibrated": self.settings["mm_per_px"] is not None,
            }
