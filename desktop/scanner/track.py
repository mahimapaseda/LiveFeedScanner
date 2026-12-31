"""Follows each item across frames, so one item gives exactly one decision."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import numpy as np

from .detect import Blob, cut_out, sharpness


@dataclass
class Item:
    id: int
    blob: Blob
    seen_at: float
    speed: np.ndarray = field(default_factory=lambda: np.zeros(2))
    sizes: list[tuple[float, float]] = field(default_factory=list)
    shots: list[tuple[float, np.ndarray]] = field(default_factory=list)  # sharpest first
    submitted: bool = False
    verdict: str | None = None
    label: str = ""

    @property
    def size(self) -> tuple[float, float] | None:
        if not self.sizes:
            return None
        length, width = np.median(self.sizes, axis=0)
        return float(length), float(width)

    @property
    def images(self) -> list[np.ndarray]:
        return [image for _, image in self.shots]


class Tracker:
    """[update] returns the items that are ready to be judged, each of them once."""

    SHOTS = 3
    ENOUGH_FRAMES = 8
    LOST_AFTER = 0.5  # seconds

    def __init__(self):
        self.items: list[Item] = []
        self._ids = itertools.count(1)
        self._first: dict[int, float] = {}

    def update(self, frame: np.ndarray, blobs: list[Blob], now: float) -> list[Item]:
        for item, blob in self._match(blobs, now):
            self._see(frame, item, blob, now)
        ready = []
        for item in list(self.items):
            lost = now - item.seen_at > self.LOST_AFTER
            leaving = bool(item.sizes) and not item.blob.full
            if not item.submitted and (len(item.sizes) >= self.ENOUGH_FRAMES or leaving or lost):
                item.submitted = True
                # A blob that never came fully into view and vanished at once is noise at the edge.
                if item.sizes or now - self._first[item.id] > 1.0:
                    ready.append(item)
            if lost:
                self.items.remove(item)
                del self._first[item.id]
        return ready

    def flush(self) -> list[Item]:
        """Items that still have no decision, for when scanning stops."""
        ready = [i for i in self.items if not i.submitted and i.sizes]
        for item in ready:
            item.submitted = True
        self.items.clear()
        self._first.clear()
        return ready

    def _match(self, blobs: list[Blob], now: float) -> list[tuple[Item, Blob]]:
        pairs = []
        for item in self.items:
            expected = np.array(item.blob.center) + item.speed * (now - item.seen_at)
            for index, blob in enumerate(blobs):
                distance = float(np.hypot(*(expected - blob.center)))
                if distance < 0.6 * max(item.blob.length, blob.length):
                    pairs.append((distance, item.id, index, item))
        result, items, used = [], set(), set()
        for _, item_id, index, item in sorted(pairs, key=lambda p: p[:3]):
            if item_id not in items and index not in used:
                items.add(item_id)
                used.add(index)
                result.append((item, blobs[index]))
        for index, blob in enumerate(blobs):
            if index not in used:
                item = Item(next(self._ids), blob, now)
                self._first[item.id] = now
                self.items.append(item)
                result.append((item, blob))
        return result

    def _see(self, frame: np.ndarray, item: Item, blob: Blob, now: float) -> None:
        elapsed = now - item.seen_at
        # Only between two full views: while an item slides in, its visible centre is misleading.
        if elapsed > 0 and blob.full and item.blob.full:
            moved = (np.array(blob.center) - item.blob.center) / elapsed
            item.speed = moved if not item.speed.any() else 0.6 * item.speed + 0.4 * moved
        item.blob, item.seen_at = blob, now
        if not blob.full or item.submitted:
            return
        item.sizes.append((blob.length, blob.width))
        image = cut_out(frame, blob)
        item.shots.append((sharpness(image), image))
        item.shots.sort(key=lambda s: -s[0])
        del item.shots[self.SHOTS:]
