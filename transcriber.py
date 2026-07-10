"""Loads a faster-whisper WhisperModel once at startup, then transcribes
queued utterance audio (mono float32 @ 16kHz) on a single consumer thread.

Utterance segmentation already happened upstream in vad_segmenter.py using
faster-whisper's own bundled Silero VAD, so vad_filter is left off here to
avoid redundant VAD work on audio that's already been trimmed to speech.
"""
from __future__ import annotations

import logging
import queue
import threading
from typing import Optional

from faster_whisper import WhisperModel

import paths

logger = logging.getLogger(__name__)


class Transcriber:
    def __init__(self, utterance_queue: "queue.Queue", text_queue: "queue.Queue",
                 model_name: str, device: str, compute_type: str, beam_size: int,
                 language: str, download_root: Optional[str] = None):
        # Frozen: load the model bundled inside the exe (a local folder), so the
        # app is fully offline with no HuggingFace download. From source: load by
        # HF repo id (downloaded/cached on first run).
        bundled = paths.bundled_model_dir()
        if bundled is not None and bundled.is_dir():
            model_source = str(bundled)
            logger.info("Loading bundled Whisper model from %s (device=%s, compute_type=%s)...",
                        model_source, device, compute_type)
        else:
            model_source = model_name
            logger.info("Loading Whisper model %r (device=%s, compute_type=%s)... "
                        "first run may take a while to download weights.",
                        model_name, device, compute_type)
        self._model = WhisperModel(
            model_source, device=device, compute_type=compute_type, download_root=download_root,
        )
        logger.info("Whisper model loaded.")

        self._utterance_queue = utterance_queue
        self._text_queue = text_queue
        self._beam_size = beam_size
        self._language = language
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, name="Transcriber", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._utterance_queue.put(None)
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            audio = self._utterance_queue.get()
            if audio is None:
                continue
            try:
                segments, _info = self._model.transcribe(
                    audio, beam_size=self._beam_size, language=self._language, vad_filter=False,
                )
                text = "".join(segment.text for segment in segments).strip()
                if text:
                    logger.info("Transcribed: %r", text)
                    self._text_queue.put(text)
            except Exception:
                logger.exception("Transcription failed")
