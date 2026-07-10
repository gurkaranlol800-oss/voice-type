"""Win32 SendInput wrapper using KEYEVENTF_UNICODE to inject arbitrary text.

Sends raw UTF-16 code units directly via SendInput, bypassing keyboard-layout
and virtual-key-code mapping entirely. This matters because Whisper output
routinely includes punctuation (curly quotes, em-dashes, etc.) that a
VK-code-based typer would mis-map or fail to send on non-US layouts.

Known limitation: characters outside the Basic Multilingual Plane (emoji, for
instance) need a surrogate-pair-aware two-event send that this module doesn't
implement, since an English Whisper transcript realistically never emits them.
"""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

logger = logging.getLogger(__name__)

INPUT_KEYBOARD = 1
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
_ULONG_PTR = ctypes.c_size_t


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _INPUTUnion(ctypes.Union):
    # MOUSEINPUT must be included even though we only send keyboard events:
    # it is the largest union variant, so leaving it out makes sizeof(_INPUT)
    # too small (32 instead of 40 on x64). SendInput rejects the call and
    # returns 0 (injecting nothing) unless cbSize == sizeof(INPUT) exactly.
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUnion)]


# use_last_error=True so we can read GetLastError() after a failed SendInput.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT

# Fail loudly at import if the struct size is ever wrong again on some platform.
assert ctypes.sizeof(_INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28), (
    f"unexpected sizeof(INPUT)={ctypes.sizeof(_INPUT)}"
)


def _make_char_event(code_unit: int, key_up: bool) -> _INPUT:
    flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if key_up else 0)
    ki = _KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=flags, time=0, dwExtraInfo=0)
    return _INPUT(type=INPUT_KEYBOARD, union=_INPUTUnion(ki=ki))


def _send_events(events: list) -> None:
    """Inject a list of INPUT events in one atomic SendInput call.

    Sending the whole batch in a single call (rather than one SendInput per
    character) is both faster and more reliable: it guarantees the events land
    in the target's input queue in order without interleaving, which avoids the
    character corruption seen when firing many rapid separate calls with no
    delay (e.g. "123" arriving as "333").
    """
    if not events:
        return
    count = len(events)
    array = (_INPUT * count)(*events)
    sent = _user32.SendInput(count, array, ctypes.sizeof(_INPUT))
    if sent != count:
        err = ctypes.get_last_error()
        logger.warning("SendInput sent %d/%d events (GetLastError=%d: %s)",
                       sent, count, err, ctypes.FormatError(err).strip())


def inject_text(text: str, delay_ms: int = 0) -> None:
    """Type `text` into whatever window currently has OS focus.

    With delay_ms == 0 the whole string is injected as one atomic batch. With
    a positive delay_ms, characters are paced one at a time -- an escape hatch
    for apps that still drop input from a fast batch (some Electron apps).
    """
    chars = [c for c in text if ord(c) <= 0xFFFF]
    dropped = len(text) - len(chars)
    if dropped:
        logger.warning("Skipped %d non-BMP character(s) (unsupported).", dropped)

    if delay_ms <= 0:
        events = []
        for char in chars:
            events.append(_make_char_event(ord(char), key_up=False))
            events.append(_make_char_event(ord(char), key_up=True))
        _send_events(events)
        return

    for char in chars:
        _send_events([
            _make_char_event(ord(char), key_up=False),
            _make_char_event(ord(char), key_up=True),
        ])
        time.sleep(delay_ms / 1000.0)
