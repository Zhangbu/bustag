"""Cover image cache proxy tests (no real network)."""

from __future__ import annotations

from pathlib import Path

import httpx
from app.crawler.image_cache import CoverCache
from helpers import create_item
from httpx import AsyncClient

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _install_cache(
    app_env: object, cache_dir: Path, handler, calls: list[str]
) -> CoverCache:
    async def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return await handler(request)

    cache = CoverCache(cache_dir=cache_dir, transport=httpx.MockTransport(wrapped))
    app_env.state.cover_cache = cache  # type: ignore[attr-defined]
    return cache


async def test_cover_cache_miss_then_hit(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    await create_item(
        app_session, "COVER-001", cover_img_url="https://img.test/covers/COVER-001.jpg"
    )
    await app_session.commit()

    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=PNG_BYTES, headers={"content-type": "image/png"}
        )

    cache = _install_cache(app_env, data_dir / "covers", handler, calls)

    first = await auth_client.get("/api/v1/media/cover/COVER-001")
    assert first.status_code == 200, first.text
    assert first.content == PNG_BYTES
    assert first.headers["content-type"].startswith("image/png")
    assert first.headers["cache-control"] == "public, max-age=86400"
    assert calls == ["https://img.test/covers/COVER-001.jpg"]
    assert (cache.cache_dir / "COVER-001.jpg").read_bytes() == PNG_BYTES

    second = await auth_client.get("/api/v1/media/cover/cover-001")
    assert second.status_code == 200
    assert second.content == PNG_BYTES
    assert len(calls) == 1, "cached cover must not be re-fetched"


async def test_relative_cover_url_uses_root_url(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    await create_item(app_session, "COVER-002", cover_img_url="/pics/COVER-002.jpg")
    await app_session.commit()
    await auth_client.put(
        "/api/v1/settings", json={"crawl.root_url": "https://www.javbus.com"}
    )

    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"\xff\xd8\xff\xe0" + b"\x00" * 16,
            headers={"content-type": "image/jpeg"},
        )

    _install_cache(app_env, data_dir / "covers", handler, calls)

    response = await auth_client.get("/api/v1/media/cover/COVER-002")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("image/jpeg")
    assert calls == ["https://www.javbus.com/pics/COVER-002.jpg"]


async def test_cover_errors(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    no_cover = await create_item(app_session, "COVER-003", cover_img_url=None)
    assert no_cover.id is not None
    await create_item(app_session, "COVER-004")
    await app_session.commit()

    async def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    _install_cache(app_env, data_dir / "covers", boom, [])

    missing = await auth_client.get("/api/v1/media/cover/NOPE-999")
    assert missing.status_code == 404

    no_url = await auth_client.get("/api/v1/media/cover/COVER-003")
    assert no_url.status_code == 404
    assert no_url.json()["detail"] == "Item has no cover"

    bad_gateway = await auth_client.get("/api/v1/media/cover/COVER-004")
    assert bad_gateway.status_code == 502


async def test_media_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/media/cover/ANY-001")).status_code == 401


async def test_cover_sends_referer_and_cookie_for_hotlink_protection(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    await create_item(
        app_session,
        "COVER-005",
        cover_img_url="https://www.javbus.com/pics/cover/crey_b.jpg",
    )
    await app_session.commit()
    await auth_client.put(
        "/api/v1/settings",
        json={
            "crawl.root_url": "https://www.javbus.com",
            "crawl.cookie": "existmag=all",
        },
    )

    seen_headers: list[dict[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.headers.get("referer") != "https://www.javbus.com/":
            return httpx.Response(403, text="Forbidden")
        return httpx.Response(
            200,
            content=b"\xff\xd8\xff\xe0" + b"\x00" * 16,
            headers={"content-type": "image/jpeg"},
        )

    _install_cache(app_env, data_dir / "covers", handler, [])

    response = await auth_client.get("/api/v1/media/cover/COVER-005")
    assert response.status_code == 200, response.text
    assert seen_headers[0].get("referer") == "https://www.javbus.com/"
    assert seen_headers[0].get("cookie") == "existmag=all"
