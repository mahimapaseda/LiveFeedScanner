"""What the system knows about a product."""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import cv2
import numpy as np

from .align import Features, features
from .ocr import Box, normalise


@dataclass
class Word:
    text: str
    box: Box
    required: bool = True

    def __post_init__(self):
        self.text = normalise(self.text)


@dataclass
class View:
    """One side of the product, as seen from above."""

    id: str
    reference: np.ndarray
    words: list[Word]
    looks: np.ndarray  # one row per example
    look_floor: float
    taught: int = 0  # how many passes it was learned from; 0 for an uploaded photo
    size: tuple[float, float] | None = None
    size_spread: float = 0.0
    usual_cells: np.ndarray | None = None
    cell_limit: float = 0.0
    _features: Features | None = field(default=None, repr=False)

    @property
    def features(self) -> Features:
        if self._features is None:
            self._features = features(self.reference)
        return self._features

    @property
    def required(self) -> list[Word]:
        return [w for w in self.words if w.required and w.text]

    @property
    def usable(self) -> bool:
        """Without words to read, only a taught view knows enough to approve anything."""
        return bool(self.required) or self.usual_cells is not None

    def pack(self) -> bytes:
        data = {"reference": cv2.imencode(".png", self.reference)[1], "looks": self.looks,
                "numbers": np.array([self.look_floor, self.taught, self.size_spread, self.cell_limit, *(self.size or (0, 0))])}
        if self.usual_cells is not None:
            data["usual_cells"] = self.usual_cells
        buffer = io.BytesIO()
        np.savez_compressed(buffer, **data)
        return buffer.getvalue()

    @classmethod
    def unpack(cls, view_id: str, words: list[Word], blob: bytes) -> "View":
        with np.load(io.BytesIO(blob), allow_pickle=False) as data:
            floor, taught, spread, limit, length, width = data["numbers"]
            return cls(view_id, cv2.imdecode(data["reference"], cv2.IMREAD_COLOR), words, data["looks"], float(floor),
                       int(taught), (float(length), float(width)) if length else None, float(spread),
                       data["usual_cells"] if "usual_cells" in data else None, float(limit))


@dataclass
class Product:
    id: str
    name: str
    views: list[View] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return any(v.usable for v in self.views)
