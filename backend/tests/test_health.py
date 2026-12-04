"""Health check and application bootstrap tests."""

from __future__ import annotations

import pytest
from httpx import AsyncClient


async def test_health_check(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["version"] == "1.0.0"


async def test_database_initialized(app_env: object, data_dir) -> None:
    from app.core.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select

    assert (data_dir / "bus.db").exists()
    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.username == "admin"))
    assert user is not None
    assert user.is_admin is True


async def test_sqlite_pragmas_are_applied(db_env) -> None:
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as session:
        journal_mode = await session.scalar(text("PRAGMA journal_mode"))
        foreign_keys = await session.scalar(text("PRAGMA foreign_keys"))
        busy_timeout = await session.scalar(text("PRAGMA busy_timeout"))

    assert str(journal_mode).lower() == "wal"
    assert foreign_keys == 1
    assert busy_timeout == 30000


async def test_default_admin_created_once(app_env: object, data_dir) -> None:
    from app.core.database import AsyncSessionLocal
    from app.main import ensure_default_admin
    from app.models import User
    from sqlalchemy import func, select

    assert await ensure_default_admin() is False
    async with AsyncSessionLocal() as session:
        count = await session.scalar(select(func.count()).select_from(User))
    assert count == 1


@pytest.mark.parametrize(
    "path",
    ["/api/v1/auth/me", "/api/v1/tasks", "/api/v1/tasks/1"],
)
async def test_protected_endpoints_require_auth(client: AsyncClient, path: str) -> None:
    response = await client.get(path)
    assert response.status_code == 401
    assert response.headers.get("WWW-Authenticate") == "Bearer"
