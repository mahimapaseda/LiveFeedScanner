import numpy as np
import pytest

from scanner.identify.decide import Judge
from scanner.identify.embed import DinoEmbedder
from scanner.identify.ocr import Reader
from tools import evaluate, synth


@pytest.fixture(scope="session")
def judge() -> Judge:
    """The real models, so the tests cover what is shipped."""
    return Judge(DinoEmbedder(evaluate.MODEL), Reader())


@pytest.fixture(scope="session")
def shoot():
    """Pictures of a packet the way the tracker cuts them out."""
    def take(packet, seed=0, upside_down=False, width=360, blur=3):
        rng = np.random.default_rng(seed)
        frame = synth.belt((700, 500)).copy()
        width = width * packet.size_mm[0] / 150
        face = evaluate.crumple(synth.draw(packet, 700), rng, 0.003)
        synth.paste(frame, face, (350, 250), width, float(rng.uniform(-2, 2)) + (180 if upside_down else 0))
        frame = synth.camera_effects(frame, rng, blur, float(rng.uniform(0.9, 1.1)))
        w, h = int(width * 1.06), int(width * packet.size_mm[1] / packet.size_mm[0] * 1.06)
        return frame[250 - h // 2:250 + h // 2, 350 - w // 2:350 + w // 2]
    return take
