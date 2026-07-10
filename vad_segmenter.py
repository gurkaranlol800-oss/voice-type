"""Turns a stream of raw mic frames into discrete spoken utterances.

Consumes native-sample-rate frames from frame_queue, resamples each to 16kHz
mono, appends to a growing buffer, and periodically re-scans that buffer with
faster-whisper's bundled Silero VAD (via get_speech_timestamps) to find a
speech chunk whose end is confirmed by real trailing silence. When found,
that chunk is emitted as one utterance and dropped from the buffer.

Note on why this re-scans a buffer instead of streaming chunk-by-chunk:
faster_whisper.vad.SileroVADModel's __call__ zero-initializes its LSTM state
on every invocation (checked directly in the installed package source) -- it
is not designed to be fed one small chunk at a time with state carried across
calls. get_speech_timestamps() is the API faster-whisper itself uses, and
re-running it over a bounded, periodically-trimmed buffer is fast (a few ms
of CPU ONNX inference) and correct, at the cost of some redundant re-scanning
of already-seen audio -- an acceptable trade for a personal dictation tool.

Resampling each incoming frame independently (rather than maintaining
resampler state across frames) can introduce minor artifacts at frame
boundaries; both Silero VAD and Whisper are robust enough to real-world noisy
audio that this hasn't been an issue in practice, but it's a known
simplification if audio quality ever needs revisiting.
"""
from __future__ import annotations

import logging
import queue
import threading
from typing import Callable, Optional

import numpy as np
from scipy.signal import resample_poly

from faster_whisper.vad import VadOptions, get_speech_timestamps

logger = logging.getLogger(__name__)

_TARGET_SAMPLE_RATE = 16000
_VAD_WINDOW_SAMPLES = 512
_IDLE_TRIM_SAMPLES = _TARGET_SAMPLE_RATE * 5  # trim buffer if 5s pass with zero detected speech
_IDLE_TRIM_KEEP_SAMPLES = _TARGET_SAMPLE_RATE * 1  # keep last 1s as pre-roll after trimming


class VadSegmenter:
    def __init__(self, frame_queue: "queue.Queue", utterance_queue: "queue.Queue",
                 get_input_sample_rate: Callable[[], Optional[int]],
                 threshold: float, min_speech_duration_ms: int,
                 silence_duration_ms: int, speech_pad_ms: int):
        self._frame_queue = frame_queue
        self._utterance_queue = utterance_queue
        self._get_input_sample_rate = get_input_sample_rate
        self._vad_options = VadOptions(
            threshold=threshold,
            min_speech_duration_ms=min_speech_duration_ms,
            min_silence_duration_ms=silence_duration_ms,
            speech_pad_ms=speech_pad_ms,
        )
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, name="VadSegmenter", daemon=True)
        self._buffer = np.zeros(0, dtype=np.float32)
        self._last_scanned_usable_len = -1

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._frame_queue.put(None)
        self._thread.join(timeout=2)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                frame = self._frame_queue.get(timeout=0.25)
            except queue.Empty:
                continue

            if frame is None:
                # Audio stream closed (toggle-off, or shutdown): flush any
                # in-flight speech rather than silently dropping the user's
                # last sentence, then reset for the next listening session.
                self._flush_remaining()
                self._buffer = np.zeros(0, dtype=np.float32)
                self._last_scanned_usable_len = -1
                continue

            resampled = self._resample_to_target(frame)
            if resampled.size:
                self._buffer = np.concatenate([self._buffer, resampled])
                self._maybe_emit_utterance()

    def _resample_to_target(self, frame: np.ndarray) -> np.ndarray:
        if frame.ndim == 2:
            frame = frame.mean(axis=1) if frame.shape[1] > 1 else frame[:, 0]
        native_rate = self._get_input_sample_rate()
        if not native_rate:
            return np.zeros(0, dtype=np.float32)
        if native_rate == _TARGET_SAMPLE_RATE:
            return frame.astype(np.float32, copy=False)
        # resample_poly reduces up/down by their GCD internally, so passing
        # the raw rates directly (rather than pre-reducing) is fine.
        return resample_poly(frame, _TARGET_SAMPLE_RATE, native_rate).astype(np.float32)

    def _maybe_emit_utterance(self) -> None:
        usable_len = (len(self._buffer) // _VAD_WINDOW_SAMPLES) * _VAD_WINDOW_SAMPLES
        if usable_len == 0 or usable_len == self._last_scanned_usable_len:
            return  # no new complete VAD window since the last scan
        self._last_scanned_usable_len = usable_len

        window = self._buffer[:usable_len]
        speeches = get_speech_timestamps(window, self._vad_options, sampling_rate=_TARGET_SAMPLE_RATE)

        if not speeches:
            if len(self._buffer) > _IDLE_TRIM_SAMPLES:
                self._buffer = self._buffer[-_IDLE_TRIM_KEEP_SAMPLES:]
                self._last_scanned_usable_len = -1
            return

        last = speeches[-1]
        if last["end"] >= usable_len:
            return  # still mid-utterance: no confirmed trailing silence yet

        utterance_audio = window[last["start"]:last["end"]]
        self._emit(utterance_audio)
        # Drop everything through this utterance's end; anything captured
        # after it may be the start of the next utterance.
        self._buffer = self._buffer[last["end"]:]
        self._last_scanned_usable_len = -1

    def _flush_remaining(self) -> None:
        usable_len = (len(self._buffer) // _VAD_WINDOW_SAMPLES) * _VAD_WINDOW_SAMPLES
        if usable_len == 0:
            return
        window = self._buffer[:usable_len]
        speeches = get_speech_timestamps(window, self._vad_options, sampling_rate=_TARGET_SAMPLE_RATE)
        if not speeches:
            return
        # On explicit toggle-off, don't require confirmed trailing silence --
        # the user already signaled they're done, so emit whatever speech was
        # captured, start of the first chunk through end of the last.
        self._emit(window[speeches[0]["start"]:speeches[-1]["end"]])

    def _emit(self, utterance_audio: np.ndarray) -> None:
        if utterance_audio.size == 0:
            return
        logger.debug("Utterance detected: %.2fs", len(utterance_audio) / _TARGET_SAMPLE_RATE)
        self._utterance_queue.put(utterance_audio.astype(np.float32))
