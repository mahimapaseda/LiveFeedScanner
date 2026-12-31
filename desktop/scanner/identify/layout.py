"""Compares the print cell by cell. Used for products without readable words."""
from __future__ import annotations

import cv2
import numpy as np

CELL = 40


def _detail(image: np.ndarray) -> np.ndarray:
    """Print detail with lighting and shadows removed."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    base = cv2.GaussianBlur(gray, (0, 0), 12)
    return cv2.GaussianBlur((gray - base) / (base + 30), (0, 0), 1.2)


def cells(reference: np.ndarray, aligned: np.ndarray) -> np.ndarray:
    """Likeness per cell, 1 for identical print. Small wrinkles are smoothed out first."""
    before, after = (cv2.cvtColor(i, cv2.COLOR_BGR2GRAY) for i in (reference, aligned))
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST).calc(before, after, None)
    flow = np.clip(cv2.GaussianBlur(flow, (0, 0), 16), -14, 14)
    h, w = before.shape
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    aligned = cv2.remap(aligned, x + flow[..., 0], y + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    a, b = _detail(reference), _detail(aligned)
    mean = lambda z: cv2.boxFilter(z, -1, (CELL, CELL))  # noqa: E731
    ma, mb = mean(a), mean(b)
    va, vb, cov = mean(a * a) - ma * ma, mean(b * b) - mb * mb, mean(a * b) - ma * mb
    likeness = (2 * cov + 0.0012) / (va + vb + 0.0012)
    half = CELL // 2
    return likeness[half:max(half + 1, h - half):half, half:max(half + 1, w - half):half]


def difference(usual: np.ndarray, found: np.ndarray) -> float:
    """How far the worst few cells fall below what good items showed."""
    drop = np.sort((usual - found).clip(0).ravel())
    return float(drop[-6:].mean())
