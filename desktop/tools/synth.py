"""Draws made-up packets and a moving belt, so the pipeline can be tested without real products.

The packets are deliberately hard: same design, and only the flavour name, a thin colour band or
the pack size changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT = Path("C:/Windows/Fonts/arialbd.ttf")


@dataclass(frozen=True)
class Packet:
    name: str
    flavour: str
    weight: str
    band: tuple[int, int, int]
    base: tuple[int, int, int] = (150, 25, 35)
    brand: str = "LANKA GOLD"
    size_mm: tuple[int, int] = (150, 100)


GINGER = Packet("Ginger 100g", "GINGER", "100g", (230, 170, 40))
VANILLA = Packet("Vanilla 100g", "VANILLA", "100g", (230, 170, 40))  # only the text differs
CINNAMON = Packet("Cinnamon 100g", "CINNAMON", "100g", (205, 110, 40))  # text and a close colour
GINGER_200 = Packet("Ginger 200g", "GINGER", "200g", (230, 170, 40), size_mm=(180, 120))
SOAP = Packet("Soap", "HERBAL", "75g", (240, 240, 240), (20, 110, 80), "SUWA SOAP", (110, 75))
ALL = [GINGER, VANILLA, CINNAMON, GINGER_200, SOAP]


def draw(packet: Packet, width: int = 900) -> np.ndarray:
    """The flat packet face as a BGR image."""
    height = round(width * packet.size_mm[1] / packet.size_mm[0])
    image = Image.new("RGB", (width, height), packet.base)
    pen = ImageDraw.Draw(image)

    def text(value: str, y: float, size: float, fill, x: float = 0.5):
        font = ImageFont.truetype(str(FONT), round(height * size))
        pen.text((width * x, height * y), value, fill=fill, font=font, anchor="mm")

    pen.ellipse([width * 0.36, -height * 0.32, width * 0.64, height * 0.12], fill=(245, 235, 210))
    text(packet.brand, 0.30, 0.17, (250, 240, 215))
    text("PREMIUM CEYLON", 0.45, 0.07, (240, 220, 180))
    pen.rectangle([0, height * 0.55, width, height * 0.78], fill=packet.band)
    text(packet.flavour, 0.665, 0.15, (60, 20, 15))
    text(packet.weight, 0.89, 0.10, (250, 240, 215), 0.86)
    text("NET WT", 0.89, 0.06, (250, 240, 215), 0.70)
    for i in range(24):
        if (i * 7) % 5 < 3:
            pen.rectangle([width * (0.05 + i * 0.008), height * 0.83, width * (0.054 + i * 0.008), height * 0.95], fill=(255, 255, 255))
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


@lru_cache(maxsize=4)
def _belt_sheet(height: int) -> np.ndarray:
    texture = np.random.default_rng(7).normal(0, 1, (height, 512)).astype(np.float32)
    texture = cv2.GaussianBlur(texture, (0, 0), 3) * 12
    shade = 62 + texture + np.linspace(-6, 6, height, dtype=np.float32)[:, None]
    return np.clip(np.stack([shade * 1.03, shade, shade * 0.98], -1), 0, 255).astype(np.uint8)


def belt(size: tuple[int, int], offset: float = 0.0) -> np.ndarray:
    """Dark rubber with a faint texture that moves with the belt."""
    width, height = size
    return _belt_sheet(height)[:, (np.arange(width) - int(offset)) % 512]


def paste(frame: np.ndarray, face: np.ndarray, center: tuple[float, float], width_px: float, angle: float) -> None:
    """Puts a packet on the frame in place, turned by [angle] degrees."""
    h, w = face.shape[:2]
    if width_px < w / 2:
        small = max(1, round(width_px * 1.5))
        face = cv2.resize(face, (small, round(small * h / w)), interpolation=cv2.INTER_AREA)
        h, w = face.shape[:2]
    # Only the square around the packet is touched, which keeps long simulations fast.
    reach = int(np.hypot(w, h) * width_px / w / 2) + 3
    x0, y0 = max(0, int(center[0]) - reach), max(0, int(center[1]) - reach)
    x1, y1 = min(frame.shape[1], int(center[0]) + reach), min(frame.shape[0], int(center[1]) + reach)
    if x1 <= x0 or y1 <= y0:
        return
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, width_px / w)
    matrix[:, 2] += np.array(center) - (w / 2, h / 2) - (x0, y0)
    size = (x1 - x0, y1 - y0)
    layer = cv2.warpAffine(face, matrix, size, flags=cv2.INTER_AREA)
    mask = cv2.warpAffine(np.full((h, w), 255, np.uint8), matrix, size)[..., None].astype(np.float32) / 255
    frame[y0:y1, x0:x1] = (frame[y0:y1, x0:x1] * (1 - mask) + layer * mask).astype(np.uint8)


@lru_cache(maxsize=2)
def _noise(shape: tuple[int, ...]) -> np.ndarray:
    return np.random.default_rng(11).normal(0, 3, (shape[0] + 64, *shape[1:])).astype(np.float32)


def camera_effects(frame: np.ndarray, rng: np.random.Generator, blur_px: int = 3, light: float = 1.0) -> np.ndarray:
    """Motion blur along the belt, light changes, sensor noise and JPEG-like compression."""
    if blur_px > 1:
        frame = cv2.blur(frame, (blur_px, 1))
    start = int(rng.integers(64))
    frame = frame.astype(np.float32) * np.float32(light) + _noise(frame.shape)[start:start + frame.shape[0]]
    frame = np.clip(frame, 0, 255).astype(np.uint8)
    return cv2.imdecode(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1], 1)
