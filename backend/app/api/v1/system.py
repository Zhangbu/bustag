"""System storage monitoring and maintenance API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.schemas.system import MaintenanceRequest, StorageStats
from app.services.maintenance import get_storage_stats, run_maintenance

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/storage", response_model=StorageStats)
async def storage_stats(_user: CurrentUser, db: DbSession) -> StorageStats:
    """Return database, image cache and task-log storage statistics."""
    data_dir = get_settings().data_dir
    return StorageStats(**await get_storage_stats(db, data_dir))


@router.post("/maintenance")
async def trigger_maintenance(
    _user: CurrentUser,
    db: DbSession,
    payload: MaintenanceRequest | None = Body(default=None),
) -> dict[str, Any]:
    """Run cache pruning, old-task cleanup and SQLite optimize (optional VACUUM)."""
    request = payload or MaintenanceRequest()
    data_dir = get_settings().data_dir
    return await run_maintenance(db, data_dir, vacuum=request.vacuum)


__all__ = ["router"]
