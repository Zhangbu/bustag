"""Cover / sample image proxy with local disk cache."""

from __future__ import annotations

from urllib.parse import urljoin

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.crawler.image_cache import CoverCache, detect_cached_media_type
from app.models import Item
from app.services.presenters import parse_sample_images
from app.services.settings import load_app_settings

router = APIRouter(prefix="/media", tags=["media"])

_CACHE_HEADERS = {"Cache-Control": "public, max-age=86400"}


def _file_response(path, media_type: str) -> FileResponse:
    return FileResponse(path, media_type=media_type, headers=_CACHE_HEADERS)


def _resolve_source_url(source_url: str, root_url: str) -> str:
    if source_url.startswith(("http://", "https://")):
        return source_url
    return urljoin(root_url.rstrip("/") + "/", source_url.lstrip("/"))


def _fetch_options(settings: dict[str, str], root_url: str) -> dict[str, str | None]:
    return {
        "proxy": (settings.get("crawl.proxy") or "").strip() or None,
        "referer": (settings.get("crawl.referer") or "").strip()
        or (f"{root_url.rstrip('/')}/" if root_url else None),
        "cookie": (settings.get("crawl.cookie") or "").strip() or None,
        "user_agent": (settings.get("crawl.user_agent") or "").strip() or None,
    }


@router.get("/cover/{fanhao}", response_class=FileResponse)
async def get_cover(
    fanhao: str,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> FileResponse:
    """Serve a cached cover, downloading it through the configured proxy on a miss."""
    item = await db.scalar(select(Item).where(Item.fanhao == fanhao.strip().upper()))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")

    cache: CoverCache | None = getattr(request.app.state, "cover_cache", None)
    if cache is None:
        cache = CoverCache()

    cached = cache.get_cached(item.fanhao)
    if cached is not None:
        return _file_response(cached, detect_cached_media_type(cached))

    if not item.cover_img_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item has no cover")

    settings = await load_app_settings(db)
    root_url = (settings.get("crawl.root_url") or "").strip()
    source_url = _resolve_source_url(item.cover_img_url, root_url)
    try:
        path = await cache.ensure(
            item.fanhao,
            source_url,
            **_fetch_options(settings, root_url),  # type: ignore[arg-type]
        )
    except Exception as exc:  # noqa: BLE001 - surface as a gateway error
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to fetch cover image",
        ) from exc

    return _file_response(path, detect_cached_media_type(path))


@router.get("/sample/{fanhao}/{index}", response_class=FileResponse)
async def get_sample(
    fanhao: str,
    index: int,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> FileResponse:
    """Serve a cached sample image, downloading it through the configured proxy."""
    if index < 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sample not found")

    item = await db.scalar(select(Item).where(Item.fanhao == fanhao.strip().upper()))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")

    samples = parse_sample_images(item.sample_images_json)
    if index >= len(samples):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sample not found")

    cache: CoverCache | None = getattr(request.app.state, "cover_cache", None)
    if cache is None:
        cache = CoverCache()

    cached = cache.get_cached_sample(item.fanhao, index)
    if cached is not None:
        return _file_response(cached, detect_cached_media_type(cached))

    settings = await load_app_settings(db)
    root_url = (settings.get("crawl.root_url") or "").strip()
    source_url = _resolve_source_url(samples[index], root_url)
    try:
        path = await cache.ensure_sample(
            item.fanhao,
            index,
            source_url,
            **_fetch_options(settings, root_url),  # type: ignore[arg-type]
        )
    except Exception as exc:  # noqa: BLE001 - surface as a gateway error
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to fetch sample image",
        ) from exc

    return _file_response(path, detect_cached_media_type(path))
