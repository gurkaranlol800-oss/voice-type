"""Typed configuration for voice-typer, loaded from config.yaml.

Every field has a dataclass default, so a missing or partially-filled-out
config.yaml never crashes startup -- unset fields just fall back silently.
"""
from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)

VALID_COMPUTE_TYPES = {"float16", "float32", "int8_float16", "int8"}


@dataclasses.dataclass
class AudioConfig:
    device_index: Optional[int] = None
    device_name_substring: Optional[str] = None
    channels: int = 1


@dataclasses.dataclass
class VadConfig:
    threshold: float = 0.5
    min_speech_duration_ms: int = 250
    silence_duration_ms: int = 700
    speech_pad_ms: int = 200


@dataclasses.dataclass
class ModelConfig:
    name: str = "deepdml/faster-distil-whisper-large-v3.5"
    device: str = "cuda"
    compute_type: str = "float16"
    beam_size: int = 5
    language: str = "en"
    download_root: Optional[str] = None


@dataclasses.dataclass
class InjectionConfig:
    typing_delay_ms: int = 10
    trailing_space: bool = True


@dataclasses.dataclass
class OverlayConfig:
    enabled: bool = True
    position: str = "bottom_center"
    width: int = 220
    height: int = 64
    margin_bottom: int = 80
    bar_count: int = 24


@dataclasses.dataclass
class LoggingConfig:
    level: str = "INFO"
    file: str = "logs/voice-typer.log"
    max_bytes: int = 1_000_000
    backup_count: int = 3


@dataclasses.dataclass
class Config:
    hotkey: str = "<ctrl>+<alt>+<space>"
    audio: AudioConfig = dataclasses.field(default_factory=AudioConfig)
    vad: VadConfig = dataclasses.field(default_factory=VadConfig)
    model: ModelConfig = dataclasses.field(default_factory=ModelConfig)
    injection: InjectionConfig = dataclasses.field(default_factory=InjectionConfig)
    overlay: OverlayConfig = dataclasses.field(default_factory=OverlayConfig)
    logging: LoggingConfig = dataclasses.field(default_factory=LoggingConfig)


def _merge(instance, data: dict) -> None:
    """Overlay keys present in `data` onto a dataclass instance; unknown keys are logged and skipped."""
    for key, value in data.items():
        if not hasattr(instance, key):
            logger.warning("Ignoring unknown config key: %s", key)
            continue
        current = getattr(instance, key)
        if dataclasses.is_dataclass(current) and isinstance(value, dict):
            _merge(current, value)
        else:
            setattr(instance, key, value)


def load_config(path: Path) -> Config:
    config = Config()
    if not path.exists():
        logger.warning("Config file %s not found; using all defaults.", path)
        return config

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        logger.exception("Failed to parse %s; using all defaults.", path)
        return config

    _merge(config, raw)
    _validate(config)
    return config


def _validate(config: Config) -> None:
    if config.model.compute_type not in VALID_COMPUTE_TYPES:
        logger.warning("Unknown compute_type %r; falling back to 'float16'.", config.model.compute_type)
        config.model.compute_type = "float16"
