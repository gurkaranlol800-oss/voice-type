"""Standalone helper: prints available audio input devices and their indices.

Run this once during setup (`python list_devices.py`) to find the right value
for audio.device_index (or audio.device_name_substring) in config.yaml.
"""
import sys

import sounddevice as sd


def main() -> None:
    # Windows consoles often default to a legacy codepage (e.g. cp1252) that
    # can't encode every character a device name might contain (seen in
    # practice: an emoji in one of this machine's input device names crashed
    # a plain print() with UnicodeEncodeError). Reconfigure to UTF-8 so any
    # device name prints without crashing regardless of console codepage.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    devices = sd.query_devices()
    default_input = sd.default.device[0]
    print(f"Default input device index: {default_input}\n")
    print(f"{'':1}{'Index':>5}  {'In Ch':>5}  {'Default SR':>10}  Name")
    for index, device in enumerate(devices):
        if device["max_input_channels"] <= 0:
            continue
        marker = "*" if index == default_input else " "
        print(f"{marker}{index:>5}  {device['max_input_channels']:>5}  "
              f"{device['default_samplerate']:>10.0f}  {device['name']}")


if __name__ == "__main__":
    main()
