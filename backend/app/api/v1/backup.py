"""Hot database backup and ratings export endpoints."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from starlette.background import BackgroundTask

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.models import Item, ItemRate, RateType
from app.services.presenters import load_item_tags

router = APIRouter(prefix="/backup", tags=["backup"])

CSV_HEADERS = (
    "fanhao",
    "title",
    "rate_type",
    "rate_value",
    "score",
    "rated_at",
    "tags",
)


def _remove_file(path: str) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:  # pragma: no cover - best-effort cleanup
        pass


def _copy_sqlite(source_path: Path, target_path: Path) -> None:
    """Create a consistent copy while the application keeps using the DB."""
    source = sqlite3.connect(str(source_path))
    try:
        target = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


@router.get("/sqlite")
async def backup_sqlite(_user: CurrentUser) -> FileResponse:
    """Download a consistent hot copy of the SQLite database."""
    db_path = get_settings().db_path
    if not db_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database file not found",
        )

    fd, temp_name = tempfile.mkstemp(prefix="bustag-backup-", suffix=".db")
    os.close(fd)
    Path(temp_name).unlink(missing_ok=True)
    try:
        # sqlite3 creates the destination file itself via the online backup API.
        await asyncio.to_thread(_copy_sqlite, db_path, Path(temp_name))
    except Exception as exc:  # noqa: BLE001 - report a useful API error
        _remove_file(temp_name)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create database backup: {exc}",
        ) from exc

    filename = f"bustag-backup-{datetime.now():%Y%m%d-%H%M%S}.db"
    return FileResponse(
        temp_name,
        media_type="application/octet-stream",
        filename=filename,
        background=BackgroundTask(_remove_file, temp_name),
    )


async def _rating_rows(db: DbSession) -> list[dict[str, object]]:
    rows = (
        await db.execute(
            select(
                Item.id,
                Item.fanhao,
                Item.title,
                ItemRate.rate_type,
                ItemRate.rate_value,
                ItemRate.score,
                ItemRate.rated_at,
            )
            .join(ItemRate, ItemRate.item_id == Item.id)
            .where(
                ItemRate.rate_type.in_(
                    [int(RateType.USER_RATE), int(RateType.SYSTEM_RATE)]
                )
            )
            .order_by(ItemRate.rated_at.desc(), Item.id)
        )
    ).all()

    tags_by_item = await load_item_tags(db, sorted({row.id for row in rows}))
    return [
        {
            "fanhao": row.fanhao,
            "title": row.title,
            "rate_type": row.rate_type,
            "rate_value": row.rate_value,
            "score": row.score,
            "rated_at": row.rated_at.isoformat() if row.rated_at else None,
            "tags": ",".join(
                sorted(f"{tag.type_}:{tag.value}" for tag in tags_by_item.get(row.id, []))
            ),
        }
        for row in rows
    ]


@router.get("/ratings")
async def export_ratings(
    _user: CurrentUser,
    db: DbSession,
    format: Literal["csv", "json"] = Query(default="csv"),
) -> Response:
    """Export user ratings and system recommendations as CSV or JSON."""
    records = await _rating_rows(db)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    if format == "json":
        payload = json.dumps(records, ensure_ascii=False, indent=2)
        return Response(
            content=payload,
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="bustag-ratings-{timestamp}.json"'
                )
            },
        )

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_HEADERS)
    writer.writeheader()
    for record in records:
        writer.writerow(
            {
                key: "" if record.get(key) is None else record.get(key)
                for key in CSV_HEADERS
            }
        )
    return Response(
        content="﻿" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="bustag-ratings-{timestamp}.csv"'
            )
        },
    )


__all__ = ["router"]
