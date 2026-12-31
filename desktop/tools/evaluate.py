"""Measures accuracy and speed on a recorded or simulated belt.

  python -m tools.evaluate simulate            made-up packets, no camera needed
  python -m tools.evaluate video belt.mp4 --product "Ginger 100g" --data DIR
"""
from __future__ import annotations

import argparse
import itertools
import sys
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from scanner.detect import Belt, Detector
from scanner.identify.decide import Judge, Verdict
from scanner.identify.embed import DinoEmbedder
from scanner.identify.ocr import Reader
from scanner.identify.product import Product
from scanner.identify.teach import Pass, from_passes
from scanner.track import Tracker
from tools import synth

MODEL = Path(__file__).resolve().parent.parent / "models" / "dinov2-small.onnx"
FRAME = (1280, 720)
PX_PER_MM = 2.4  # a 1280 px wide view of about 53 cm of belt


def crumple(face: np.ndarray, rng: np.random.Generator, amount: float) -> np.ndarray:
    if not amount:
        return face
    h, w = face.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    smooth = lambda shape: cv2.resize(rng.normal(0, 1, shape).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)  # noqa: E731
    bent = cv2.remap(face, x + smooth((4, 6)) * amount * w, y + smooth((4, 6)) * amount * w, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return np.clip(bent * (1 + 0.12 * smooth((5, 7)))[..., None], 0, 255).astype(np.uint8)


def belt_frames(items, rng, fps=25, speed_mm=300, gap_mm=60, amount=0.004, blur_px=5):
    """Yields (time, frame) for [items] passing one after the other."""
    placed, start = [], 0.0
    for item in items:
        angle = float(rng.uniform(-25, 25) + (180 if rng.random() < 0.5 else 0))
        reach = item.size_mm[0] * PX_PER_MM
        placed.append((start - reach, crumple(synth.draw(item, 700), rng, amount), item.size_mm[0] * PX_PER_MM,
                       angle, FRAME[1] / 2 + rng.uniform(-60, 60)))
        start -= reach + gap_mm * PX_PER_MM
    step = speed_mm * PX_PER_MM / fps
    for n in range(int((FRAME[0] - start + 400) / step)):
        frame = synth.belt(FRAME, -n * step)
        for x, face, width, angle, y in placed:
            if -width < (at := x + n * step) < FRAME[0] + width:
                synth.paste(frame, face, (at, y), width, angle)
        yield n / fps, synth.camera_effects(frame, rng, blur_px, 1 + 0.12 * np.sin(n / 60))


def learn_belt(rng) -> Belt:
    return Belt.learn([synth.camera_effects(synth.belt(FRAME, -n * 29), rng, 5) for n in range(20)])


def run(frames, belt, on_item) -> float:
    """Returns the mean time per frame spent on finding and following items, in ms."""
    detector, tracker, spent, count = Detector(belt), Tracker(), 0.0, 0
    for now, frame in frames:
        begin = time.perf_counter()
        ready = tracker.update(frame, detector.find(frame), now)
        spent += time.perf_counter() - begin
        count += 1
        for item in ready:
            on_item(item)
    for item in tracker.flush():
        on_item(item)
    return 1000 * spent / max(count, 1)


def slow_pc() -> None:
    """Limits this process to four slow cores as a stand-in for a minimum PC."""
    import psutil

    cores = psutil.cpu_count()
    psutil.Process().cpu_affinity([12, 13, 14, 15] if cores >= 20 else list(range(min(4, cores))))
    cv2.setNumThreads(4)


def simulate(args) -> int:
    rng = np.random.default_rng(args.seed)
    judge = Judge(DinoEmbedder(MODEL), Reader())
    belt = learn_belt(rng)
    products: dict[str, Product] = {}
    taught = synth.ALL if not args.unknown else [synth.GINGER]
    for packet in taught:
        passes: list[Pass] = []
        run(belt_frames([packet] * 8, rng, amount=args.crumple), belt, lambda i: i.images and passes.append(Pass(i.images[0], i.size)))
        view, odd = from_passes(judge, passes)
        products[packet.name] = Product(packet.name, packet.name, [view])
        print(f"taught {packet.name}: {len(passes)} passes, {odd} odd, words", [(w.text, w.required) for w in view.words], flush=True)

    target = products[args.product]
    order = [synth.ALL[i] for i in rng.permutation(np.repeat(np.arange(len(synth.ALL)), args.passes))]
    truth, results, times = iter(order), [], []

    # The items are collected first, so drawing the simulation does not disturb the timing.
    items = []
    run(belt_frames(order, rng, amount=args.crumple), belt, items.append)
    if args.slow:
        slow_pc()

    def check(item) -> None:
        begin = time.perf_counter()
        decision = judge.judge(item.images, item.size, [target], list(products.values()))
        times.append(time.perf_counter() - begin)
        packet = next(truth, None)
        results.append((packet, decision))
        good = packet is not None and packet.name == target.name
        if (decision.verdict is Verdict.OK) != good:
            print("  mistake:", packet and packet.name, decision.verdict.value, decision.reason, decision.detail, flush=True)

    for item in items:
        check(item)
    find_ms = run(list(itertools.islice(belt_frames(order, rng, amount=args.crumple), 60)), belt, lambda i: None)
    table = Counter((p.name if p else "?", d.verdict.value) for p, d in results)
    print(f"\nexpected product: {target.name}; items sent {len(order)}, items judged {len(results)}")
    for (name, verdict), count in sorted(table.items()):
        print(f"  {name:15} {verdict:7} {count}")
    good = [d for p, d in results if p and p.name == target.name]
    bad = [d for p, d in results if p and p.name != target.name]
    missed = sum(d.verdict is Verdict.OK for d in bad)
    false = sum(d.verdict is not Verdict.OK for d in good)
    print(f"wrong items let through: {missed}/{len(bad)}   alerts for correct items: {false}/{len(good)}")
    print(f"find+track {find_ms:.0f} ms/frame   decide median {np.median(times)*1000:.0f} ms, max {max(times)*1000:.0f} ms")
    return 1 if missed or len(results) != len(order) else 0


def video(args) -> int:
    from scanner.store import Store

    store = Store(Path(args.data))
    products = store.products()
    target = next((p for p in products if p.name == args.product), None)
    belt = store.belt()
    if target is None or belt is None:
        print("The product or the empty belt is missing in this data folder", file=sys.stderr)
        return 2
    judge = Judge(DinoEmbedder(MODEL), Reader())
    capture = cv2.VideoCapture(args.path)
    fps = capture.get(cv2.CAP_PROP_FPS) or 25

    def frames():
        n = 0
        while (got := capture.read())[0]:
            yield n / fps, got[1]
            n += 1

    table: Counter = Counter()

    def check(item) -> None:
        decision = judge.judge(item.images, item.size, [target], products)
        table[decision.verdict.value] += 1
        print(f"item {item.id}: {decision.verdict.value} {decision.reason} {decision.detail}")

    run(frames(), belt, check)
    print(dict(table))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)
    one = commands.add_parser("simulate")
    one.add_argument("--product", default="Ginger 100g")
    one.add_argument("--passes", type=int, default=5)
    one.add_argument("--crumple", type=float, default=0.004)
    one.add_argument("--seed", type=int, default=1)
    one.add_argument("--unknown", action="store_true", help="teach only the expected product, as when a flavour was never registered")
    one.add_argument("--slow", action="store_true", help="use four slow cores only")
    one.set_defaults(go=simulate)
    two = commands.add_parser("video")
    two.add_argument("path")
    two.add_argument("--product", required=True)
    two.add_argument("--data", required=True)
    two.add_argument("--slow", action="store_true")
    two.set_defaults(go=video)
    args = parser.parse_args()
    if args.slow and args.go is video:
        slow_pc()
    return args.go(args)


if __name__ == "__main__":
    sys.exit(main())
