"""Floating waveform "pill" overlay, shown while listening.

A dark rounded pill at the bottom-center of the primary screen with animated
bars that react to the live microphone level -- flat/gentle when silent, tall
when you speak.

Threading contract: this owns its own tkinter root and mainloop, both created
and run entirely inside its dedicated thread. NOTHING outside that thread ever
touches a tkinter object. Other threads communicate only by putting strings
("show" / "hide" / "quit") on a queue.Queue, which is drained inside the
overlay's own periodic after() tick. Audio level is read (not pushed) from a
shared LevelMeter each tick. This avoids all cross-thread tkinter calls, which
Tcl does not support.

Focus behavior (critical): the whole point of the app is typing into some
OTHER window, so this overlay must never take focus or intercept mouse clicks.
After the window is created we set the Win32 extended styles WS_EX_NOACTIVATE
(never activate/focus), WS_EX_TOOLWINDOW (stay out of the taskbar and
Alt-Tab), and WS_EX_TRANSPARENT (clicks pass straight through to whatever is
underneath). Without these, showing a topmost window could steal focus from
the app being dictated into and break keystroke injection.
"""
from __future__ import annotations

import ctypes
import logging
import math
import queue
import random
import threading
from ctypes import wintypes
from typing import Optional

from level_meter import LevelMeter

logger = logging.getLogger(__name__)

# Win32 extended-window-style constants.
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_NOACTIVATE = 0x08000000
_WS_EX_TRANSPARENT = 0x00000020

_TRANSPARENT_KEY = "#ff00ff"   # magenta; nothing drawn uses it, so it renders as fully transparent
_PILL_COLOR = "#1c1c1e"
_BAR_COLOR = "#f2f2f7"

_FPS_INTERVAL_MS = 33          # ~30fps; light on CPU, smooth enough
_LEVEL_GAIN = 12.0             # maps small speech RMS values up toward a full-height bar
_INPUT_SMOOTHING = 0.5         # 0..1; higher = snappier, lower = smoother


def _apply_no_focus_styles(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    get_long.restype = ctypes.c_longlong
    get_long.argtypes = [wintypes.HWND, ctypes.c_int]
    set_long.restype = ctypes.c_longlong
    set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_longlong]

    current = get_long(hwnd, _GWL_EXSTYLE)
    set_long(hwnd, _GWL_EXSTYLE, current | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE | _WS_EX_TRANSPARENT)


class WaveformOverlay:
    def __init__(self, level_meter: LevelMeter, width: int = 220, height: int = 64,
                 margin_bottom: int = 80, bar_count: int = 24):
        self._level_meter = level_meter
        self._width = width
        self._height = height
        self._margin_bottom = margin_bottom
        self._bar_count = max(4, bar_count)
        self._commands: "queue.Queue[str]" = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="Overlay", daemon=True)

        self._root = None            # tkinter.Tk, created in the overlay thread
        self._canvas = None
        self._visible = False
        self._levels = [0.0] * self._bar_count   # rolling history, newest on the right
        self._smoothed_input = 0.0
        self._idle_phase = 0.0

    # --- public API (callable from any thread; just enqueues) ---

    def start(self) -> None:
        self._thread.start()

    def show(self) -> None:
        self._commands.put("show")

    def hide(self) -> None:
        self._commands.put("hide")

    def stop(self) -> None:
        self._commands.put("quit")
        self._thread.join(timeout=2)

    # --- everything below runs only in the overlay thread ---

    def _run(self) -> None:
        try:
            import tkinter as tk
        except Exception:
            logger.exception("tkinter unavailable; waveform overlay disabled.")
            return

        try:
            self._root = tk.Tk()
            self._root.overrideredirect(True)
            self._root.attributes("-topmost", True)
            self._root.configure(bg=_TRANSPARENT_KEY)
            try:
                self._root.attributes("-transparentcolor", _TRANSPARENT_KEY)
            except tk.TclError:
                logger.warning("Transparent overlay background not supported; pill will show a solid rectangle.")

            screen_w = self._root.winfo_screenwidth()
            screen_h = self._root.winfo_screenheight()
            x = (screen_w - self._width) // 2
            y = screen_h - self._height - self._margin_bottom
            self._root.geometry(f"{self._width}x{self._height}+{x}+{y}")

            self._canvas = tk.Canvas(
                self._root, width=self._width, height=self._height,
                bg=_TRANSPARENT_KEY, highlightthickness=0, bd=0,
            )
            self._canvas.pack()
            self._draw_pill_background()

            # Map the window once (update) BEFORE withdrawing it. An
            # overrideredirect window that is withdrawn before its first map
            # will not actually appear on a later deiconify() -- so force the
            # initial map here, apply the no-focus styles while it's real, then
            # hide it. It only becomes visible again on a "show" command.
            self._root.update_idletasks()
            self._root.update()
            self._apply_styles()

            self._root.withdraw()
            self._root.after(_FPS_INTERVAL_MS, self._tick)
            self._root.mainloop()
        except Exception:
            logger.exception("Waveform overlay crashed; continuing without it.")
        finally:
            try:
                if self._root is not None:
                    self._root.destroy()
            except Exception:
                pass

    def _apply_styles(self) -> None:
        try:
            hwnd = self._root.winfo_id()
            parent = ctypes.windll.user32.GetParent(hwnd)
            _apply_no_focus_styles(parent if parent else hwnd)
        except Exception:
            logger.exception("Failed to apply no-focus window styles to overlay.")

    def _draw_pill_background(self) -> None:
        w, h = self._width, self._height
        r = h / 2
        # A smoothed polygon traced around the rectangle corners renders as a pill.
        points = [
            r, 0, w - r, 0, w, 0, w, r, w, h - r, w, h,
            w - r, h, r, h, 0, h, 0, h - r, 0, r, 0, 0,
        ]
        self._canvas.create_polygon(points, smooth=True, fill=_PILL_COLOR, outline=_PILL_COLOR)

    def _tick(self) -> None:
        if self._root is None:
            return
        # 1. Handle any pending show/hide/quit commands.
        try:
            while True:
                cmd = self._commands.get_nowait()
                if cmd == "show":
                    self._on_show()
                elif cmd == "hide":
                    self._on_hide()
                elif cmd == "quit":
                    self._root.quit()
                    return
        except queue.Empty:
            pass

        # 2. Animate only while visible.
        if self._visible:
            self._advance_levels()
            self._redraw_bars()

        self._root.after(_FPS_INTERVAL_MS, self._tick)

    def _on_show(self) -> None:
        if self._visible:
            return
        self._levels = [0.0] * self._bar_count
        self._smoothed_input = 0.0
        self._root.deiconify()
        self._root.lift()
        self._root.attributes("-topmost", True)   # re-assert; some apps drop it
        self._root.update_idletasks()
        self._visible = True

    def _on_hide(self) -> None:
        if not self._visible:
            return
        self._root.withdraw()
        self._visible = False

    def _advance_levels(self) -> None:
        raw = self._level_meter.get()
        self._smoothed_input = (self._smoothed_input * (1 - _INPUT_SMOOTHING)
                                + raw * _INPUT_SMOOTHING)
        target = min(1.0, self._smoothed_input * _LEVEL_GAIN)

        self._idle_phase += 0.3
        if target < 0.05:
            # Gentle "alive but idle" breathing when there's no real speech.
            new_value = 0.05 + 0.03 * (math.sin(self._idle_phase) + 1) / 2
        else:
            # Per-bar jitter so the scrolling wave looks organic, not a flat block.
            new_value = max(0.0, min(1.0, target * (0.6 + 0.8 * random.random())))

        self._levels.pop(0)
        self._levels.append(new_value)

    def _redraw_bars(self) -> None:
        self._canvas.delete("bar")
        w, h = self._width, self._height
        center_y = h / 2
        pad = h / 2                          # keep bars inside the rounded ends
        inner_w = w - 2 * pad
        slot = inner_w / self._bar_count
        bar_w = max(2.0, slot * 0.55)
        max_half = center_y - 12
        min_half = 2.0

        for i, value in enumerate(self._levels):
            half = min_half + value * (max_half - min_half)
            x = pad + i * slot + (slot - bar_w) / 2
            self._canvas.create_rectangle(
                x, center_y - half, x + bar_w, center_y + half,
                fill=_BAR_COLOR, outline=_BAR_COLOR, tags="bar",
            )
