"""Structured logging: timestamp, level, message, and optional extra (step, duration, error context)."""

import logging
import sys
from typing import Any

# Use key-value style for production debuggability; can switch to json.dumps(extra) if needed
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
EXTRA_FORMAT = " | %(step)s | %(duration)s"  # optional; only if present


def configure_logging(level: int = logging.ERROR) -> None:
    """Configure root logger with structured format. Call once at startup."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger. Use extra={'step': ..., 'duration': ...} for pipeline steps."""
    return logging.getLogger(name)


class LogAdapter(logging.LoggerAdapter):
    """Adapter that injects extra fields into all log records."""

    def process(self, msg: str, kwargs: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        extra = kwargs.get("extra") or {}
        extra.update(self.extra)
        kwargs["extra"] = extra
        return msg, kwargs
