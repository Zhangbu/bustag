"""Server self-maintenance: storage stats, cache pruning and task cleanup."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_engine
from app.core.logging import get_logger
from app.models import TaskJob, TaskStatus
from app.models.base import utcnow
from app.services.settings import as_int, load_app_settings

logger = get_logger("services.maintenance")

_TERMINAL_STATUSES = (TaskStatus.COMPLETED.value, TaskStatus.FAILED.value)


def _dir_stats(directory: Path) -> tuple[int, int]:
    """Return ``(file_count, total_bytes)`` for files under *directory*."""
    if not directory.is_dir():
        return 0, 0
    count = 0
    total = 0
    for path in directory.rglob("*"):
        try:
            if path.is_file():
                count += 1
                total += path.stat().st_size
        except OSError:
            continue
    return count, total


async def get_storage_stats(session: AsyncSession, data_dir: Path) -> dict[str, Any]:
    """Collect database, image cache and task-log storage statistics."""
    data_path = Path(data_dir)
    db_path = data_path / get_settings().db_filename
    try:
        database_bytes = db_path.stat().st_size if db_path.is_file() else 0
    except OSError:
        database_bytes = 0

    covers_dir = data_path / "cache" / "covers"
    samples_dir = data_path / "cache" / "samples"
    cover_count, cover_bytes = _dir_stats(covers_dir)
    sample_count, sample_bytes = _dir_stats(samples_dir)
    task_count = int(await session.scalar(select(func.count()).select_from(TaskJob)) or 0)

    return {
        "data_dir": str(data_path),
        "database_bytes": database_bytes,
        "cover_cache_count": cover_count,
        "cover_cache_bytes": cover_bytes,
        "sample_cache_count": sample_count,
        "sample_cache_bytes": sample_bytes,
        "cache_total_bytes": cover_bytes + sample_bytes,
        "task_count": task_count,
        "total_bytes": database_bytes + cover_bytes + sample_bytes,
    }


def prune_image_cache(dirs: list[Path], max_bytes: int) -> dict[str, Any]:
    """LRU-evict cached images until total size is below 90% of *max_bytes*."""
    files: list[tuple[float, int, Path]] = []
    total_bytes = 0
    for directory in dirs:
        path = Path(directory)
        if not path.is_dir():
            continue
        for candidate in path.rglob("*"):
            try:
                if not candidate.is_file():
                    continue
                stat = candidate.stat()
            except OSError:
                continue
            files.append((stat.st_mtime, stat.st_size, candidate))
            total_bytes += stat.st_size

    result: dict[str, Any] = {
        "removed": 0,
        "removed_bytes": 0,
        "remaining_bytes": total_bytes,
        "remaining_files": len(files),
        "limit_bytes": max(0, int(max_bytes)),
    }
    if max_bytes <= 0 or total_bytes <= max_bytes:
        return result

    target_bytes = int(max_bytes * 0.9)
    files.sort(key=lambda entry: entry[0])
    for _mtime, size, candidate in files:
        if total_bytes <= target_bytes:
            break
        try:
            candidate.unlink()
        except OSError:
            continue
        total_bytes -= size
        result["removed"] += 1
        result["removed_bytes"] += size
        result["remaining_files"] -= 1

    result["remaining_bytes"] = max(0, total_bytes)
    logger.info(
        "Pruned image cache: removed %s files (%s bytes), remaining %s bytes",
        result["removed"],
        result["removed_bytes"],
        result["remaining_bytes"],
    )
    return result


async def prune_old_tasks(session: AsyncSession, retention_days: int) -> int:
    """Delete completed/failed task jobs older than *retention_days*."""
    days = max(1, int(retention_days))
    cutoff = utcnow() - timedelta(days=days)
    stmt = delete(TaskJob).where(
        TaskJob.status.in_(_TERMINAL_STATUSES),
        func.coalesce(TaskJob.finished_at, TaskJob.created_at) < cutoff,
    )
    result = await session.execute(stmt)
    await session.commit()
    return int(result.rowcount or 0)


async def run_maintenance(
    session: AsyncSession,
    data_dir: Path,
    *,
    vacuum: bool = False,
) -> dict[str, Any]:
    """Run cache pruning, old-task cleanup and SQLite optimize/vacuum."""
    settings = await load_app_settings(session)
    max_mb = max(1, as_int(settings.get("maintenance.cover_cache_max_mb"), 2048))
    retention_days = max(1, as_int(settings.get("maintenance.task_retention_days"), 30))

    data_path = Path(data_dir)
    cache_dirs = [data_path / "cache" / "covers", data_path / "cache" / "samples"]
    cache_result = prune_image_cache(cache_dirs, max_mb * 1024 * 1024)
    deleted_tasks = await prune_old_tasks(session, retention_days)

    await session.execute(text("PRAGMA optimize"))
    await session.commit()

    vacuumed = False
    if vacuum:
        try:
            engine = get_engine()
            async with engine.connect() as connection:
                await connection.execution_options(isolation_level="AUTOCOMMIT")
                await connection.execute(text("VACUUM"))
            vacuumed = True
        except Exception:  # noqa: BLE001 - VACUUM is best-effort
            logger.warning("SQLite VACUUM failed", exc_info=True)

    stats = await get_storage_stats(session, data_path)
    return {
        "pruned_images": cache_result,
        "deleted_tasks": deleted_tasks,
        "optimized": True,
        "vacuumed": vacuumed,
        "storage": stats,
    }


__all__ = [
    "get_storage_stats",
    "prune_image_cache",
    "prune_old_tasks",
    "run_maintenance",
]
