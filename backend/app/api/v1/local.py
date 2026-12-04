"""Local media library endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.api.v1.tasks import get_task_manager
from app.core.config import get_settings
from app.models import Item, LocalItem
from app.models.base import utcnow
from app.schemas.crawl import CrawlJobResponse
from app.schemas.local import (
    ImportFanhaosRequest,
    ImportFanhaosResponse,
    LocalListItem,
    LocalListResponse,
    PlaybackResponse,
    ScanRequest,
)
from app.services.local import import_fanhao_entries
from app.services.presenters import (
    build_item_read,
    load_item_rates,
    load_item_tags,
    pagination,
)
from app.services.settings import load_app_settings

router = APIRouter(prefix="/local", tags=["local"])


@router.get("", response_model=LocalListResponse)
async def list_local(
    _user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> LocalListResponse:
    """Paginated local media list with associated item metadata."""
    total = await db.scalar(select(func.count()).select_from(LocalItem)) or 0
    rows = (
        await db.execute(
            select(LocalItem, Item)
            .join(Item, Item.id == LocalItem.item_id)
            .order_by(LocalItem.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()

    item_ids = [item.id for _local, item in rows]
    tags = await load_item_tags(db, item_ids)
    rates = await load_item_rates(db, item_ids)

    items = []
    for local, item in rows:
        items.append(
            LocalListItem(
                id=local.id,
                path=local.path,
                size=local.size,
                add_date=local.add_date,
                last_view_date=local.last_view_date,
                view_times=local.view_times,
                item=build_item_read(
                    item,
                    tags=tags.get(item.id, []),
                    rate=rates.get(item.id),
                    local=local,
                ),
            )
        )

    return LocalListResponse(items=items, **pagination(total, page, page_size))


@router.post("/import-fanhaos", response_model=ImportFanhaosResponse)
async def import_fanhaos(
    payload: ImportFanhaosRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> ImportFanhaosResponse:
    """Import ``FANHAO`` / ``FANHAO,PATH`` lines and queue a crawl for gaps."""
    result = await import_fanhao_entries(db, payload.text, tag_like=payload.tag_like)

    job_id: int | None = None
    if result.missing_fanhaos:
        settings = await load_app_settings(db)
        root_url = (settings.get("crawl.root_url") or "").strip()
        if root_url:
            manager = get_task_manager(request)
            job_id = await manager.submit(
                "crawl",
                {"root_url": root_url, "fanhaos": result.missing_fanhaos},
            )

    return ImportFanhaosResponse(**result.as_dict(), job_id=job_id)


@router.post("/scan", response_model=CrawlJobResponse)
async def scan_local(
    payload: ScanRequest,
    request: Request,
    _user: CurrentUser,
) -> CrawlJobResponse:
    """Queue a background local directory scan."""
    root = Path(payload.root_path).expanduser()
    if not root.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Directory not found")
    if not root.is_dir():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="root_path is not a directory",
        )

    manager = get_task_manager(request)
    job_id = await manager.submit(
        "local_scan",
        {
            "root_path": str(root),
            "extensions": payload.extensions,
        },
    )
    return CrawlJobResponse(job_id=job_id)


@router.post("/import-db", response_model=CrawlJobResponse)
async def import_legacy_database(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
    file: UploadFile = File(...),
) -> CrawlJobResponse:
    """Upload a legacy ``bus.db`` and queue the migration job."""
    settings_dir = get_settings().data_dir
    upload_dir = settings_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    destination = upload_dir / f"legacy-{uuid.uuid4().hex}.db"

    try:
        with destination.open("wb") as handle:
            while chunk := await file.read(1024 * 1024):
                handle.write(chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    manager = get_task_manager(request)
    try:
        job_id = await manager.submit("import_db", {"path": str(destination)})
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    return CrawlJobResponse(job_id=job_id)


@router.post("/{local_id}/play", response_model=PlaybackResponse)
async def record_play(local_id: int, _user: CurrentUser, db: DbSession) -> PlaybackResponse:
    """Record a playback and return the local file path (no redirects)."""
    local = await db.get(LocalItem, local_id)
    if local is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Local item not found")
    item = await db.get(Item, local.item_id)

    local.view_times += 1
    local.last_view_date = utcnow()
    await db.commit()
    await db.refresh(local)

    return PlaybackResponse(
        local_id=local.id,
        item_id=local.item_id,
        fanhao=item.fanhao if item is not None else "",
        path=local.path,
        view_times=local.view_times,
        last_view_date=local.last_view_date,
    )
