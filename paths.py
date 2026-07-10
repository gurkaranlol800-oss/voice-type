"""Path resolution that works both when running from source and when frozen
into a single PyInstaller .exe.

When frozen (--onefile), PyInstaller extracts the bundled payload to a temp
directory exposed as sys._MEIPASS; bundled resources (CUDA DLLs, the Silero
VAD onnx asset, the Whisper model) live under there. The exe itself may sit in
a read-only location (Downloads, Program Files), so anything the app WRITES
(logs, an optional user config) must go to a per-user writable directory.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

_APP_NAME = "VoiceTyper"


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def resource_dir() -> Path:
    """Base directory for bundled, read-only resources.

    Frozen: PyInstaller's extraction dir (sys._MEIPASS).
    Source: the project root (this file's directory).
    """
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def user_data_dir() -> Path:
    """Per-user writable directory for logs and an optional user config.

    %LOCALAPPDATA%\\VoiceTyper when frozen; the project root when running from
    source (so dev logs stay next to the code, as before).
    """
    if not is_frozen():
        return Path(__file__).resolve().parent
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / _APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def bundled_model_dir() -> Path | None:
    """Directory of the model bundled into the exe, or None when not frozen."""
    if not is_frozen():
        return None
    return resource_dir() / "models" / "distil-large-v3.5"
