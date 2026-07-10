"""Thread-safe application state (IDLE / LISTENING) with change notifications.

Both the tray icon and the audio capture stage subscribe to state changes:
the tray icon to update its color, audio capture to open/close the mic stream.
"""
from __future__ import annotations

import enum
import logging
import threading
from typing import Callable, List

logger = logging.getLogger(__name__)


class AppState(enum.Enum):
    IDLE = "idle"
    LISTENING = "listening"


class StateManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._state = AppState.IDLE
        self._listeners: List[Callable[[AppState], None]] = []

    @property
    def state(self) -> AppState:
        with self._lock:
            return self._state

    def subscribe(self, callback: Callable[[AppState], None]) -> None:
        self._listeners.append(callback)

    def toggle(self) -> AppState:
        with self._lock:
            self._state = AppState.LISTENING if self._state is AppState.IDLE else AppState.IDLE
            new_state = self._state
        logger.info("State toggled -> %s", new_state.value)
        for callback in self._listeners:
            try:
                callback(new_state)
            except Exception:
                logger.exception("State listener raised an exception")
        return new_state
