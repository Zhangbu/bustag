"""Declarative base and shared helpers for ORM models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase


def utcnow() -> datetime:
    """Naive local timestamp, stored consistently in SQLite (matches legacy data)."""
    return datetime.now()


class Base(AsyncAttrs, DeclarativeBase):
    """Base class for all ORM models."""
