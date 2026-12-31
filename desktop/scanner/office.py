"""Keeps this PC and LiveFeed Admin in the office in step.

This PC always makes the call, so the factory network needs no open port. Scanning never waits
for the office: without internet everything goes on, and the counts are sent later.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

import cv2
import numpy as np

from .identify.product import normalise
from .identify.teach import TeachError

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)
ID = re.compile(r"^[0-9a-f]{32}$")
SAFE = re.compile(r"^(https://|http://(127\.0\.0\.1|localhost)(:\d+)?(/|$))", re.I)
LARGEST = 20_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following one would hand the key to another address."""

    def redirect_request(self, *_):
        return None


class Office:
    EVERY = 20.0  # seconds

    def __init__(self, engine: Engine):
        self.engine = engine
        self.status = "off"  # off, connecting, ok, offline or refused
        self._open = urllib.request.build_opener(_NoRedirect()).open
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="office", daemon=True)
        self._sent_all = None  # the address that already has every day
        self._was_running = False

    @property
    def linked(self) -> bool:
        return bool(self.engine.settings["office_url"] and self.engine.settings["office_key"])

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def wake(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        # New items wait until the line stops, so look as soon as it does.
        forget = self.engine.listen(self._watch)
        while not self._stop.is_set():
            self._wake.clear()
            try:
                again = self.linked and self.sync()
                status = "ok" if self.linked else "off"
            except urllib.error.HTTPError as error:
                again, status = False, "refused" if error.code in (401, 403) else "offline"
                log.warning("The office answered %s", error.code)
            except (OSError, ValueError) as error:
                again, status = False, "offline"
                log.warning("The office cannot be reached: %s", error)
            except Exception:
                again, status = False, "offline"
                log.exception("Working with the office failed")
            if status != self.status:
                self.status = status
                self.engine.changed()
            if not again:
                self._wake.wait(self.EVERY)
        forget()

    def _watch(self) -> None:
        if self._was_running and not self.engine.running:
            self._wake.set()
        self._was_running = self.engine.running

    # One round -----------------------------------------------------------------------------

    def sync(self) -> bool:
        """Sends the counts and the state of the items, then makes the changes the office asked for."""
        everything = self._sent_all != self.engine.settings["office_url"]
        wanted = json.loads(self._call("api/factory/sync", self.report(None if everything else 3)))
        self._sent_all = self.engine.settings["office_url"]
        if self.engine.running or self.engine.teaching or self.engine.judge is None:
            return False
        return self.apply(wanted)

    def report(self, last_days: int | None) -> dict:
        photos = self.engine.store.office_photos()
        return {
            "source": self.engine.store.office_id(), "running": self.engine.running,
            "days": self.engine.store.days(last_days),
            "products": [{
                "id": p.id, "name": p.name, "ready": p.ready,
                "photos": {k: r["error"] for k, r in photos.items() if r["product_id"] == p.id},
                "views": [{"id": v.id, "taught": v.taught, "words": [{"text": w.text[:80], "required": w.required} for w in v.words[:200]]}
                          for v in p.views]} for p in self.engine.products]}

    def apply(self, wanted: dict) -> bool:
        engine, store, changed = self.engine, self.engine.store, False
        here = {p.id: p for p in engine.products}
        for product_id in wanted["gone"]:
            if product_id in here:
                engine.edit(lambda: store.delete_product(product_id))
                changed = True
        for item in wanted["products"]:
            if self._stop.is_set() or engine.running or engine.teaching:
                return False
            if not ID.match(item["id"]):
                raise ValueError("bad id")
            product = here.get(item["id"])
            name = str(item["name"]).strip()[:80]
            if product is None:
                engine.edit(lambda: store.add_product(name, item["id"]))
                changed = True
            elif product.name != name:
                engine.edit(lambda: store.rename_product(product.id, name))
                changed = True
            changed |= self._photos(item)
            for view in product.views if product else []:
                keep = item["words"].get(view.id)
                if keep is None or {normalise(w) for w in keep} == {w.text for w in view.required}:
                    continue
                keep = {normalise(w) for w in keep}
                for word in view.words:
                    word.required = word.text in keep
                engine.edit(lambda: store.set_words(view.id, view.words))
                changed = True
        return changed

    def _photos(self, item: dict) -> bool:
        engine, store, changed = self.engine, self.engine.store, False
        here = {k for k, r in store.office_photos().items() if r["product_id"] == item["id"]}
        for photo_id in here - set(item["photos"]):
            engine.edit(lambda: store.forget_office_photo(photo_id))
            changed = True
        for photo_id in item["photos"]:
            if photo_id in here:
                continue
            if not ID.match(photo_id):
                raise ValueError("bad id")
            data = self._call(f"api/factory/photos/{photo_id}")
            image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            view_id = error = None
            try:
                if image is None:
                    raise TeachError("not_an_image")
                view_id = engine.add_photo(item["id"], image)
            except TeachError as problem:
                error = str(problem)
            store.keep_office_photo(photo_id, item["id"], view_id, error)
            changed = True
        return changed

    def _call(self, path: str, body: dict | None = None) -> bytes:
        address = self.engine.settings["office_url"].rstrip("/") + "/"
        if not SAFE.match(address):
            raise ValueError("The office address must start with https://")
        request = urllib.request.Request(
            address + path, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.engine.settings['office_key']}", "Content-Type": "application/json", "User-Agent": "LiveFeed-Dashboard"})
        with self._open(request, timeout=15) as response:
            data = response.read(LARGEST + 1)
        if len(data) > LARGEST:
            raise ValueError("The answer is too big")
        return data
