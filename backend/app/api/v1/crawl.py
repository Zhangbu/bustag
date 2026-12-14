"""Manual crawl triggers and proxy connectivity test."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import CurrentUser, DbSession
from app.api.v1.tasks import get_task_manager
from app.crawler.engine import probe_connection
from app.schemas.crawl import (
    CrawlJobResponse,
    CrawlRunRequest,
    FanhaoCrawlRequest,
    MirrorStatus,
    MirrorTestResponse,
    ProxyTestRequest,
    ProxyTestResponse,
)
from app.services.settings import as_int, load_app_settings, parse_mirror_urls

router = APIRouter(prefix="/crawl", tags=["crawl"])


def _root_url(settings: dict[str, str]) -> str:
    root_url = (settings.get("crawl.root_url") or "").strip()
    if not root_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="crawl.root_url is not configured",
        )
    return root_url


@router.post("/run", response_model=CrawlJobResponse)
async def run_crawl(
    payload: CrawlRunRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> CrawlJobResponse:
    """Queue a paged crawl job and return immediately."""
    settings = await load_app_settings(db)
    root_url = _root_url(settings)

    max_count = payload.max_count or as_int(settings.get("crawl.count"), 100)
    stop_after_existing = (
        payload.stop_after_existing
        if payload.stop_after_existing is not None
        else as_int(settings.get("crawl.stop_after_existing"), 0)
    )
    if payload.end_page is not None and payload.end_page < payload.start_page:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="end_page must be greater than or equal to start_page",
        )

    manager = get_task_manager(request)
    job_id = await manager.submit(
        "crawl",
        {
            "root_url": root_url,
            "start_page": payload.start_page,
            "end_page": payload.end_page,
            "max_count": max_count,
            "stop_after_existing": stop_after_existing,
        },
    )
    return CrawlJobResponse(job_id=job_id)


@router.post("/fanhaos", response_model=CrawlJobResponse)
async def crawl_fanhaos(
    payload: FanhaoCrawlRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> CrawlJobResponse:
    """Queue a targeted crawl for an explicit fanhao list."""
    settings = await load_app_settings(db)
    root_url = _root_url(settings)

    fanhaos = list(dict.fromkeys(item.strip().upper() for item in payload.fanhaos if item.strip()))
    if not fanhaos:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="fanhaos must contain at least one non-empty value",
        )

    manager = get_task_manager(request)
    job_id = await manager.submit("crawl", {"root_url": root_url, "fanhaos": fanhaos})
    return CrawlJobResponse(job_id=job_id)


@router.post("/test-proxy", response_model=ProxyTestResponse)
async def test_proxy(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
    payload: ProxyTestRequest | None = None,
) -> ProxyTestResponse:
    """Check connectivity through the configured proxy / to the target site."""
    settings = await load_app_settings(db)
    url = (payload.url if payload and payload.url else settings.get("crawl.root_url") or "").strip()
    if not url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No URL configured for the connectivity test",
        )

    proxy = (settings.get("crawl.proxy") or "").strip() or None
    transport = getattr(request.app.state, "http_transport", None)
    result = await probe_connection(url, proxy=proxy, transport=transport)
    return ProxyTestResponse(**result)


@router.post("/test-mirrors", response_model=MirrorTestResponse)
async def test_mirrors(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> MirrorTestResponse:
    """Probe the primary domain and every configured mirror concurrently."""
    settings = await load_app_settings(db)
    root_url = _root_url(settings)

    urls: list[str] = []
    for url in [root_url, *parse_mirror_urls(settings.get("crawl.mirror_urls"))]:
        normalized = url.strip().rstrip("/")
        if normalized and normalized not in urls:
            urls.append(normalized)

    proxy = (settings.get("crawl.proxy") or "").strip() or None
    transport = getattr(request.app.state, "http_transport", None)
    results = await asyncio.gather(
        *(probe_connection(url, proxy=proxy, transport=transport) for url in urls)
    )
    return MirrorTestResponse(
        mirrors=[
            MirrorStatus(
                url=str(result.get("url") or url),
                ok=bool(result.get("ok")),
                status_code=result.get("status_code"),
                latency_ms=result.get("latency_ms"),
                blocked=bool(result.get("blocked", False)),
                error=result.get("error"),
            )
            for url, result in zip(urls, results, strict=True)
        ]
    )
