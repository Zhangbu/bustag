"""Dynamic application settings API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request, status

from app.api.deps import CurrentUser, DbSession
from app.services.settings import load_app_settings, mask_settings, save_app_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=dict[str, str])
async def read_settings(_user: CurrentUser, db: DbSession) -> dict[str, str]:
    """Return defaults merged with stored settings; secrets are masked."""
    return mask_settings(await load_app_settings(db))


@router.put("", response_model=dict[str, str])
async def update_settings(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
    payload: dict[str, Any] = Body(...),
) -> dict[str, str]:
    """Update one or more settings.

    Accepts either a flat mapping (``{"crawl.count": 50}``) or a wrapped
    mapping (``{"settings": {...}}``). Masked secrets (``"***"``) are ignored.
    """
    values = payload
    if set(payload) == {"settings"} and isinstance(payload["settings"], dict):
        values = payload["settings"]

    try:
        merged = await save_app_settings(db, values)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        await scheduler.reload()

    return mask_settings(merged)
