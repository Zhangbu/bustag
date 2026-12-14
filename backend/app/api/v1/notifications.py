"""Notification configuration test endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.deps import CurrentUser, DbSession
from app.schemas.notification import (
    NotificationResult,
    NotificationTestRequest,
    NotificationTestResponse,
)
from app.services.notifications import resolve_channels, send_notification
from app.services.settings import load_app_settings

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.post("/test", response_model=NotificationTestResponse)
async def test_notification(
    payload: NotificationTestRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> NotificationTestResponse:
    """Send a test message through every configured notification channel."""
    settings = await load_app_settings(db)
    transport = getattr(request.app.state, "http_transport", None)
    raw_results = await send_notification(
        settings,
        payload.title,
        payload.body,
        transport=transport,
    )
    results = [NotificationResult(**item) for item in raw_results]
    return NotificationTestResponse(
        ok=bool(results) and all(result.ok for result in results),
        results=results,
    )


@router.get("/channels", response_model=list[str])
async def notification_channels(_user: CurrentUser, db: DbSession) -> list[str]:
    """Return the channels that would currently receive a notification."""
    return resolve_channels(await load_app_settings(db))
