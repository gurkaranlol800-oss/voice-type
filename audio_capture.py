"""sounddevice InputStream lifecycle, tied to AppState rather than always-on.

Opening/closing the stream on toggle (instead of running continuously and
just gating enqueue) keeps the Windows "mic in use" indicator and the tray
icon truthful -- when the icon is idle, the mic is genuinely not open. The
accepted trade-off is ~100-200ms of stream-open latency on each toggle-on.
"""
from __future__ import annotations

import logging
import queue
from typing import Optional

import numpy as np
import sounddevice as sd

from level_meter import LevelMeter

logger = logging.getLogger(__name__)


def _resolve_device(device_index: Optional[int], device_name_substring: Optional[str]) -> Optional[int]:
    if device_index is not None:
        return device_index
    if device_name_substring:
        for index, device in enumerate(sd.query_devices()):
            if device["max_input_channels"] > 0 and device_name_substring.lower() in device["name"].lower():
                logger.info("Matched audio device %r -> index %d (%s)", device_name_substring, index, device["name"])
                return index
        logger.warning("No input device matched substring %r; falling back to OS default.", device_name_substring)
    return None  # sounddevice resolves None to the OS default input device


class AudioCapture:
    """Opens a mic InputStream on start(), pushes raw float32 frames to frame_queue, closes on stop()."""

    def __init__(self, frame_queue: "queue.Queue", device_index: Optional[int] = None,
                 device_name_substring: Optional[str] = None, channels: int = 1,
                 level_meter: Optional[LevelMeter] = None):
        self._frame_queue = frame_queue
        self._device = _resolve_device(device_index, device_name_substring)
        self._channels = channels
        self._level_meter = level_meter
        self._stream: Optional[sd.InputStream] = None
        self.sample_rate: Optional[int] = None

    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            logger.warning("Audio input status: %s", status)
        # Publish a cheap RMS level for the waveform overlay (one writer here,
        # one reader in the overlay thread).
        if self._level_meter is not None:
            self._level_meter.set(float(np.sqrt(np.mean(np.square(indata)))))
        # Copy required: PortAudio reuses the `indata` buffer on the next callback.
        self._frame_queue.put_nowait(indata.copy())

    def start(self) -> None:
        if self._stream is not None:
            return
        device_info = sd.query_devices(self._device, "input")
        self.sample_rate = int(device_info["default_samplerate"])
        logger.info("Opening audio input: device=%s (%s) sample_rate=%d",
                     self._device, device_info["name"], self.sample_rate)
        self._stream = sd.InputStream(
            device=self._device,
            channels=self._channels,
            samplerate=self.sample_rate,
            dtype="float32",
            callback=self._callback,
        )
        self._stream.start()

    def stop(self) -> None:
        if self._stream is None:
            return
        self._stream.stop()
        self._stream.close()
        self._stream = None
        if self._level_meter is not None:
            self._level_meter.reset()
        # Sentinel tells the VAD segmenter the frame source ended, so it can
        # flush any in-flight speech instead of silently discarding it.
        self._frame_queue.put_nowait(None)
        logger.info("Audio input closed")
