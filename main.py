"""Voice Typer entry point.

Import/setup order matters here:
0. Make sure this venv's site-packages are importable BEFORE anything
   third-party is imported. Normally running via .venv\\Scripts\\pythonw.exe
   handles this automatically -- except this venv was created by `uv`, whose
   pythonw.exe is a small shim that (on this machine) re-execs the BASE
   interpreter's console-subsystem python.exe instead of its own pythonw.exe,
   silently attaching a real console to the process. Closing that console
   kills the process -- the actual cause of "closing the terminal kills the
   app" seen in testing. The fix is to launch the base interpreter's
   pythonw.exe directly (see setup_startup_shortcut.ps1, which reads the
   base interpreter path from .venv\\pyvenv.cfg) and have this script locate
   its own venv's site-packages itself, rather than depending on the broken
   shim to do it.
1. Register NVIDIA DLL directories AND force-load cuBLAS BEFORE anything
   imports faster_whisper/ctranslate2 -- see _register_nvidia_dll_dirs below
   for why add_dll_directory alone is not enough on Windows.
2. Set up logging BEFORE any third-party import gets a chance to print() --
   under pythonw.exe (used for the silent Startup-folder launch) sys.stdout/
   sys.stderr are None, so a stray print() anywhere would otherwise crash the
   process with AttributeError.
"""
from __future__ import annotations

import sys
from pathlib import Path

_venv_site_packages = Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages"
if _venv_site_packages.is_dir() and str(_venv_site_packages) not in sys.path:
    sys.path.insert(0, str(_venv_site_packages))

import ctypes  # noqa: E402
import os  # noqa: E402
import queue  # noqa: E402
import threading  # noqa: E402

import paths  # noqa: E402

# Single-instance guard via a named Win32 mutex. Two Voice Typer processes
# running at once both register the same hotkey and both inject text on
# every utterance, which visibly interleaves into duplicated/garbled
# characters. A mutex (rather than a lock file) is used because Windows
# releases it automatically when the owning process exits or crashes, so it
# can never go stale. This also makes a periodic "launch if not running"
# watchdog task safe: nearly every trigger just no-ops here instead of
# spawning a duplicate. Exits silently and immediately, before any DLL/model
# setup, so a watchdog tick that finds the app already running costs almost
# nothing.
_SINGLE_INSTANCE_MUTEX_NAME = "Global\\VoiceTyperSingleInstance"
_ERROR_ALREADY_EXISTS = 183
# use_last_error=True is required for ctypes.get_last_error() to reliably
# reflect this specific call -- plain ctypes.windll (without it) does not
# consistently capture the thread-local error code, which silently made this
# check a no-op the first time (two instances both started up successfully).
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.restype = ctypes.c_void_p
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
_instance_mutex = _kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
if ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
    sys.exit(0)

# Populated by _register_nvidia_dll_dirs() and logged once logging is up --
# this runs before logging_setup, and bare print() is unsafe under pythonw.exe.
_dll_setup_notes: list[str] = []


def _register_nvidia_dll_dirs() -> None:
    """Make the cuBLAS/cuDNN DLLs loadable by ctranslate2.

    Two steps, both needed:

    1. os.add_dll_directory() for the folder(s) holding the nvidia DLLs.
       Windows doesn't honor LD_LIBRARY_PATH (that's Linux-only), and this lets
       cuBLAS's sibling dependency cublasLt64_12.dll (and the cuDNN sub-DLLs)
       resolve.

    2. Force-load the cuBLAS DLLs by absolute path via ctypes.CDLL. This is the
       load-bearing fix: ctranslate2 only force-loads DLLs sitting in its OWN
       package folder (that's why its bundled cudnn64_9.dll works and the model
       loads at startup). cublas64_12.dll lives elsewhere and is loaded lazily
       by ctranslate2.dll at the first GPU matmul -- and that lazy LoadLibrary
       does NOT search os.add_dll_directory() dirs, so it was failing with
       "cublas64_12.dll is not found or cannot be loaded". Force-loading it here
       by full path puts it in the process first; Windows then satisfies
       ctranslate2's later lazy load by base-name match.

    Works both from source (DLLs in the venv's nvidia packages) and frozen
    (PyInstaller flattens the DLLs into the extraction dir, sys._MEIPASS).
    """
    if paths.is_frozen():
        base = paths.resource_dir()
        dll_dirs = [base]
        cublas_dir = base
    else:
        site_packages = paths.resource_dir() / ".venv" / "Lib" / "site-packages"
        dll_dirs = [site_packages / "nvidia" / "cublas" / "bin",
                    site_packages / "nvidia" / "cudnn" / "bin"]
        cublas_dir = site_packages / "nvidia" / "cublas" / "bin"

    for dll_dir in dll_dirs:
        if dll_dir.is_dir():
            os.add_dll_directory(str(dll_dir))

    # Order matters: cublas64_12.dll depends on cublasLt64_12.dll, so load Lt first.
    for name in ("cublasLt64_12.dll", "cublas64_12.dll"):
        dll = cublas_dir / name
        if not dll.exists():
            _dll_setup_notes.append(f"cuBLAS DLL not found (GPU transcription may fail): {dll}")
            continue
        try:
            ctypes.CDLL(str(dll))
        except OSError as exc:
            _dll_setup_notes.append(f"Failed to pre-load {name}: {exc}")


_register_nvidia_dll_dirs()

import config as config_module  # noqa: E402
import logging_setup  # noqa: E402

# Config: from source, read the project's config.yaml. Frozen, the exe has no
# config.yaml beside it, so rely on the built-in defaults in config.py and
# overlay an optional user-provided %LOCALAPPDATA%\VoiceTyper\config.yaml.
_config = config_module.load_config(paths.user_data_dir() / "config.yaml")
# Logs go to a writable per-user dir when frozen (the exe may live somewhere
# read-only); same relative "logs/..." path resolves to the project root in dev.
logging_setup.setup_logging(
    paths.user_data_dir() / _config.logging.file,
    level=_config.logging.level,
    max_bytes=_config.logging.max_bytes,
    backup_count=_config.logging.backup_count,
)

import logging  # noqa: E402

logger = logging.getLogger(__name__)

for _note in _dll_setup_notes:
    logger.warning(_note)

from audio_capture import AudioCapture  # noqa: E402
from hotkey_listener import HotkeyListener  # noqa: E402
from level_meter import LevelMeter  # noqa: E402
from overlay import WaveformOverlay  # noqa: E402
from state import AppState, StateManager  # noqa: E402
from text_injector import TextInjector  # noqa: E402
from transcriber import Transcriber  # noqa: E402
from tray_icon import TrayIcon  # noqa: E402
from vad_segmenter import VadSegmenter  # noqa: E402


def main() -> None:
    logger.info("Voice Typer starting up. PID=%d", os.getpid())

    frame_queue: "queue.Queue" = queue.Queue()
    utterance_queue: "queue.Queue" = queue.Queue()
    text_queue: "queue.Queue" = queue.Queue()

    state_manager = StateManager()

    level_meter = LevelMeter()

    audio_capture = AudioCapture(
        frame_queue,
        device_index=_config.audio.device_index,
        device_name_substring=_config.audio.device_name_substring,
        channels=_config.audio.channels,
        level_meter=level_meter,
    )

    overlay = None
    if _config.overlay.enabled:
        overlay = WaveformOverlay(
            level_meter,
            width=_config.overlay.width,
            height=_config.overlay.height,
            margin_bottom=_config.overlay.margin_bottom,
            bar_count=_config.overlay.bar_count,
        )

    vad_segmenter = VadSegmenter(
        frame_queue,
        utterance_queue,
        get_input_sample_rate=lambda: audio_capture.sample_rate,
        threshold=_config.vad.threshold,
        min_speech_duration_ms=_config.vad.min_speech_duration_ms,
        silence_duration_ms=_config.vad.silence_duration_ms,
        speech_pad_ms=_config.vad.speech_pad_ms,
    )

    # Loaded eagerly here (blocking) so the tray icon only appears once the
    # model is ready, and the first dictation after toggle-on has no extra
    # load latency. On first run this includes a one-time download from
    # Hugging Face Hub.
    transcriber = Transcriber(
        utterance_queue,
        text_queue,
        model_name=_config.model.name,
        device=_config.model.device,
        compute_type=_config.model.compute_type,
        beam_size=_config.model.beam_size,
        language=_config.model.language,
        download_root=_config.model.download_root,
    )

    text_injector = TextInjector(
        text_queue,
        typing_delay_ms=_config.injection.typing_delay_ms,
        trailing_space=_config.injection.trailing_space,
    )

    def _on_state_changed(new_state: AppState) -> None:
        if new_state is AppState.LISTENING:
            audio_capture.start()
            if overlay is not None:
                overlay.show()
        else:
            audio_capture.stop()
            if overlay is not None:
                overlay.hide()

    state_manager.subscribe(_on_state_changed)

    hotkey_listener = HotkeyListener(_config.hotkey, state_manager)

    shutdown_requested = threading.Event()
    tray = TrayIcon(state_manager, on_quit=shutdown_requested.set)

    def _start_background(icon) -> None:
        icon.visible = True
        if overlay is not None:
            overlay.start()
        vad_segmenter.start()
        transcriber.start()
        text_injector.start()
        hotkey_listener.start()
        logger.info("Voice Typer ready. Hotkey=%s", _config.hotkey)

    try:
        tray.run(setup=_start_background)  # blocks until Quit is selected
    finally:
        logger.info("Shutting down...")
        hotkey_listener.stop()
        if state_manager.state is AppState.LISTENING:
            audio_capture.stop()
        vad_segmenter.stop()
        transcriber.stop()
        text_injector.stop()
        if overlay is not None:
            overlay.stop()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("Fatal error in main()")
        sys.exit(1)
