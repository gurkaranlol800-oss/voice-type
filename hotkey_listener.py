"""Global hotkey listener via pynput.GlobalHotKeys.

The registered callback must stay trivial: pynput's low-level Windows keyboard
hook (SetWindowsHookEx under the hood) can be silently removed by Windows if
the hook procedure doesn't return quickly -- the process keeps running, but
the hotkey simply stops responding, with no error or crash anywhere. This bit
in practice: StateManager.toggle() calls every subscribed listener
synchronously, and one of them (in main.py) opens the PortAudio mic stream,
which its own docstring documents as ~100-200ms -- happening directly inside
the hook callback. So the actual toggle (and everything it triggers) is
dispatched to a short-lived background thread here, keeping this callback
itself near-instant no matter how long a listener takes.

Known limitation: this hook is non-elevated, so Windows' UIPI security
boundary will not deliver key events while an elevated (Run as Administrator)
window has focus. There is no code-level workaround for that short of running
this whole tool elevated, which was not the chosen tradeoff.
"""
from __future__ import annotations

import logging
import threading
import time

from pynput import keyboard

from state import StateManager

logger = logging.getLogger(__name__)

_DEBOUNCE_SECONDS = 0.3


class HotkeyListener:
    def __init__(self, hotkey: str, state_manager: StateManager):
        self._hotkey = hotkey
        self._state_manager = state_manager
        self._last_trigger = 0.0
        self._listener = keyboard.GlobalHotKeys({hotkey: self._on_trigger})

    def _on_trigger(self) -> None:
        now = time.monotonic()
        if now - self._last_trigger < _DEBOUNCE_SECONDS:
            return
        self._last_trigger = now
        threading.Thread(target=self._state_manager.toggle, daemon=True).start()

    def start(self) -> None:
        self._listener.start()
        logger.info("Hotkey listener started: %s", self._hotkey)

    def stop(self) -> None:
        self._listener.stop()
        logger.info("Hotkey listener stopped")
