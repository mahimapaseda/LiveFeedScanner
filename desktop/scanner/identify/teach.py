"""Builds what we know about a product from belt passes or from uploaded photos."""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

from . import layout
from .align import align, features, to_width
from .decide import Judge
from .ocr import Line, clearly_other
from .product import View, Word

MIN_PASSES = 5
DEFAULT_FLOOR = 0.55


@dataclass
class Pass:
    image: np.ndarray
    size: tuple[float, float]


class TeachError(ValueError):
    """The message is a code the screen translates."""


def from_photo(judge: Judge, photo: np.ndarray) -> View:
    """One cropped, upright photo. Turned photos should be fixed by the person who uploads them."""
    if min(photo.shape[:2]) < 60:
        raise TeachError("photo_too_small")
    reference = to_width(photo)
    lines = judge.reader.read(reference)
    words = [Word(x.text, x.box, required=x.score > 0.9 and len(x.text) > 2) for x in lines]
    look = judge.embedder(reference)
    return View(uuid.uuid4().hex, reference, words, look[None], DEFAULT_FLOOR)


def from_passes(judge: Judge, passes: list[Pass]) -> tuple[View, int]:
    """Learns from several good items. Also returns how many passes did not look like the rest."""
    if len(passes) < MIN_PASSES:
        raise TeachError("too_few_passes")
    images = [to_width(p.image) for p in passes]
    reference = _upright(judge, images[_most_typical(images)])
    target, size = features(reference), (reference.shape[1], reference.shape[0])
    aligned, sizes = [], []
    for image, one in zip(images, passes):
        fit = align(image, features(image), target, size)
        if fit:
            aligned.append(fit[0])
            sizes.append(one.size)
    if len(aligned) < max(MIN_PASSES - 1, 0.6 * len(passes)):
        raise TeachError("passes_differ")

    looks = np.stack([judge.embedder(i) for i in aligned])
    likeness = looks @ looks.T
    np.fill_diagonal(likeness, -1)
    floor = float(np.clip(likeness.max(1).min() - 0.12, 0.4, 0.8))

    grids = np.stack([layout.cells(reference, i) for i in aligned])
    usual = np.median(grids, 0)
    limit = max(0.12, 1.35 * max(layout.difference(np.median(np.delete(grids, i, 0), 0), g) for i, g in enumerate(grids)))

    middle = np.median(sizes, 0)
    if np.abs(np.array(sizes) / middle - 1).max() > 0.12:
        raise TeachError("passes_differ")
    spread = float((np.std(sizes, 0) / middle).max())
    readings = [judge.reader.read(i) for i in aligned]
    if _mixed(readings):
        raise TeachError("passes_differ")
    words = _common_words(readings)
    view = View(uuid.uuid4().hex, reference, words, looks, floor, len(aligned),
                (float(middle[0]), float(middle[1])), spread, usual, float(limit))
    return view, len(passes) - len(aligned)


def _most_typical(images: list[np.ndarray]) -> int:
    """The picture that most others line up with, so one odd pass cannot become the reference."""
    known = [features(i) for i in images]
    votes = []
    for i, image in enumerate(images[:6]):
        size = (image.shape[1], image.shape[0])
        fits = [align(o, known[j], known[i], size) for j, o in enumerate(images) if j != i]
        votes.append((sum(f is not None for f in fits), sum(f[1] for f in fits if f)))
    return max(range(len(votes)), key=votes.__getitem__)


def _upright(judge: Judge, image: np.ndarray) -> np.ndarray:
    turned = cv2.rotate(image, cv2.ROTATE_180)
    readable = [sum(x.score * len(x.text) for x in judge.reader.read(i, 0.8)) for i in (image, turned)]
    return turned if readable[1] > readable[0] else image


def _common_words(readings: list[list[Line]]) -> list[Word]:
    """Lines read the same way on nearly every pass."""
    groups: dict[str, list[Line]] = defaultdict(list)
    for lines in readings:
        for line in {x.text: x for x in lines}.values():
            groups[line.text].append(line)
    words = []
    for text, lines in groups.items():
        share = len(lines) / len(readings)
        if share >= 0.6:
            box = tuple(float(v) for v in np.median([x.box for x in lines], 0))
            words.append(Word(text, box, required=share >= 0.75 and len(text) > 2))
    return sorted(words, key=lambda w: (w.box[1], w.box[0]))


def _mixed(readings: list[list[Line]]) -> bool:
    """True when the same place clearly shows different words, so two products were sent."""
    lines = [(i, x) for i, found in enumerate(readings) for x in found if x.score >= 0.88 and len(x.text) > 2]
    for _, line in lines:
        same, other = set(), set()
        for i, x in lines:
            middle = (x.box[1] + x.box[3]) / 2
            if line.box[1] < middle < line.box[3] and min(x.box[2], line.box[2]) > max(x.box[0], line.box[0]):
                (other if clearly_other(line.text, x.text) else same).add(i)
        if len(same) >= 2 and other - same:
            return True
    return False

