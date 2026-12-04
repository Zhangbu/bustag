"""Manual crawl triggers and proxy connectivity test."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import CurrentUser, DbSession
from app.api.v1.tasks import get_task_manager
from app.crawler.engine import probe_connection
from app.schemas.crawl import (
    CrawlJobResponse,
    CrawlRunRequest,
    FanhaoCrawlRequest,
    ProxyTestRequest,
    ProxyTestResponse,
)
from app.services.settings import as_int, load_app_settings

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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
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
