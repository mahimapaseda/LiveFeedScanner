"""Writes a simulated belt video for trying the app without a camera:  python -m tools.make_video belt.mp4

It starts with an empty belt, then eight Ginger 100g packets (for teaching), then a mixture."""
import sys

import cv2
import numpy as np

from tools import evaluate, synth


def main(path: str) -> None:
    rng = np.random.default_rng(4)
    mixture = [synth.GINGER, synth.VANILLA, synth.GINGER, synth.GINGER_200, synth.GINGER, synth.CINNAMON, synth.SOAP, synth.GINGER]
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, evaluate.FRAME)
    for n in range(100):
        out.write(synth.camera_effects(synth.belt(evaluate.FRAME, -n * 29), rng, 5))
    for _, frame in evaluate.belt_frames([synth.GINGER] * 8 + mixture, rng, gap_mm=120):
        out.write(frame)
    out.release()


if __name__ == "__main__":
    main(sys.argv[1])
