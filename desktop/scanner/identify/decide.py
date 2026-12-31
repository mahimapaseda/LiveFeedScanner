"""Decides whether an item is the expected product.

An item passes only on positive proof: every required word was read on it (or, for a product
without words, its print matches what was taught). Anything unclear becomes UNSURE, never OK.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass

import cv2
import numpy as np

from . import layout
from .align import align, features, to_width
from .embed import Embedder
from .ocr import Line, Reader, clearly_other, contains
from .product import Product, View, Word


class Verdict(str, enum.Enum):
    OK = "ok"
    WRONG = "wrong"
    UNSURE = "unsure"


@dataclass
class Decision:
    verdict: Verdict
    reason: str  # a code the screen translates
    detail: str = ""
    product: Product | None = None


class Judge:
    SURE_TEXT = 0.85
    CLEAR_TEXT = 0.92
    SIZE_TOLERANCE = 0.07
    TOUCHING = 1.45

    def __init__(self, embedder: Embedder, reader: Reader):
        self.embedder = embedder
        self.reader = reader

    def judge(self, images: list[np.ndarray], size: tuple[float, float] | None,
              expected: list[Product], known: list[Product]) -> Decision:
        """[images] are pictures of one item, sharpest first. [known] helps to tell similar words apart."""
        expected = [p for p in expected if p.ready]
        if not expected:
            return Decision(Verdict.UNSURE, "no_product")
        if not images:
            return Decision(Verdict.UNSURE, "not_fully_seen")
        if size and self._touching(size, expected):
            return Decision(Verdict.UNSURE, "touching")
        words = frozenset(w.text for p in known for v in p.views for w in v.required)
        wrong: list[Decision] = []
        unsure: list[Decision] = []
        for image in images:
            decision, view = self._one(image, expected, words)
            if decision.verdict is Verdict.OK:
                return self._check_size(decision, view, size)
            (wrong if decision.verdict is Verdict.WRONG else unsure).append(decision)
            if len(wrong) == 2:
                break
        # One bad picture among several is not enough to call an item wrong.
        if len(wrong) == 2 or (wrong and len(images) == 1):
            return wrong[0]
        return (unsure or [Decision(Verdict.UNSURE, wrong[0].reason, wrong[0].detail)])[0]

    # One picture ---------------------------------------------------------------------------

    def _one(self, image: np.ndarray, expected: list[Product], words: frozenset[str]) -> tuple[Decision, View | None]:
        image = to_width(image)
        found = features(image)
        fits = []
        for product in expected:
            for view in product.views:
                if view.usable:
                    size = (view.reference.shape[1], view.reference.shape[0])
                    if fit := align(image, found, view.features, size):
                        fits.append((fit[1], product, view, fit[0]))
        fits.sort(key=lambda f: -f[0])

        doubts: list[Decision] = []
        unread = []
        for _, product, view, aligned in fits[:4]:
            decision = self._quick(aligned, product, view, words)
            if decision is None:
                unread.append((product, view, aligned))
            elif decision.verdict is Verdict.OK:
                return decision, view
            else:
                doubts.append(decision)
        for product, view, aligned in unread:  # slower, so only where the quick look was not enough
            decision = self._full(self.reader.read(aligned), product, view, words)
            if decision.verdict is Verdict.OK:
                return decision, view
            doubts.append(decision)
        if fits:
            wrong = [d for d in doubts if d.verdict is Verdict.WRONG]
            # With several products allowed, "wrong" must hold for every one of them.
            if wrong and len(wrong) == len(doubts):
                return wrong[0], fits[0][2]
            return next(d for d in doubts if d.verdict is Verdict.UNSURE), fits[0][2]
        return self._unaligned(image, expected, words)

    def _quick(self, aligned: np.ndarray, product: Product, view: View, words: frozenset[str]) -> Decision | None:
        """Reads only the places where the required words belong."""
        if not view.required:
            return self._print(aligned, product, view)
        clear = True
        for word in view.required:
            text, score = self.reader.read_at(aligned, word.box)
            if score >= 0.6 and contains(word.text, text, words):
                continue
            if score >= self.CLEAR_TEXT and clearly_other(word.text, text):
                return Decision(Verdict.WRONG, "other_word", f"{text} ≠ {word.text}", product)
            clear = False
        return Decision(Verdict.OK, "words", product=product) if clear else None

    def _full(self, lines: list[Line], product: Product, view: View, words: frozenset[str]) -> Decision:
        everything = [line.text for line in lines]
        missing = [w for w in view.required if not any(contains(w.text, t, words) for t in everything)]
        if not missing:
            return Decision(Verdict.OK, "words", product=product)
        for word in missing:
            instead = self._at(lines, word)
            if instead and instead.score >= self.SURE_TEXT:
                return Decision(Verdict.WRONG, "other_word", f"{instead.text} ≠ {word.text}", product)
        return Decision(Verdict.UNSURE, "word_not_read", missing[0].text, product)

    @staticmethod
    def _at(lines: list[Line], word: Word) -> Line | None:
        """The line lying where [word] should be."""
        def overlap(line: Line) -> float:
            shared = min(line.box[3], word.box[3]) - max(line.box[1], word.box[1])
            across = min(line.box[2], word.box[2]) - max(line.box[0], word.box[0])
            return shared / max(1e-6, word.box[3] - word.box[1]) if across > 0 else 0.0
        best = max(lines, key=overlap, default=None)
        return best if best and overlap(best) > 0.5 else None

    def _print(self, aligned: np.ndarray, product: Product, view: View) -> Decision:
        gap = layout.difference(view.usual_cells, layout.cells(view.reference, aligned))
        if gap <= view.cell_limit:
            return Decision(Verdict.OK, "print", product=product)
        if gap > 1.8 * view.cell_limit:
            return Decision(Verdict.WRONG, "other_print", product=product)
        return Decision(Verdict.UNSURE, "print_unclear", product=product)

    def _unaligned(self, image: np.ndarray, expected: list[Product], words: frozenset[str]) -> tuple[Decision, View | None]:
        """Nothing lined up: either another design, or a picture too poor to use."""
        views = [(p, v) for p in expected for v in p.views if v.usable]
        ways = []
        for picture in (image, cv2.rotate(image, cv2.ROTATE_180)):
            look = self.embedder(picture)
            ways.append((max(float((v.looks @ look).max()) - v.look_floor for _, v in views), picture))
        ways.sort(key=lambda w: -w[0])
        if ways[0][0] < 0:
            return Decision(Verdict.WRONG, "other_look"), None
        clear: list[Line] = []
        for _, picture in ways:
            lines = self.reader.read(picture)
            for product, view in views:
                if view.required and all(any(contains(w.text, x.text, words) for x in lines) for w in view.required):
                    return Decision(Verdict.OK, "words", product=product), view
            clear = [x for x in lines if x.score >= self.CLEAR_TEXT and len(x.text) > 3]
            if len(clear) >= 2:
                break
        wanted = [w.text for _, v in views for w in v.required]
        if wanted and len(clear) >= 2 and all(clearly_other(w, x.text) for w in wanted for x in clear):
            return Decision(Verdict.WRONG, "other_word", ", ".join(x.text for x in clear[:2])), None
        return Decision(Verdict.UNSURE, "unclear"), None

    # Size ----------------------------------------------------------------------------------

    def _touching(self, size: tuple[float, float], expected: list[Product]) -> bool:
        known = [v.size for p in expected for v in p.views if v.size]
        return bool(known) and all(size[0] * size[1] > self.TOUCHING * s[0] * s[1] for s in known)

    def _check_size(self, decision: Decision, view: View, size: tuple[float, float] | None) -> Decision:
        if not size or not view.size:
            return decision
        allowed = max(self.SIZE_TOLERANCE, 4 * view.size_spread)
        off = max(abs(a / b - 1) for a, b in zip(size, view.size))
        if off <= allowed:
            return decision
        verdict = Verdict.WRONG if off > 1.5 * allowed else Verdict.UNSURE
        found, usual = (f"{round(s[0])}x{round(s[1])}" for s in (size, view.size))
        return Decision(verdict, "other_size", f"{found} ≠ {usual}", decision.product)
