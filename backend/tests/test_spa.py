"""SPA static hosting and API 404 behaviour."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from app.core.config import get_settings
from app.main import create_app, resolve_frontend_dist
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def spa_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body><div id='root'>SPA_OK</div></body></html>",
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('SPA_ASSET');", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8")
    return dist


@pytest.fixture
async def spa_client(
    spa_dist: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("BUSTAG_FRONTEND_DIST", str(spa_dist))
    get_settings.cache_clear()
    application = create_app()
    transport = ASGITransport(app=application)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
            yield http_client
    finally:
        get_settings.cache_clear()


def test_resolve_frontend_dist(spa_dist: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUSTAG_FRONTEND_DIST", str(spa_dist))
    get_settings.cache_clear()
    try:
        assert resolve_frontend_dist() == spa_dist.resolve()
    finally:
        get_settings.cache_clear()


async def test_spa_index_is_served(spa_client: AsyncClient) -> None:
    response = await spa_client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "SPA_OK" in response.text
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize("path", ["/model", "/tagging", "/search?tag_type=star&tag_value=x"])
async def test_spa_deep_links_fall_back_to_index(spa_client: AsyncClient, path: str) -> None:
    response = await spa_client.get(path)
    assert response.status_code == 200
    assert "SPA_OK" in response.text


async def test_assets_are_served(spa_client: AsyncClient) -> None:
    response = await spa_client.get("/assets/app.js")
    assert response.status_code == 200
    assert "SPA_ASSET" in response.text


async def test_root_static_file_is_served(spa_client: AsyncClient) -> None:
    response = await spa_client.get("/favicon.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")


@pytest.mark.parametrize("path", ["/api/v1/does-not-exist", "/api/v1"])
async def test_unknown_api_paths_return_json_404(
    spa_client: AsyncClient,
    path: str,
) -> None:
    response = await spa_client.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Not Found"}


async def test_spa_hosting_is_skipped_without_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "missing-dist"
    monkeypatch.setenv("BUSTAG_FRONTEND_DIST", str(missing))
    get_settings.cache_clear()
    application = create_app()
    transport = ASGITransport(app=application)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
            response = await http_client.get("/")
            assert response.status_code == 404
            assert "text/html" not in response.headers["content-type"]

            response = await http_client.get("/model")
            assert response.status_code == 404

            response = await http_client.get("/api/v1/does-not-exist")
            assert response.status_code == 404
            assert response.json() == {"detail": "Not Found"}
    finally:
        get_settings.cache_clear()
