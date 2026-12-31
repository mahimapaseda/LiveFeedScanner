"""Lines an item picture up with a reference picture of the same design."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

WIDTH = 480  # every reference is stored at this width


@dataclass
class Features:
    points: np.ndarray
    descriptors: np.ndarray | None


def to_width(image: np.ndarray, width: int = WIDTH) -> np.ndarray:
    height = max(8, round(image.shape[0] * width / image.shape[1]))
    shrink = image.shape[1] > width
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_LINEAR)


def features(image: np.ndarray) -> Features:
    keys, descriptors = cv2.SIFT_create(700).detectAndCompute(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), None)
    return Features(np.float32([k.pt for k in keys]).reshape(-1, 2), descriptors)


def align(image: np.ndarray, found: Features, reference: Features, size: tuple[int, int],
          min_points: int = 14) -> tuple[np.ndarray, int] | None:
    """The image redrawn on the reference's [size], and how many points agree. None if unrelated."""
    if found.descriptors is None or reference.descriptors is None:
        return None
    if min(len(found.points), len(reference.points)) < min_points:
        return None
    pairs = cv2.BFMatcher().knnMatch(found.descriptors, reference.descriptors, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < 0.8 * p[1].distance]
    if len(good) < min_points:
        return None
    source = found.points[[m.queryIdx for m in good]]
    target = reference.points[[m.trainIdx for m in good]]
    matrix, mask = cv2.findHomography(source, target, cv2.RANSAC, 8)
    if matrix is None or int(mask.sum()) < min_points or not _sensible(matrix, image, size):
        return None
    # Agreement in one small spot, such as a shared logo or barcode, is not the same design.
    spread = cv2.contourArea(cv2.convexHull(target[mask.ravel() == 1]))
    if spread < 0.15 * size[0] * size[1]:
        return None
    return cv2.warpPerspective(image, matrix, size, borderMode=cv2.BORDER_REPLICATE), int(mask.sum())


def _sensible(matrix: np.ndarray, image: np.ndarray, size: tuple[int, int]) -> bool:
    """Rejects mirrored, folded or extreme fits, which come from chance matches."""
    h, w = image.shape[:2]
    corners = cv2.perspectiveTransform(np.float32([[[0, 0], [w, 0], [w, h], [0, h]]]), matrix)[0]
    if not cv2.isContourConvex(corners):
        return False
    area = cv2.contourArea(corners, oriented=True)
    return 0.4 < area / (size[0] * size[1]) < 2.5
