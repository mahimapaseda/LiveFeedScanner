"""Overall look of an item as a vector (DINOv2 small, on the CPU)."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

import cv2
import numpy as np
import onnxruntime as ort

MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)


class Embedder(Protocol):
    """Replace this to use another model or a GPU. Products must then be taught again."""

    name: str

    def __call__(self, image: np.ndarray) -> np.ndarray: ...


class DinoEmbedder:
    name = "dinov2-small-224"

    def __init__(self, model: Path, threads: int = 4):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        # Idle threads must not spin: on a 4-core PC they would starve the camera.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self._session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])

    def __call__(self, image: np.ndarray) -> np.ndarray:
        small = cv2.resize(image, (224, 224), interpolation=cv2.INTER_AREA)
        pixels = (small[..., ::-1] / 255.0).astype(np.float32)
        batch = ((pixels - MEAN) / STD).transpose(2, 0, 1)[None]
        vector = self._session.run(None, {"pixel_values": batch})[0][0, 0]
        return vector / np.linalg.norm(vector)
