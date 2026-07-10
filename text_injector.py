"""Consumes transcribed text and injects it via SendInput.

A single consumer thread reading one shared queue guarantees utterances are
typed strictly in the order they were spoken -- there is no path for a
later-finishing utterance to jump ahead of an earlier one.
"""
from __future__ import annotations

import logging
import queue
import threading

import win32_input

logger = logging.getLogger(__name__)


class TextInjector:
    def __init__(self, text_queue: "queue.Queue[str]", typing_delay_ms: int = 0, trailing_space: bool = True):
        self._queue = text_queue
        self._typing_delay_ms = typing_delay_ms
        self._trailing_space = trailing_space
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, name="TextInjector", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._queue.put(None)  # unblock a pending queue.get()
        self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            text = self._queue.get()
            if text is None:
                continue
            if self._trailing_space and not text.endswith(" "):
                text += " "
            try:
                win32_input.inject_text(text, delay_ms=self._typing_delay_ms)
                logger.info("Injected: %r", text)
            except Exception:
                logger.exception("Failed to inject text: %r", text)
