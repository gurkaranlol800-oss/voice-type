# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: builds a single-file VoiceTyper.exe with the CUDA runtime
libraries and the Whisper model bundled inside, so an end user just downloads
and runs it (NVIDIA GPU required).

Build with: .\build.ps1   (or: .venv\Scripts\pyinstaller.exe voicetyper.spec --noconfirm)
"""
import glob
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

PROJECT = Path(SPECPATH)
VENV_SP = PROJECT / ".venv" / "Lib" / "site-packages"

datas = []
binaries = []
hiddenimports = ["pystray._win32", "PIL._tkinter_finder"]

# Pull in code, data, and DLLs for the heavy native dependencies. collect_all
# grabs e.g. ctranslate2.dll + its bundled cudnn64_9.dll, faster_whisper's
# Silero VAD onnx asset, onnxruntime's DLLs, PyAV's ffmpeg DLLs, and
# sounddevice's PortAudio DLL.
for pkg in ("ctranslate2", "faster_whisper", "onnxruntime", "av", "sounddevice"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

# Flatten the nvidia cuBLAS + cuDNN DLLs to the bundle root. At runtime the app
# force-loads cuBLAS by absolute path (main.py) and ctranslate2's cudnn64_9.dll
# resolves its sub-DLLs from here (PyInstaller puts the extraction dir on the
# DLL search path).
for pkg in ("cublas", "cudnn"):
    for dll in glob.glob(str(VENV_SP / "nvidia" / pkg / "bin" / "*.dll")):
        binaries.append((dll, "."))

# Bundle the faster-whisper (CTranslate2) model from the local HF cache into
# models/distil-large-v3.5 (model.bin + config/tokenizer/vocabulary json).
_model_root = Path.home() / ".cache" / "huggingface" / "hub" / \
    "models--deepdml--faster-distil-whisper-large-v3.5" / "snapshots"
_snapshots = [p for p in _model_root.glob("*") if p.is_dir()]
if not _snapshots:
    raise SystemExit(f"Model snapshot not found under {_model_root}. Run the app once "
                     f"from source to download the model, then rebuild.")
_model_dir = _snapshots[0]
for f in _model_dir.iterdir():
    if f.is_file():
        datas.append((str(f), "models/distil-large-v3.5"))

a = Analysis(
    ["main.py"],
    pathex=[str(PROJECT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="VoiceTyper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,               # UPX corrupts CUDA DLLs -- must stay off
    runtime_tmpdir=None,
    console=False,           # no console window; logging goes to a file
    icon=str(PROJECT / "assets" / "voicetyper.ico"),
)
