"""Reads label text and compares it with the words a product must show."""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass

import numpy as np

Box = tuple[float, float, float, float]  # left, top, right, bottom as fractions of the image


@dataclass(frozen=True)
class Line:
    text: str  # normalised
    score: float
    box: Box


def normalise(text: str) -> str:
    """Upper case letters and digits only; '1.5 L' becomes '1.5L' and '1O0g' becomes '100G'."""
    text = unicodedata.normalize("NFKC", text).upper().replace(",", ".")
    text = "".join(c for c in text if c.isalnum() or c == "." or unicodedata.category(c).startswith("M"))
    text = re.sub(r"(?<!\d)\.|\.(?!\d)", "", text)
    return re.sub(r"(?<=\d)O|O(?=\d)", "0", text)


def distance(a: str, b: str, limit: int) -> int:
    """How many letters must change to find [a] somewhere inside [b]; at most limit + 1."""
    previous = [0] * (len(b) + 1)
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(previous[j - 1] + (x != y), previous[j] + 1, row[j - 1] + 1))
        previous = row
    return min(min(previous), limit + 1)


def contains(word: str, text: str, others: frozenset[str] = frozenset()) -> bool:
    """Whether [text] shows [word]. A reading that fits one of [others] better does not count."""
    if not word or not text:
        return False
    # 100G must not be found in 1100G or 200G, so numbers have to be exact.
    for number in re.findall(r"\d[\d.]*[A-Z]?", word):
        end = "" if number[-1].isalpha() else r"(?![\d.])"
        if not re.search(r"(?<![\d.])" + re.escape(number) + end, text):
            return False
    allowed = len(word) // 6
    found = distance(word, text, allowed)
    if found > allowed:
        return False
    return found == 0 or all(distance(other, text, found) > found for other in others if other != word)


def clearly_other(word: str, text: str) -> bool:
    """Whether a clear reading of [text] rules out [word], rather than being a poor reading of it."""
    if len(text) < 2:
        return False
    numbers = re.findall(r"\d[\d.]*", word)
    if numbers and set(re.findall(r"\d[\d.]*", text)).isdisjoint(numbers) and re.search(r"\d", text):
        return True
    limit = len(word)
    return min(distance(word, text, limit), distance(text, word, limit)) > 0.34 * min(len(word), len(text))


class Reader:
    def __init__(self, threads: int = 4):
        from rapidocr import RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        self._engine = RapidOCR(params={
            "Global.log_level": "error",
            "EngineConfig.onnxruntime.intra_op_num_threads": threads,
        })

    def read(self, image: np.ndarray, min_score: float = 0.6) -> list[Line]:
        """All text. Slow (about half a second on a small PC)."""
        result = self._engine(image, use_det=True, use_cls=False, use_rec=True)
        if result.boxes is None or result.txts is None:
            return []
        height, width = image.shape[:2]
        lines = []
        for corners, text, score in zip(result.boxes, result.txts, result.scores):
            text = normalise(text)
            if text and score >= min_score:
                (x0, y0), (x1, y1) = np.min(corners, 0), np.max(corners, 0)
                lines.append(Line(text, float(score), (float(x0 / width), float(y0 / height), float(x1 / width), float(y1 / height))))
        return lines

    def read_at(self, image: np.ndarray, box: Box) -> tuple[str, float]:
        """The text in one known place. Fast (about 10 ms)."""
        height, width = image.shape[:2]
        pad = 0.18 * (box[3] - box[1]) * height
        x0, x1 = max(0, int(box[0] * width - 2 * pad)), min(width, int(box[2] * width + 2 * pad))
        y0, y1 = max(0, int(box[1] * height - pad)), min(height, int(box[3] * height + pad))
        if x1 - x0 < 8 or y1 - y0 < 8:
            return "", 0.0
        result = self._engine(image[y0:y1, x0:x1], use_det=False, use_cls=False, use_rec=True)
        if not result.txts:
            return "", 0.0
        return normalise(result.txts[0]), float(result.scores[0])
