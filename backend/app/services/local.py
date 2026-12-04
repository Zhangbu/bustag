"""Local media scanning and fanhao import helpers."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.crawler.base import FANHAO_PATTERN
from app.models import Item, ItemRate, LocalItem, RateType, RateValue
from app.models.base import utcnow

FANHAO_FULL_RE = re.compile(rf"^{FANHAO_PATTERN}$")
FANHAO_SEARCH_RE = re.compile(FANHAO_PATTERN)
DEFAULT_VIDEO_EXTENSIONS = (".mp4", ".mkv", ".avi", ".wmv", ".mov", ".ts")


@dataclass(slots=True)
class FanhaoEntry:
    fanhao: str
    path: str | None = None


@dataclass(slots=True)
class ScannedFile:
    fanhao: str
    path: str
    size: int | None


@dataclass
class FanhaoImportResult:
    imported: int = 0
    local_items_created: int = 0
    local_items_updated: int = 0
    placeholders_created: int = 0
    liked: int = 0
    invalid_lines: list[str] = field(default_factory=list)
    missing_fanhaos: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "imported": self.imported,
            "local_items_created": self.local_items_created,
            "local_items_updated": self.local_items_updated,
            "placeholders_created": self.placeholders_created,
            "liked": self.liked,
            "invalid_lines": self.invalid_lines,
            "missing_fanhaos": self.missing_fanhaos,
        }


def extract_fanhao(filename: str) -> str | None:
    """Extract the first fanhao-like token from a filename."""
    stem = Path(filename).stem.upper()
    match = FANHAO_SEARCH_RE.search(stem)
    return match.group(0) if match else None


def parse_fanhao_text(text: str) -> tuple[list[FanhaoEntry], list[str]]:
    """Parse ``FANHAO`` or ``FANHAO,PATH`` lines.

    Blank lines and ``#`` comments are ignored. Duplicate fanhaos keep the
    first non-empty path seen.
    """
    entries: list[FanhaoEntry] = []
    invalid: list[str] = []
    by_fanhao: dict[str, FanhaoEntry] = {}

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "," in line:
            raw_fanhao, raw_path = line.split(",", 1)
            fanhao = raw_fanhao.strip().upper()
            path = raw_path.strip() or None
        else:
            fanhao = line.upper()
            path = None

        if not FANHAO_FULL_RE.fullmatch(fanhao):
            invalid.append(raw_line.strip())
            continue

        entry = by_fanhao.get(fanhao)
        if entry is None:
            entry = FanhaoEntry(fanhao=fanhao, path=path)
            by_fanhao[fanhao] = entry
            entries.append(entry)
        elif path and not entry.path:
            entry.path = path

    return entries, invalid


def normalize_extensions(extensions: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    if not extensions:
        return DEFAULT_VIDEO_EXTENSIONS
    normalized: list[str] = []
    for extension in extensions:
        value = extension.strip().lower()
        if not value:
            continue
        if not value.startswith("."):
            value = f".{value}"
        normalized.append(value)
    return tuple(dict.fromkeys(normalized)) or DEFAULT_VIDEO_EXTENSIONS


def scan_directory(root_path: str | Path, extensions: list[str] | tuple[str, ...] | None = None) -> list[ScannedFile]:
    """Recursively scan *root_path* for video files containing a fanhao."""
    root = Path(root_path).expanduser()
    if not root.exists():
        raise FileNotFoundError(f"Directory not found: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")

    allowed = normalize_extensions(extensions)
    results: list[ScannedFile] = []
    for current_root, _dirs, files in os.walk(root):
        for filename in files:
            suffix = Path(filename).suffix.lower()
            if suffix not in allowed:
                continue
            fanhao = extract_fanhao(filename)
            if fanhao is None:
                continue
            full_path = Path(current_root) / filename
            try:
                size = full_path.stat().st_size
            except OSError:
                size = None
            results.append(ScannedFile(fanhao=fanhao, path=str(full_path), size=size))
    return results


async def get_or_create_item(session: AsyncSession, fanhao: str) -> tuple[Item, bool]:
    """Return the item for *fanhao*, creating a local placeholder if needed."""
    normalized = fanhao.strip().upper()
    item = await session.scalar(select(Item).where(Item.fanhao == normalized))
    if item is not None:
        return item, False

    item = Item(
        fanhao=normalized,
        title=normalized,
        url=f"local://{normalized}",
        series_prefix=normalized.split("-", 1)[0] if "-" in normalized else normalized,
        source_site="local",
        meta_json=None,
    )
    session.add(item)
    await session.flush()
    return item, True


async def upsert_local_item(
    session: AsyncSession,
    item: Item,
    path: str,
    size: int | None = None,
) -> tuple[LocalItem, bool]:
    """Create or update the local file row for *item*."""
    local = await session.scalar(select(LocalItem).where(LocalItem.item_id == item.id))
    if local is None:
        local = LocalItem(item_id=item.id, path=path, size=size, add_date=utcnow())
        session.add(local)
        return local, True

    local.path = path
    if size is not None:
        local.size = size
    return local, False


async def ensure_like(session: AsyncSession, item: Item) -> bool:
    """Mark *item* as liked by the user (idempotent)."""
    rate = await session.scalar(select(ItemRate).where(ItemRate.item_id == item.id))
    if rate is None:
        session.add(
            ItemRate(
                item_id=item.id,
                rate_type=int(RateType.USER_RATE),
                rate_value=int(RateValue.LIKE),
                rated_at=utcnow(),
            )
        )
        return True

    rate.rate_type = int(RateType.USER_RATE)
    rate.rate_value = int(RateValue.LIKE)
    rate.rated_at = utcnow()
    return True


async def import_fanhao_entries(
    session: AsyncSession,
    text: str,
    *,
    tag_like: bool = False,
) -> FanhaoImportResult:
    """Import fanhao/path lines, creating placeholders and local rows."""
    entries, invalid = parse_fanhao_text(text)
    result = FanhaoImportResult(invalid_lines=invalid)

    for entry in entries:
        item, created = await get_or_create_item(session, entry.fanhao)
        if created:
            result.placeholders_created += 1
            result.missing_fanhaos.append(entry.fanhao)

        if entry.path:
            _local, local_created = await upsert_local_item(session, item, entry.path)
            if local_created:
                result.local_items_created += 1
            else:
                result.local_items_updated += 1

        if tag_like:
            await ensure_like(session, item)
            result.liked += 1

        result.imported += 1

    await session.commit()
    return result


async def import_scanned_files(
    session: AsyncSession,
    files: list[ScannedFile],
    *,
    progress: object | None = None,
    total: int | None = None,
) -> dict[str, int]:
    """Persist scanned local files, creating items as needed."""
    created_local = 0
    updated_local = 0
    placeholders = 0

    for index, scanned in enumerate(files, start=1):
        item, item_created = await get_or_create_item(session, scanned.fanhao)
        if item_created:
            placeholders += 1
        _local, local_created = await upsert_local_item(session, item, scanned.path, scanned.size)
        if local_created:
            created_local += 1
        else:
            updated_local += 1
        # Commit before reporting progress: TaskContext.update writes to the
        # task_jobs table from another session, and holding the SQLite write
        # lock here would make that update wait for the busy timeout.
        await session.commit()
        if progress is not None and hasattr(progress, "update"):
            await progress.update(
                progress=index,
                total=total or len(files),
                message=f"Scanned {scanned.fanhao}",
            )

    await session.commit()
    return {
        "imported": len(files),
        "local_items_created": created_local,
        "local_items_updated": updated_local,
        "placeholders_created": placeholders,
    }


__all__ = [
    "DEFAULT_VIDEO_EXTENSIONS",
    "FanhaoEntry",
    "FanhaoImportResult",
    "ScannedFile",
    "ensure_like",
    "extract_fanhao",
    "get_or_create_item",
    "import_fanhao_entries",
    "import_scanned_files",
    "normalize_extensions",
    "parse_fanhao_text",
    "scan_directory",
    "upsert_local_item",
]
