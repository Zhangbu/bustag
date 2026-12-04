"""Lossless migration from the v0.3 Peewee ``data/bus.db`` to the new schema.

The legacy database is only read (never modified); a consistent copy is created
next to it before migration. The import is idempotent: existing rows are left
untouched and re-running the migration only fills in missing data.

Both historical layouts are supported:

* ``item_tag.item_id`` / ``item_rate.item_id`` / ``local_item.item_id`` store
  the ``item.fanhao`` string (v0.3.0 layout), or
* they store the numeric ``item.id`` (early layout).

The misspelled ``rete_time`` column is also accepted alongside ``rate_time``.
"""

from __future__ import annotations

import asyncio
import configparser
import json
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.database import AsyncSessionLocal, build_engine
from app.core.logging import get_logger
from app.models import AppSetting, Item, ItemRate, ItemTag, LocalItem, Tag, User
from app.models.base import Base, utcnow

logger = get_logger("legacy_migration")

_LEGACY_SHA256_PREFIX = "sha256$"


@dataclass
class MigrationResult:
    """Summary of a legacy migration run."""

    legacy_db: str
    backup_path: str | None = None
    tables_detected: list[str] = field(default_factory=list)
    items_imported: int = 0
    items_skipped: int = 0
    tags_imported: int = 0
    tags_skipped: int = 0
    item_tags_imported: int = 0
    item_tags_skipped: int = 0
    rates_imported: int = 0
    rates_skipped: int = 0
    local_items_imported: int = 0
    local_items_skipped: int = 0
    users_imported: int = 0
    users_skipped: int = 0
    settings_imported: int = 0
    settings_skipped: int = 0
    reference_style: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            key: value for key, value in self.__dict__.items() if not key.startswith("_")
        }


# ---------------------------------------------------------------------------
# Legacy file reading
# ---------------------------------------------------------------------------
def _table_names(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row[0] for row in rows}


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f'PRAGMA table_info("{table}")')}


def _reference_style(connection: sqlite3.Connection, table: str, column: str) -> str:
    """Return ``"fanhao"`` for text references, ``"id"`` for integer references."""
    try:
        row = connection.execute(
            f'SELECT typeof("{column}") AS kind, COUNT(*) AS n FROM "{table}" '
            f'WHERE "{column}" IS NOT NULL GROUP BY kind ORDER BY n DESC LIMIT 1'
        ).fetchone()
    except sqlite3.DatabaseError:  # pragma: no cover - malformed legacy db
        row = None
    if row is not None and row[0] is not None:
        return "fanhao" if str(row[0]) == "text" else "id"

    for pragma_row in connection.execute(f'PRAGMA table_info("{table}")'):
        if pragma_row[1] == column:
            declared = (pragma_row[2] or "").upper()
            return "fanhao" if "CHAR" in declared or "TEXT" in declared else "id"
    return "id"


def _read_legacy_snapshot(path: Path) -> dict[str, Any]:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tables = _table_names(connection)
        snapshot: dict[str, Any] = {"tables": sorted(tables)}

        if "item" in tables:
            columns = _columns(connection, "item")
            meta_column = "meta_json" if "meta_json" in columns else "meta_info"
            snapshot["items"] = [
                dict(row)
                for row in connection.execute(
                    f'SELECT id, title, fanhao, url, release_date, add_date, "{meta_column}" AS meta '
                    "FROM item"
                )
            ]

        if "tag" in tables:
            snapshot["tags"] = [
                dict(row)
                for row in connection.execute('SELECT id, "type" AS type, value, url FROM tag')
            ]

        item_tag_table = "item_tag" if "item_tag" in tables else "item_tags" if "item_tags" in tables else None
        if item_tag_table:
            snapshot["item_tags"] = [
                dict(row)
                for row in connection.execute(f'SELECT item_id, tag_id FROM "{item_tag_table}"')
            ]
            snapshot["item_tag_table"] = item_tag_table

        if "item_rate" in tables:
            columns = _columns(connection, "item_rate")
            if "rete_time" in columns:
                time_column = "rete_time"
            elif "rate_time" in columns:
                time_column = "rate_time"
            elif "rated_at" in columns:
                time_column = "rated_at"
            else:
                time_column = None
            select_columns = ["item_id", "rate_type", "rate_value"]
            select_columns.append(f'"{time_column}" AS rated_at' if time_column else "NULL AS rated_at")
            if "score" in columns:
                select_columns.append("score")
            else:
                select_columns.append("NULL AS score")
            if "explain_json" in columns:
                select_columns.append("explain_json")
            else:
                select_columns.append("NULL AS explain_json")
            snapshot["item_rates"] = [
                dict(row)
                for row in connection.execute(
                    f'SELECT {", ".join(select_columns)} FROM item_rate'
                )
            ]

        if "local_item" in tables:
            snapshot["local_items"] = [
                dict(row)
                for row in connection.execute(
                    "SELECT item_id, path, size, add_date, last_view_date, view_times FROM local_item"
                )
            ]

        if "user" in tables:
            columns = _columns(connection, "user")
            admin_column = "is_admin" if "is_admin" in columns else "NULL AS is_admin"
            snapshot["users"] = [
                dict(row)
                for row in connection.execute(
                    f"SELECT username, password_hash, created_at, {admin_column} FROM user"
                )
            ]

        # Determine the reference style used by each association table.
        if "item_tags" in snapshot:
            snapshot["item_reference"] = _reference_style(connection, snapshot["item_tag_table"], "item_id")
        if "item_rates" in snapshot:
            snapshot["rate_reference"] = _reference_style(connection, "item_rate", "item_id")
        else:
            snapshot["rate_reference"] = None
        if "local_items" in snapshot:
            snapshot["local_reference"] = _reference_style(connection, "local_item", "item_id")
        else:
            snapshot["local_reference"] = None
        return snapshot
    finally:
        connection.close()


def _backup_sqlite(path: Path) -> Path:
    """Create a consistent backup copy of *path* and return its location."""
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    destination = path.with_name(f"{path.name}.bak-{timestamp}")
    counter = 1
    while destination.exists():
        destination = path.with_name(f"{path.name}.bak-{timestamp}-{counter}")
        counter += 1

    source = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    target = sqlite3.connect(destination)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return destination


def _read_legacy_config(path: Path) -> dict[str, str]:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # preserve key casing
    parser.read(path, encoding="utf-8")
    values: dict[str, str] = {}
    for section in parser.sections():
        for key, value in parser.items(section):
            values[f"{section.lower()}.{key.lower()}"] = value.strip()
    return values


# ---------------------------------------------------------------------------
# Value normalization
# ---------------------------------------------------------------------------
def _parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _parse_meta(raw: Any) -> dict[str, Any]:
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _legacy_item_key(value: Any, style: str) -> Any:
    if value is None:
        return None
    if style == "id":
        parsed = _parse_int(value)
        return parsed
    return str(value)


def _mark_legacy_hash(password_hash: str) -> str:
    """Annotate an old SHA-256 hash so the authenticator can recognize it."""
    if not password_hash:
        return password_hash
    if password_hash.startswith("$argon2") or password_hash.startswith(_LEGACY_SHA256_PREFIX):
        return password_hash
    return f"{_LEGACY_SHA256_PREFIX}{password_hash.lower()}"


@asynccontextmanager
async def _session_scope(
    target: AsyncSession | str | AsyncEngine | None,
) -> AsyncIterator[AsyncSession]:
    """Yield a session for a session/URL/engine/None target."""
    created_engine: AsyncEngine | None = None
    try:
        if isinstance(target, AsyncSession):
            yield target
            return

        if isinstance(target, str):
            url = target
            if "://" not in url:
                # Accept a plain filesystem path for convenience.
                target_path = Path(url).expanduser()
                target_path.parent.mkdir(parents=True, exist_ok=True)
                url = f"sqlite+aiosqlite:///{target_path.resolve().as_posix()}"
            created_engine = build_engine(url)
            async with created_engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(created_engine, class_=AsyncSession, expire_on_commit=False)
            async with factory() as session:
                yield session
            return

        if isinstance(target, AsyncEngine):
            factory = async_sessionmaker(target, class_=AsyncSession, expire_on_commit=False)
            async with factory() as session:
                yield session
            return

        async with AsyncSessionLocal() as session:
            yield session
    finally:
        if created_engine is not None:
            await created_engine.dispose()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
async def migrate_legacy_db(
    legacy_db_path: str | Path,
    target_session_or_url: AsyncSession | str | AsyncEngine | None = None,
    *,
    backup: bool = True,
    import_config: bool = True,
    config_path: str | Path | None = None,
) -> MigrationResult:
    """Migrate a legacy ``bus.db`` into the new schema.

    Parameters
    ----------
    legacy_db_path:
        Path to the old Peewee database (read-only).
    target_session_or_url:
        An open :class:`AsyncSession`, a SQLAlchemy async URL string, an engine,
        or ``None`` to use the application's default session factory.
    backup:
        Create a consistent ``*.bak-<timestamp>`` copy of the legacy file first.
    import_config:
        Also import the sibling ``config.ini`` into ``app_settings``.
    config_path:
        Explicit config path; defaults to ``<legacy_db_dir>/config.ini``.
    """
    path = Path(legacy_db_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"Legacy database not found: {path}")
    if not path.is_file():
        raise ValueError(f"Legacy database path is not a file: {path}")

    result = MigrationResult(legacy_db=str(path))

    if backup:
        backup_path = await asyncio.to_thread(_backup_sqlite, path)
        result.backup_path = str(backup_path)
        logger.info("Backed up legacy database to %s", backup_path)

    snapshot = await asyncio.to_thread(_read_legacy_snapshot, path)
    result.tables_detected = snapshot["tables"]
    result.reference_style = snapshot.get("rate_reference") or snapshot.get("local_reference")

    settings_values: dict[str, str] = {}
    if import_config:
        config_file = Path(config_path) if config_path else path.parent / "config.ini"
        if config_file.exists():
            settings_values = await asyncio.to_thread(_read_legacy_config, config_file)

    async with _session_scope(target_session_or_url) as session:
        await _import_items(session, snapshot, result)
        await _import_tags(session, snapshot, result)
        await _import_item_tags(session, snapshot, result)
        await _import_rates(session, snapshot, result)
        await _import_local_items(session, snapshot, result)
        await _import_users(session, snapshot, result)
        await _import_settings(session, settings_values, result)
        await session.commit()

    logger.info(
        "Legacy migration finished: items=%s tags=%s item_tags=%s rates=%s local=%s users=%s",
        result.items_imported,
        result.tags_imported,
        result.item_tags_imported,
        result.rates_imported,
        result.local_items_imported,
        result.users_imported,
    )
    return result


async def _import_items(session: AsyncSession, snapshot: dict[str, Any], result: MigrationResult) -> None:
    legacy_items = snapshot.get("items")
    if not legacy_items:
        return

    existing = (await session.scalars(select(Item))).all()
    by_fanhao = {item.fanhao: item for item in existing}
    urls = {item.url for item in existing}
    id_map: dict[int, str] = {}

    for row in legacy_items:
        fanhao = (row.get("fanhao") or "").strip()
        if not fanhao:
            continue
        id_map[row["id"]] = fanhao

        if fanhao in by_fanhao:
            result.items_skipped += 1
            continue

        url = (row.get("url") or "").strip()
        if url and url in urls:
            result.items_skipped += 1
            continue

        meta = _parse_meta(row.get("meta"))
        cover = meta.get("cover_img_url") or meta.get("cover")
        length = _parse_int(meta.get("length_minutes") or meta.get("length"))
        item = Item(
            fanhao=fanhao,
            title=(row.get("title") or fanhao).strip(),
            url=url or f"/{fanhao}",
            release_date=_parse_date(row.get("release_date")),
            length_minutes=length,
            series_prefix=fanhao.split("-", 1)[0] if "-" in fanhao else fanhao,
            cover_img_url=cover,
            source_site="javbus",
            meta_json=json.dumps(meta, ensure_ascii=False) if meta else None,
            add_date=_parse_datetime(row.get("add_date")) or utcnow(),
        )
        session.add(item)
        by_fanhao[fanhao] = item
        if url:
            urls.add(url)
        result.items_imported += 1

    await session.flush()
    snapshot["_item_by_fanhao"] = by_fanhao
    snapshot["_legacy_item_id_map"] = id_map


async def _import_tags(session: AsyncSession, snapshot: dict[str, Any], result: MigrationResult) -> None:
    legacy_tags = snapshot.get("tags")
    if not legacy_tags:
        return

    existing = (await session.scalars(select(Tag))).all()
    by_key = {(tag.type_, tag.value): tag for tag in existing}
    tag_id_map: dict[int, tuple[str, str]] = {}

    for row in legacy_tags:
        tag_type = (row.get("type") or "").strip()
        value = (row.get("value") or "").strip()
        if not tag_type or not value:
            continue
        key = (tag_type, value)
        tag_id_map[row["id"]] = key
        if key in by_key:
            result.tags_skipped += 1
            continue
        tag = Tag(type_=tag_type, value=value, url=(row.get("url") or "").strip() or None)
        session.add(tag)
        by_key[key] = tag
        result.tags_imported += 1

    await session.flush()
    snapshot["_tag_by_key"] = by_key
    snapshot["_legacy_tag_id_map"] = tag_id_map


def _resolve_item(
    reference: Any,
    style: str,
    snapshot: dict[str, Any],
) -> Item | None:
    by_fanhao = snapshot.get("_item_by_fanhao", {})
    key = _legacy_item_key(reference, style)
    if key is None:
        return None
    if style == "fanhao":
        return by_fanhao.get(key)
    fanhao = snapshot.get("_legacy_item_id_map", {}).get(key)
    return by_fanhao.get(fanhao) if fanhao else None


async def _import_item_tags(session: AsyncSession, snapshot: dict[str, Any], result: MigrationResult) -> None:
    legacy_rows = snapshot.get("item_tags")
    if not legacy_rows:
        return

    item_style = snapshot.get("item_reference", "fanhao")
    tag_map = snapshot.get("_legacy_tag_id_map", {})
    existing_pairs = {
        (row.item_id, row.tag_id) for row in (await session.scalars(select(ItemTag))).all()
    }

    for row in legacy_rows:
        item = _resolve_item(row.get("item_id"), item_style, snapshot)
        tag_key = tag_map.get(row.get("tag_id"))
        tag = snapshot.get("_tag_by_key", {}).get(tag_key) if tag_key else None
        if item is None or tag is None or item.id is None or tag.id is None:
            result.item_tags_skipped += 1
            continue
        pair = (item.id, tag.id)
        if pair in existing_pairs:
            result.item_tags_skipped += 1
            continue
        session.add(ItemTag(item_id=item.id, tag_id=tag.id))
        existing_pairs.add(pair)
        result.item_tags_imported += 1


async def _import_rates(session: AsyncSession, snapshot: dict[str, Any], result: MigrationResult) -> None:
    legacy_rows = snapshot.get("item_rates")
    if not legacy_rows:
        return

    style = snapshot.get("rate_reference") or "fanhao"
    rated_item_ids = set((await session.scalars(select(ItemRate.item_id))).all())

    for row in legacy_rows:
        item = _resolve_item(row.get("item_id"), style, snapshot)
        if item is None or item.id is None:
            result.rates_skipped += 1
            continue
        if item.id in rated_item_ids:
            result.rates_skipped += 1
            continue
        rate_type = _parse_int(row.get("rate_type"))
        rate_value = _parse_int(row.get("rate_value"))
        if rate_type is None or rate_value is None:
            result.rates_skipped += 1
            continue
        session.add(
            ItemRate(
                item_id=item.id,
                rate_type=rate_type,
                rate_value=rate_value,
                score=row.get("score"),
                explain_json=row.get("explain_json"),
                rated_at=_parse_datetime(row.get("rated_at")) or utcnow(),
            )
        )
        rated_item_ids.add(item.id)
        result.rates_imported += 1


async def _import_local_items(session: AsyncSession, snapshot: dict[str, Any], result: MigrationResult) -> None:
    legacy_rows = snapshot.get("local_items")
    if not legacy_rows:
        return

    style = snapshot.get("local_reference") or "fanhao"
    existing_ids = set((await session.scalars(select(LocalItem.item_id))).all())

    for row in legacy_rows:
        item = _resolve_item(row.get("item_id"), style, snapshot)
        if item is None or item.id is None or item.id in existing_ids:
            result.local_items_skipped += 1
            continue
        view_times = _parse_int(row.get("view_times")) or 0
        session.add(
            LocalItem(
                item_id=item.id,
                path=row.get("path"),
                size=_parse_int(row.get("size")),
                add_date=_parse_datetime(row.get("add_date")) or utcnow(),
                last_view_date=_parse_datetime(row.get("last_view_date")),
                view_times=view_times,
            )
        )
        existing_ids.add(item.id)
        result.local_items_imported += 1


async def _import_users(session: AsyncSession, snapshot: dict[str, Any], result: MigrationResult) -> None:
    legacy_rows = snapshot.get("users")
    if not legacy_rows:
        return

    existing = set((await session.scalars(select(User.username))).all())
    for row in legacy_rows:
        username = (row.get("username") or "").strip()
        if not username:
            continue
        if username in existing:
            result.users_skipped += 1
            continue
        is_admin = row.get("is_admin")
        session.add(
            User(
                username=username,
                password_hash=_mark_legacy_hash(row.get("password_hash") or ""),
                is_admin=True if is_admin is None else bool(is_admin),
                created_at=_parse_datetime(row.get("created_at")) or utcnow(),
            )
        )
        existing.add(username)
        result.users_imported += 1


async def _import_settings(
    session: AsyncSession,
    values: dict[str, str],
    result: MigrationResult,
) -> None:
    if not values:
        return
    existing = set((await session.scalars(select(AppSetting.key))).all())
    for key, value in values.items():
        if key in existing:
            result.settings_skipped += 1
            continue
        session.add(AppSetting(key=key, value=value))
        existing.add(key)
        result.settings_imported += 1


__all__ = ["MigrationResult", "migrate_legacy_db"]
