"""Finds items as anything that differs from the learned empty belt."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

WORK_WIDTH = 640


@dataclass(frozen=True)
class Blob:
    """Positions and sizes are in full-frame pixels; [length] is always the longer side."""

    center: tuple[float, float]
    length: float
    width: float
    angle: float
    full: bool  # completely inside the scan area

    def corners(self) -> np.ndarray:
        return cv2.boxPoints((self.center, (self.length, self.width), self.angle))


class Belt:
    """The empty belt: its usual look and how much each spot normally varies."""

    def __init__(self, mean: np.ndarray, noise: np.ndarray, frame_size: tuple[int, int]):
        self.mean = mean.astype(np.float32)
        self.noise = noise.astype(np.float32)
        self.frame_size = frame_size

    @staticmethod
    def shrink(frame: np.ndarray) -> np.ndarray:
        height, width = frame.shape[:2]
        size = (WORK_WIDTH, round(height * WORK_WIDTH / width))
        return cv2.GaussianBlur(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), (5, 5), 0)

    @classmethod
    def learn(cls, frames: list[np.ndarray]) -> "Belt":
        stack = np.stack([cls.shrink(f) for f in frames]).astype(np.float32)
        noise = cv2.GaussianBlur(stack.std(0).max(-1), (0, 0), 5)
        return cls(np.median(stack, 0), noise, (frames[0].shape[1], frames[0].shape[0]))


class Detector:
    MIN_AREA = 0.004  # of the scan area
    COVERED = 0.7  # more than this means the camera moved or the light changed, not an item

    def __init__(self, belt: Belt, area: tuple[float, float, float, float] = (0, 0, 1, 1)):
        self.belt = belt
        height, width = belt.mean.shape[:2]
        self.box = (round(area[0] * width), round(area[1] * height), round(area[2] * width), round(area[3] * height))
        self.scale = belt.frame_size[0] / width
        self.covered = False

    def find(self, frame: np.ndarray) -> list[Blob]:
        if (frame.shape[1], frame.shape[0]) != self.belt.frame_size:
            self.covered = True
            return []
        x0, y0, x1, y1 = self.box
        view = Belt.shrink(frame)[y0:y1, x0:x1].astype(np.float32)
        mean, noise = self.belt.mean[y0:y1, x0:x1], self.belt.noise[y0:y1, x0:x1]
        # Follow slow light changes, measured where nothing is lying on the belt.
        gain = float(np.clip(np.median(view.mean(-1) / (mean.mean(-1) + 1)), 0.6, 1.6))
        change = np.abs(view - mean * gain).max(-1)
        mask = (change > np.maximum(16, 5 * noise)).astype(np.uint8)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel), cv2.MORPH_OPEN, kernel)
        self.covered = mask.mean() > self.COVERED
        if self.covered:
            return []
        free = mask == 0
        if free.mean() > 0.5:
            learned = self.belt.mean[y0:y1, x0:x1]
            learned[free] += 0.01 * (view[free] - learned[free])

        blobs = []
        height, width = mask.shape
        for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.contourArea(contour) < self.MIN_AREA * height * width:
                continue
            x, y, w, h = cv2.boundingRect(contour)
            full = x > 2 and y > 2 and x + w < width - 2 and y + h < height - 2
            (cx, cy), (a, b), angle = cv2.minAreaRect(contour)
            if a < b:
                a, b, angle = b, a, angle + 90
            s = self.scale
            blobs.append(Blob(((cx + x0) * s, (cy + y0) * s), a * s, b * s, angle, full))
        return blobs


def cut_out(frame: np.ndarray, blob: Blob, margin: float = 0.04, max_width: int = 640) -> np.ndarray:
    """The item turned so its long side is level. It can still be upside down."""
    length, width = blob.length * (1 + 2 * margin), blob.width * (1 + 2 * margin)
    zoom = min(1.0, max_width / length)
    size = (max(8, round(length * zoom)), max(8, round(width * zoom)))
    matrix = cv2.getRotationMatrix2D(blob.center, blob.angle, zoom)
    matrix[:, 2] += np.array(size) / 2 - blob.center
    return cv2.warpAffine(frame, matrix, size, flags=cv2.INTER_AREA if zoom < 0.6 else cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def sharpness(image: np.ndarray) -> float:
    return float(cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var())
