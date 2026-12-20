"""Shared ORM -> API schema conversion helpers."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CollectionItem,
    Item,
    ItemMagnet,
    ItemNote,
    ItemRate,
    ItemTag,
    LocalItem,
    Tag,
)
from app.schemas.item import (
    ItemDetail,
    ItemMagnetRead,
    ItemRead,
    LocalInfo,
    RateRead,
    TagRead,
)


def parse_explain(raw: str | None) -> list[dict[str, Any]]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    if isinstance(parsed, dict):
        return [parsed]
    return []


def rate_to_read(rate: ItemRate | None) -> RateRead | None:
    if rate is None:
        return None
    return RateRead(
        rate_type=rate.rate_type,
        rate_value=rate.rate_value,
        strength=int(rate.strength or 1),
        score=rate.score,
        explain=parse_explain(rate.explain_json),
        model_version_id=rate.model_version_id,
        rated_at=rate.rated_at,
    )


def tag_to_read(tag: Tag) -> TagRead:
    return TagRead(id=tag.id, type=tag.type_, value=tag.value, url=tag.url)


async def load_item_tags(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, list[Tag]]:
    if not item_ids:
        return {}
    rows = await session.execute(
        select(ItemTag.item_id, Tag)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(ItemTag.item_id.in_(item_ids))
    )
    mapping: dict[int, list[Tag]] = defaultdict(list)
    for item_id, tag in rows.all():
        mapping[item_id].append(tag)
    return mapping


async def load_item_rates(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, ItemRate]:
    if not item_ids:
        return {}
    rates = (await session.scalars(select(ItemRate).where(ItemRate.item_id.in_(item_ids)))).all()
    return {rate.item_id: rate for rate in rates}


def parse_sample_images(raw: str | None) -> list[str]:
    """Decode the ``sample_images_json`` column into a list of URLs."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(value) for value in parsed if isinstance(value, str) and value]


async def load_item_magnets(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, list[ItemMagnet]]:
    if not item_ids:
        return {}
    rows = (
        await session.scalars(
            select(ItemMagnet)
            .where(ItemMagnet.item_id.in_(item_ids))
            .order_by(ItemMagnet.id)
        )
    ).all()
    mapping: dict[int, list[ItemMagnet]] = defaultdict(list)
    for magnet in rows:
        mapping[magnet.item_id].append(magnet)
    return mapping


async def load_local_items(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, LocalItem]:
    if not item_ids:
        return {}
    rows = (await session.scalars(select(LocalItem).where(LocalItem.item_id.in_(item_ids)))).all()
    return {row.item_id: row for row in rows}


def local_to_info(local: LocalItem | None) -> LocalInfo | None:
    if local is None:
        return None
    return LocalInfo(
        id=local.id,
        path=local.path,
        size=local.size,
        view_times=local.view_times,
        last_view_date=local.last_view_date,
    )


def parse_custom_tags(raw: str | None) -> list[str]:
    """Decode the ``custom_tags_json`` column into a list of strings."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(value) for value in parsed if isinstance(value, str) and value]


async def load_item_notes(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, ItemNote]:
    if not item_ids:
        return {}
    notes = (
        await session.scalars(select(ItemNote).where(ItemNote.item_id.in_(item_ids)))
    ).all()
    return {note.item_id: note for note in notes}


async def load_item_collection_ids(
    session: AsyncSession,
    item_ids: list[int],
) -> dict[int, list[int]]:
    """Return the collection ids each item belongs to, in one batch query."""
    if not item_ids:
        return {}
    rows = (
        await session.execute(
            select(CollectionItem.item_id, CollectionItem.collection_id)
            .where(CollectionItem.item_id.in_(item_ids))
            .order_by(CollectionItem.id.asc())
        )
    ).all()
    mapping: dict[int, list[int]] = defaultdict(list)
    for item_id, collection_id in rows:
        mapping[item_id].append(collection_id)
    return mapping


def build_item_read(
    item: Item,
    *,
    tags: list[Tag] | None = None,
    rate: ItemRate | None = None,
    local: LocalItem | None = None,
    whitelisted: bool = False,
) -> ItemRead:
    tags = tags or []
    tags_map: dict[str, list[str]] = defaultdict(list)
    for tag in tags:
        tags_map[tag.type_].append(tag.value)

    rate_schema = rate_to_read(rate)
    return ItemRead(
        id=item.id,
        fanhao=item.fanhao,
        title=item.title,
        url=item.url,
        release_date=item.release_date,
        length_minutes=item.length_minutes,
        series_prefix=item.series_prefix,
        cover_img_url=item.cover_img_url,
        source_site=item.source_site,
        add_date=item.add_date,
        tags=dict(tags_map),
        tag_details=[tag_to_read(tag) for tag in tags],
        rate=rate_schema,
        local=local_to_info(local),
        score=rate.score if rate else None,
        explain=rate_schema.explain if rate_schema else [],
        whitelisted=whitelisted,
        strength=int(rate.strength or 1) if rate is not None else 1,
        sample_image_count=len(parse_sample_images(item.sample_images_json)),
    )


def build_item_detail(
    item: Item,
    *,
    tags: list[Tag] | None = None,
    rate: ItemRate | None = None,
    local: LocalItem | None = None,
    whitelisted: bool = False,
    magnets: list[ItemMagnet] | None = None,
    note: ItemNote | None = None,
    collection_ids: list[int] | None = None,
) -> ItemDetail:
    base = build_item_read(item, tags=tags, rate=rate, local=local, whitelisted=whitelisted)
    meta: dict[str, Any] = {}
    if item.meta_json:
        try:
            parsed = json.loads(item.meta_json)
            if isinstance(parsed, dict):
                meta = parsed
        except (TypeError, ValueError):
            meta = {}
    return ItemDetail(
        **base.model_dump(),
        meta=meta,
        meta_json=item.meta_json,
        cover_local_path=item.cover_local_path,
        magnets=[ItemMagnetRead.model_validate(magnet) for magnet in magnets or []],
        sample_images=parse_sample_images(item.sample_images_json),
        note=note.note if note is not None else "",
        custom_tags=parse_custom_tags(note.custom_tags_json) if note is not None else [],
        collection_ids=list(collection_ids or []),
    )


def pagination(total: int, page: int, page_size: int) -> dict[str, int]:
    pages = (total + page_size - 1) // page_size if total else 0
    return {"total": total, "page": page, "page_size": page_size, "pages": pages}


__all__ = [
    "build_item_detail",
    "build_item_read",
    "load_item_collection_ids",
    "load_item_magnets",
    "load_item_notes",
    "load_item_rates",
    "load_item_tags",
    "load_local_items",
    "local_to_info",
    "pagination",
    "parse_custom_tags",
    "parse_explain",
    "parse_sample_images",
    "rate_to_read",
    "tag_to_read",
]
