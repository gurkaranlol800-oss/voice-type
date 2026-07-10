"""System tray icon (pystray) showing idle/listening state.

pystray's Windows backend pumps a native message loop, so TrayIcon.run() must
be called from the main thread; run() blocks until Quit is selected.
"""
from __future__ import annotations

import logging
from typing import Callable

from PIL import Image, ImageDraw
from pystray import Icon, Menu, MenuItem

from state import AppState, StateManager

logger = logging.getLogger(__name__)

_IDLE_COLOR = (128, 128, 128)
_LISTENING_COLOR = (220, 40, 40)


def _make_icon_image(color) -> Image.Image:
    size = 64
    margin = 6
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((margin, margin, size - margin, size - margin), fill=color)
    return image


class TrayIcon:
    def __init__(self, state_manager: StateManager, on_quit: Callable[[], None]):
        self._state_manager = state_manager
        self._on_quit = on_quit
        self._idle_image = _make_icon_image(_IDLE_COLOR)
        self._listening_image = _make_icon_image(_LISTENING_COLOR)
        self._icon = Icon(
            "voice-typer",
            icon=self._idle_image,
            title="Voice Typer (idle)",
            menu=Menu(
                MenuItem("Toggle Listening", self._toggle),
                MenuItem("Quit", self._quit),
            ),
        )
        state_manager.subscribe(self._on_state_changed)

    def _toggle(self, icon=None, item=None) -> None:
        self._state_manager.toggle()

    def _quit(self, icon=None, item=None) -> None:
        self._icon.stop()
        self._on_quit()

    def _on_state_changed(self, new_state: AppState) -> None:
        if new_state is AppState.LISTENING:
            self._icon.icon = self._listening_image
            self._icon.title = "Voice Typer (listening)"
        else:
            self._icon.icon = self._idle_image
            self._icon.title = "Voice Typer (idle)"

    def run(self, setup: Callable[["Icon"], None]) -> None:
        """Blocks the calling thread, pumping the native tray message loop."""
        self._icon.run(setup=setup)
