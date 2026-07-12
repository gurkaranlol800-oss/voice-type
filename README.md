<div align="center">

# 🎙️ Voice Typer

**Offline, GPU-accelerated voice dictation for Windows.**
Press a hotkey, speak, and it types into whatever app you're using — Notion, your
browser, a chat box, anything. 100% local. Nothing ever leaves your PC.

</div>

---

## Download & run

> **Requires an NVIDIA GPU** (recent driver) and **Windows 10/11**.

1. Download **`VoiceTyper.exe`** (~3.3 GB, one file — the Whisper model and CUDA
   runtime are built in) from
   **[Google Drive](https://drive.google.com/file/d/13pweRvUCDyuEpsCTRtwSJSBoW3h0bxpP/view?usp=sharing)**.
   *(The file is too large for a GitHub Release, so it's hosted externally —
   see [Build from source](#build-from-source) below if you'd rather build it
   yourself instead of waiting on the download.)*
2. Double-click it. On first launch Windows SmartScreen may warn about an unknown
   publisher — click **More info → Run anyway** (the app is unsigned; the code is here
   for you to inspect).
3. A small microphone icon appears in your system tray. That's it — no install, no
   Python, no model download.

### Use it

- Press **Ctrl + Alt + Space** to start listening — a waveform pill appears at the
  bottom of your screen and reacts to your voice.
- Talk. Each phrase is typed into whatever window has focus, a moment after you pause.
- Press **Ctrl + Alt + Space** again to stop.
- **Right-click the tray icon** for a Toggle / Quit menu.

The first time you start listening, the app loads the model onto your GPU (a couple of
seconds); after that, dictation is near-instant.

---

## Features

- **Fully offline & private** — audio is transcribed on your own GPU; nothing is
  uploaded, no account, no telemetry.
- **Types into any app** — uses OS-level keystroke injection, so it works in Notion,
  browsers, editors, chat boxes, most text fields.
- **Accurate** — OpenAI Whisper (`distil-large-v3.5`, English) via faster-whisper on
  CUDA.
- **Smart segmentation** — Silero voice-activity detection splits your speech into
  phrases automatically; no need to press-and-hold.
- **Live waveform overlay** — a floating pill shows it's listening and reacts to your
  voice, without stealing focus from the app you're typing into.
- **Single file** — everything, including the ~1.5 GB Whisper model and the CUDA
  runtime, is bundled into one `.exe`.

---

## How it works

```
Hotkey (Ctrl+Alt+Space)
        │  toggles listening
        ▼
Microphone ──► Voice Activity Detection ──► Whisper (GPU) ──► Keystroke injection
 (sounddevice)      (Silero VAD)          (faster-whisper)    (Win32 SendInput)
        │
        └──► live audio level ──► waveform overlay (tkinter)
```

Continuous mic audio is split into spoken phrases by Silero VAD, each phrase is
transcribed locally on the GPU with faster-whisper, and the resulting text is typed
into the focused window as Unicode keystrokes. A system-tray icon and a floating
waveform overlay show the current state.

---

## Tech stack

| Area | Technology |
|------|-----------|
| Language | Python 3.11 |
| Speech-to-text | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (CTranslate2), model `distil-large-v3.5`, CUDA / float16 |
| Voice activity detection | Silero VAD (bundled with faster-whisper) |
| Audio capture | [sounddevice](https://python-sounddevice.readthedocs.io/) (PortAudio) |
| Global hotkey | [pynput](https://pynput.readthedocs.io/) |
| Text injection | Win32 `SendInput` (Unicode) via `ctypes` |
| Tray icon | [pystray](https://github.com/moses-palmer/pystray) + Pillow |
| Overlay | tkinter |
| Packaging | [PyInstaller](https://pyinstaller.org/) (single-file) |

---

## Configuration

The app works with zero configuration. To customize, create
`%LOCALAPPDATA%\VoiceTyper\config.yaml` — any field you omit uses its default:

```yaml
hotkey: "<ctrl>+<alt>+<space>"     # pynput hotkey format
vad:
  silence_duration_ms: 700          # pause length that ends a phrase
injection:
  typing_delay_ms: 10               # raise if a slow app drops characters
overlay:
  enabled: true                     # set false to hide the waveform pill
```

Logs are written to `%LOCALAPPDATA%\VoiceTyper\logs\voice-typer.log` — check there if
something misbehaves.

---

## Known limitations

- **NVIDIA GPU required.** The build is CUDA-only.
- **Elevated windows.** The global hotkey won't fire while a window running as
  Administrator (e.g. Task Manager "as admin") is focused — a Windows security boundary.
- **Some games.** Chat boxes usually work, but gameplay input read via DirectInput/raw
  input ignores synthetic keystrokes, and some anti-cheat systems flag them.
- **Acoustic feedback.** If your speakers play audio your mic can hear, it may get
  transcribed — use a headset to avoid this.

---

## Build from source

The alternative to the exe download above — clone the repo and build it yourself.
Requires Python 3.11 and an NVIDIA GPU.

```powershell
.\install.ps1                # create the venv and install dependencies
.venv\Scripts\python.exe main.py    # run from source (downloads the model on first run)
.\setup_startup_shortcut.ps1 # launch silently at login (no admin rights needed)
.\setup_watchdog.ps1         # keep it running: relaunches automatically if it's ever not running
.\build.ps1                  # produce dist\VoiceTyper.exe (bundles model + CUDA libs; large, slow)
```

`setup_watchdog.ps1` registers a Task Scheduler task that checks every 5 minutes
whether Voice Typer is running and launches it if not — covers it not having
started yet right after boot, an accidental Quit from the tray icon, or a crash.
It's safe to leave running: the app holds a single-instance lock, so on every tick
where it's already running, the watchdog's launch attempt just exits instantly
instead of creating a duplicate. Remove either with `-Remove`
(`.\setup_startup_shortcut.ps1 -Remove` / `.\setup_watchdog.ps1 -Remove`).

---

## Acknowledgements

- [OpenAI Whisper](https://github.com/openai/whisper) — the speech recognition model.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) & [CTranslate2](https://github.com/OpenNMT/CTranslate2) — fast GPU inference.
- [Silero VAD](https://github.com/snakers4/silero-vad) — voice-activity detection.
- [sounddevice](https://python-sounddevice.readthedocs.io/), [pynput](https://pynput.readthedocs.io/), [pystray](https://github.com/moses-palmer/pystray), [PyInstaller](https://pyinstaller.org/).

## License

[MIT](LICENSE) © 2026 Gurkaran
