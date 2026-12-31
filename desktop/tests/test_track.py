import numpy as np

from scanner.detect import Belt, Detector
from scanner.track import Tracker
from tools import evaluate, synth


def follow(items, seed=1, **options):
    rng = np.random.default_rng(seed)
    found = []
    evaluate.run(evaluate.belt_frames(items, rng, **options), evaluate.learn_belt(rng), found.append)
    return found


def test_each_item_is_reported_once_with_pictures_and_size():
    found = follow([synth.GINGER, synth.SOAP, synth.GINGER_200])
    assert len(found) == 3 and len({i.id for i in found}) == 3
    for item, packet in zip(found, [synth.GINGER, synth.SOAP, synth.GINGER_200]):
        assert 1 <= len(item.images) <= 3
        assert abs(item.size[0] / (packet.size_mm[0] * evaluate.PX_PER_MM) - 1) < 0.05


def test_empty_belt_gives_nothing():
    assert follow([]) == []


def test_a_stopped_belt_does_not_repeat_the_item():
    rng = np.random.default_rng(1)
    belt = evaluate.learn_belt(rng)
    frame = synth.belt(evaluate.FRAME).copy()
    synth.paste(frame, synth.draw(synth.GINGER, 700), (640, 360), 360, 10)
    detector, tracker = Detector(belt), Tracker()
    ready = [i for n in range(100) for i in tracker.update(frame, detector.find(frame), n / 25)]
    assert len(ready) == 1


def test_moved_camera_is_noticed_and_reports_no_items():
    rng = np.random.default_rng(1)
    detector = Detector(evaluate.learn_belt(rng))
    other = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
    other[:, ::2] = 255
    assert detector.find(other) == [] and detector.covered
    assert detector.find(other[:360, :640]) == [] and detector.covered


def test_belt_survives_slow_light_change():
    rng = np.random.default_rng(1)
    detector = Detector(evaluate.learn_belt(rng))
    for n in range(60):
        frame = synth.camera_effects(synth.belt(evaluate.FRAME, -n * 20), rng, 5, 1 + n * 0.005)
        assert detector.find(frame) == []


def test_learning_needs_no_fixed_size():
    belt = Belt.learn([np.full((480, 854, 3), 60 + n % 3, np.uint8) for n in range(5)])
    assert belt.frame_size == (854, 480)
