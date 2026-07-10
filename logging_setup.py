"""Logging setup that must run before anything else, including any third-party imports.

Critical for running under pythonw.exe (used for the silent Startup-folder
launch): with no console attached, sys.stdout/sys.stderr are None, so a stray
print() anywhere -- including inside a third-party library -- would otherwise
crash the whole process with AttributeError. This module redirects stdout and
stderr to the logger and installs a global excepthook so crashes are
diagnosable from the log file alone, since there's no console to watch.

Under python.exe (used for foreground/manual testing), a real console stream
exists; that stream is kept as an additional log handler so output stays
visible there too, rather than disappearing into the log file only.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)-8s %(threadName)-16s %(name)s: %(message)s"


class _WriteToLogger:
    """File-like adapter so sys.stdout/sys.stderr writes go through logging instead of crashing."""

    def __init__(self, logger: logging.Logger, level: int):
        self._logger = logger
        self._level = level
        self._buffer = ""

    def write(self, message: str) -> int:
        self._buffer += message
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            if line:
                self._logger.log(self._level, line)
        return len(message)

    def flush(self) -> None:
        if self._buffer:
            self._logger.log(self._level, self._buffer)
            self._buffer = ""


def setup_logging(log_file: Path, level: str = "INFO", max_bytes: int = 1_000_000,
                   backup_count: int = 3) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    formatter = logging.Formatter(_FORMAT)

    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # Keep a handler on the real console stream, if one exists (python.exe),
    # before we overwrite sys.stdout/sys.stderr below.
    original_stdout = sys.stdout
    if original_stdout is not None:
        # Windows consoles often default to a legacy codepage (e.g. cp1252)
        # that can't encode arbitrary Unicode -- a device name or transcribed
        # phrase containing the "wrong" character would otherwise crash the
        # console handler mid-log. UTF-8 with replacement avoids that.
        if hasattr(original_stdout, "reconfigure"):
            try:
                original_stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
        console_handler = logging.StreamHandler(original_stdout)
        console_handler.setFormatter(formatter)
        root.addHandler(console_handler)

    # WARNING, not ERROR: stderr is where Python's `warnings` module and
    # third-party libraries write non-fatal notices (seen in practice: a
    # huggingface_hub caching UserWarning). Actual fatal crashes go through
    # the dedicated excepthook below at CRITICAL, not through this stream --
    # logging routine stderr chatter as ERROR would make real errors harder
    # to grep for.
    sys.stdout = _WriteToLogger(logging.getLogger("stdout"), logging.INFO)
    sys.stderr = _WriteToLogger(logging.getLogger("stderr"), logging.WARNING)

    def _excepthook(exc_type, exc_value, exc_tb):
        logging.getLogger("uncaught").critical(
            "Uncaught exception", exc_info=(exc_type, exc_value, exc_tb)
        )

    sys.excepthook = _excepthook

    logging.getLogger(__name__).info("Logging initialized -> %s", log_file)
