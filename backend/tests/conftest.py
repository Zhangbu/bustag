"""Shared pytest fixtures for the v1.0 backend tests."""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
TESTS_ROOT = Path(__file__).resolve().parent
for path in (BACKEND_ROOT, TESTS_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.core.config import get_settings  # noqa: E402
from app.core.database import AsyncSessionLocal, init_db, reset_engine  # noqa: E402
from app.main import create_app  # noqa: E402

ADMIN_PASSWORD = "test-admin-pass"
ADMIN_USERNAME = "admin"


@pytest.fixture
async def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Path]:
    """Isolate every test in its own data directory and fresh engine."""
    directory = tmp_path / "data"
    directory.mkdir()
    monkeypatch.setenv("BUSTAG_DATA_DIR", str(directory))
    monkeypatch.setenv("BUSTAG_ADMIN_USERNAME", ADMIN_USERNAME)
    monkeypatch.setenv("BUSTAG_ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.delenv("BUSTAG_DATABASE_URL", raising=False)
    monkeypatch.delenv("BUSTAG_SECRET_KEY", raising=False)

    get_settings.cache_clear()
    await reset_engine()
    try:
        yield directory
    finally:
        await reset_engine()
        get_settings.cache_clear()


@pytest.fixture
async def db_env(data_dir: Path) -> AsyncIterator[Path]:
    """An initialized, empty database bound to the isolated data directory."""
    await init_db()
    yield data_dir


@pytest.fixture
async def db_session(db_env: Path) -> AsyncIterator[object]:
    async with AsyncSessionLocal() as session:
        yield session


@pytest.fixture
async def app_env(data_dir: Path) -> AsyncIterator[object]:
    """A FastAPI application with lifespan (DB init + task manager) running."""
    application = create_app()
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(app_env: object) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app_env)  # type: ignore[arg-type]
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client


@pytest.fixture
async def app_session(app_env: object) -> AsyncIterator[object]:
    """An AsyncSession bound to the same database as the running app."""
    async with AsyncSessionLocal() as session:
        yield session


@pytest.fixture
async def auth_client(client: AsyncClient) -> AsyncClient:
    """A client with the auth cookie already set."""
    response = await client.post(
        "/api/v1/auth/login",
        json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 200, response.text
    return client
