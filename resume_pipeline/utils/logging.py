"""Structured logging: minimal, readable format with optional color."""

import logging
import sys
from typing import Any

# StreamlinedFormatter below: INFO = message only, WARNING+ = level badge + message


def _use_color() -> bool:
    if __import__("os").environ.get("NO_COLOR"):
        return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


class StreamlinedFormatter(logging.Formatter):
    """Format log records in a minimal, readable way. INFO and below: message only. WARNING+ level badge."""

    LEVEL_COLORS = {
        logging.DEBUG: "\033[2m",
        logging.INFO: "",
        logging.WARNING: "\033[33m",
        logging.ERROR: "\033[31m",
        logging.CRITICAL: "\033[31m\033[1m",
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        level = record.levelno
        if level >= logging.WARNING and _use_color():
            badge = self.LEVEL_COLORS.get(level, "") + record.levelname + self.RESET
            return f"{badge} {msg}"
        if level == logging.INFO or level == logging.DEBUG:
            return msg
        return f"{record.levelname} {msg}"


def configure_logging(level: int = logging.ERROR) -> None:
    """Configure root logger with streamlined format. Call once at startup."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(StreamlinedFormatter())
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
