"""Sounds. Add a tower light or relay by writing another Output and passing it to Alerts."""
from __future__ import annotations

import io
import logging
import sys
import wave
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)


class Output(Protocol):
    def signal(self, kind: str) -> None:
        """[kind] is 'wrong', 'unsure', 'fault' (keeps going until 'quiet') or 'quiet'."""


def tone(*parts: tuple[float, float]) -> bytes:
    """A WAV from (frequency, seconds) parts; frequency 0 is silence."""
    rate, sound = 44100, []
    for frequency, seconds in parts:
        t = np.arange(int(rate * seconds)) / rate
        edge = np.minimum(1, np.minimum(t, seconds - t) / 0.005)  # avoids clicks
        sound.append(np.sin(2 * np.pi * frequency * t) * edge * 0.9)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((np.concatenate(sound) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


SOUNDS = {
    "wrong": tone((1800, 0.18), (0, 0.06), (1800, 0.18), (0, 0.06), (1800, 0.3)),
    "unsure": tone((900, 0.25), (0, 0.08), (700, 0.3)),
    "fault": tone((1200, 0.35), (600, 0.35), (0, 0.8)),
}


class Speaker:
    def __init__(self):
        from pathlib import Path
        from tempfile import mkdtemp

        # Windows cannot play from memory in the background, so the sounds are kept as files.
        folder = Path(mkdtemp(prefix="livefeed-sounds-"))
        self._files = {}
        for name, data in SOUNDS.items():
            path = folder / f"{name}.wav"
            path.write_bytes(data)
            self._files[name] = str(path)

    def signal(self, kind: str) -> None:
        if sys.platform != "win32":
            return
        import winsound

        if kind == "quiet":
            winsound.PlaySound(None, 0)
            return
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        winsound.PlaySound(self._files[kind], flags | (winsound.SND_LOOP if kind == "fault" else 0))


class Alerts:
    def __init__(self, outputs: list[Output]):
        self.outputs = outputs
        self.sound = True
        self.failed = False
        self._fault = False

    def item(self, verdict: str) -> None:
        # A running fault alarm must not be cut short by an item sound.
        if verdict in ("wrong", "unsure") and not self._fault:
            self._send(verdict)

    def fault(self, active: bool) -> None:
        if active != self._fault:
            self._fault = active
            self._send("fault" if active else "quiet")

    def set_sound(self, on: bool) -> None:
        if on == self.sound:
            return
        if not on:
            self._send("quiet")
        self.sound = on
        if on and self._fault:
            self._send("fault")

    def test(self) -> bool:
        self._send("wrong")
        return not self.failed

    def _send(self, kind: str) -> None:
        if not self.sound and kind != "quiet":
            return
        self.failed = False
        for output in self.outputs:
            try:
                output.signal(kind)
            except Exception:
                self.failed = True
                log.exception("Alert output failed")
