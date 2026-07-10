"""A tiny thread-safe holder for the current microphone level.

The audio callback (PortAudio thread) writes the latest RMS level; the overlay
(its own tkinter thread) reads it each animation tick. A single float behind a
lock is plenty -- there's exactly one writer and one reader, and a stale-by-
one-frame read is fine for a visual meter.
"""
from __future__ import annotations

import threading


class LevelMeter:
    def __init__(self):
        self._lock = threading.Lock()
        self._level = 0.0

    def set(self, level: float) -> None:
        with self._lock:
            self._level = level

    def get(self) -> float:
        with self._lock:
            return self._level

    def reset(self) -> None:
        self.set(0.0)
