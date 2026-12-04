"""Async SQLAlchemy engine/session setup for SQLite.

The engine is created lazily on first use so that importing this module has no
side effects. Every new SQLite connection is configured with WAL journaling,
foreign key enforcement and a generous busy timeout.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

PRAGMAS = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA foreign_keys=ON",
    "PRAGMA busy_timeout=30000",
)

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _apply_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        for pragma in PRAGMAS:
            cursor.execute(pragma)
    finally:
        cursor.close()


def build_engine(url: str | None = None, *, echo: bool = False) -> AsyncEngine:
    """Create a new async engine with the required SQLite pragmas."""
    engine = create_async_engine(
        url or get_settings().database_uri,
        echo=echo,
        future=True,
        pool_pre_ping=True,
    )
    event.listen(engine.sync_engine, "connect", _apply_sqlite_pragmas)
    return engine


def get_engine() -> AsyncEngine:
    """Return the process-wide engine, creating it lazily."""
    global _engine
    if _engine is None:
        settings = get_settings()
        settings.ensure_data_dir()
        _engine = build_engine(settings.database_uri, echo=settings.debug)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide session factory, creating it lazily."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


class _LazySessionFactory:
    """Callable proxy so ``AsyncSessionLocal()`` works without import-time setup."""

    def __call__(self, **kwargs: Any) -> AsyncSession:
        return get_session_factory()(**kwargs)


AsyncSessionLocal = _LazySessionFactory()


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Create the data directory and all tables (idempotent)."""
    from app.models import Base

    settings = get_settings()
    settings.ensure_data_dir()
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def reset_engine() -> None:
    """Dispose and forget the current engine (used by tests)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def close_db() -> None:
    """Dispose the process-wide engine."""
    await reset_engine()
