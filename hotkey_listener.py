"""Global hotkey via the Win32 RegisterHotKey API.

Why not pynput (what this replaces): pynput's GlobalHotKeys installs a
WH_KEYBOARD_LL low-level keyboard hook. Windows invokes such a hook for EVERY
keystroke system-wide, and silently removes it under a range of conditions --
the process keeps running fine, but the hotkey just goes dead with no error,
no crash, nothing in any log. This was observed repeatedly here: the hook died
within minutes even after the hook callback was made trivial (dispatched to a
thread), so "make the callback fast" was not a sufficient fix.

RegisterHotKey is a categorically different mechanism: Windows itself watches
for the key combination and posts a WM_HOTKEY message to this thread's message
queue only when it matches. There is no per-keystroke callback to time out and
no hook to be silently unhooked -- once registered, it stays registered for the
life of the thread. This is the API Windows provides specifically for global
hotkeys.

It requires a message loop on the thread that called RegisterHotKey, so this
runs its own dedicated thread with a GetMessage pump.

Known limitation (unchanged from before): this runs non-elevated, so Windows'
UIPI boundary won't deliver the hotkey while an elevated (Run as Administrator)
window has focus.
"""
from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes

from state import StateManager

logger = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # don't refire while the combo is held down

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

_HOTKEY_ID = 1
_DEBOUNCE_SECONDS = 0.3

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_user32.RegisterHotKey.restype = wintypes.BOOL
_user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.UnregisterHotKey.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.GetMessageW.restype = ctypes.c_int
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_user32.PostThreadMessageW.restype = wintypes.BOOL

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD

_MODIFIER_TOKENS = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "cmd": MOD_WIN, "win": MOD_WIN, "super": MOD_WIN,
}

_NAMED_KEYS = {
    "space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09,
    "esc": 0x1B, "escape": 0x1B, "backspace": 0x08, "delete": 0x2E,
    **{f"f{i}": 0x70 + (i - 1) for i in range(1, 13)},
}


def _parse_hotkey(spec: str) -> tuple[int, int]:
    """Parse a spec like '<ctrl>+<alt>+<space>' (also accepts 'ctrl+alt+space')
    into (modifier_flags, virtual_key_code) for RegisterHotKey.

    Kept compatible with the existing pynput-style config format so users don't
    have to change config.yaml.
    """
    mods = 0
    vk = None
    for raw in spec.split("+"):
        token = raw.strip().strip("<>").lower()
        if not token:
            continue
        if token in _MODIFIER_TOKENS:
            mods |= _MODIFIER_TOKENS[token]
        elif token in _NAMED_KEYS:
            vk = _NAMED_KEYS[token]
        elif len(token) == 1:
            vk = ord(token.upper())
        else:
            raise ValueError(f"Unrecognized hotkey token {raw!r} in {spec!r}")
    if vk is None:
        raise ValueError(f"No non-modifier key found in hotkey {spec!r}")
    return mods, vk


class HotkeyListener:
    def __init__(self, hotkey: str, state_manager: StateManager):
        self._hotkey = hotkey
        self._state_manager = state_manager
        self._mods, self._vk = _parse_hotkey(hotkey)
        self._thread = threading.Thread(target=self._run, name="HotkeyListener", daemon=True)
        self._thread_id: int | None = None
        self._last_trigger = 0.0
        self._stopping = False
        self._ready = threading.Event()

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(timeout=5)

    def stop(self) -> None:
        self._stopping = True
        if self._thread_id is not None:
            # Break the GetMessage loop so UnregisterHotKey runs and the thread exits.
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join(timeout=3)

    def _run(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()
        # Outer loop: self-heal. RegisterHotKey does not silently die the way a
        # low-level hook does, but if the message pump ever exits unexpectedly
        # (a GetMessage error, say) we re-register and carry on rather than
        # leaving the hotkey dead. Only a real stop() breaks out of this loop.
        first_attempt = True
        while not self._stopping:
            mods = self._mods | MOD_NOREPEAT
            if not _user32.RegisterHotKey(None, _HOTKEY_ID, mods, self._vk):
                err = ctypes.get_last_error()
                logger.error("RegisterHotKey failed for %s (GetLastError=%d) -- another app "
                             "may already own this combination. Retrying in 5s.",
                             self._hotkey, err)
                self._ready.set()
                if self._stopping:
                    break
                time.sleep(5)
                continue

            if first_attempt:
                logger.info("Hotkey listener started (RegisterHotKey): %s", self._hotkey)
                first_attempt = False
            else:
                logger.warning("Hotkey re-registered after an unexpected message-loop exit.")
            self._ready.set()

            self._pump_messages()
            _user32.UnregisterHotKey(None, _HOTKEY_ID)
            if not self._stopping:
                time.sleep(1)  # brief backoff before re-registering

        logger.info("Hotkey listener stopped")

    def _pump_messages(self) -> None:
        msg = wintypes.MSG()
        while not self._stopping:
            ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret in (0, -1):  # WM_QUIT (0) or error (-1)
                break
            if msg.message == WM_HOTKEY:
                now = time.monotonic()
                if now - self._last_trigger < _DEBOUNCE_SECONDS:
                    continue
                self._last_trigger = now
                # Dispatch off this message-pump thread: a listener opens the
                # mic stream (~100-200ms), which must not stall message handling.
                threading.Thread(target=self._state_manager.toggle, daemon=True).start()
