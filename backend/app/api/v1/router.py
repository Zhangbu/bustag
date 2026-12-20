"""Aggregated API v1 router."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import DbSession
from app.api.v1 import (
    ai,
    auth,
    backup,
    collections,
    crawl,
    external,
    items,
    local,
    media,
    ml,
    notifications,
    ratings,
    rules,
    settings,
    stats,
    subscriptions,
    system,
    tasks,
)
from app.core.config import get_settings
from app.schemas.auth import HealthResponse

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(items.router)
api_router.include_router(items.tags_router)
api_router.include_router(ratings.router)
api_router.include_router(crawl.router)
api_router.include_router(rules.router)
api_router.include_router(local.router)
api_router.include_router(settings.router)
api_router.include_router(stats.router)
api_router.include_router(media.router)
api_router.include_router(ml.router)
api_router.include_router(tasks.router)
api_router.include_router(notifications.router)
api_router.include_router(backup.router)
api_router.include_router(collections.router)
api_router.include_router(subscriptions.router)
api_router.include_router(external.router)
api_router.include_router(ai.router)
api_router.include_router(system.router)


@api_router.get("/health", response_model=HealthResponse, tags=["system"])
async def health(db: DbSession) -> HealthResponse | JSONResponse:
    """Liveness/readiness probe including a database round-trip."""
    settings_ = get_settings()
    try:
        await db.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - only on broken database
        return JSONResponse(
            status_code=503,
            content={
                "status": "degraded",
                "version": settings_.app_version,
                "database": "error",
            },
        )
    return HealthResponse(status="ok", version=settings_.app_version, database="ok")


__all__ = ["api_router"]
