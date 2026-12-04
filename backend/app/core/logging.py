"""Structured logging configuration."""

from __future__ import annotations

import logging
import sys

_CONFIGURED = False
_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def configure_logging(level: str | int | None = None, *, force: bool = False) -> None:
    """Configure the root logger once.

    Subsequent calls are no-ops unless ``force`` is true. Importing this module
    has no side effects.
    """
    global _CONFIGURED
    if _CONFIGURED and not force:
        return

    resolved_level = level if level is not None else logging.INFO
    if isinstance(resolved_level, str):
        resolved_level = logging.getLevelName(resolved_level.upper())

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))

    logging.basicConfig(
        level=resolved_level,
        handlers=[handler],
        force=True,
    )
    # Access logs are emitted by uvicorn; keep SQLAlchemy quiet unless debugging.
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if resolved_level <= logging.DEBUG else logging.WARNING
    )
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger."""
    return logging.getLogger(name if name.startswith("bustag") else f"bustag.{name}")
