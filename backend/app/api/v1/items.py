"""Item browsing, search, tagging lists and tag aggregation."""

from __future__ import annotations

import json
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.ml.similarity import find_similar_items
from app.models import (
    Item,
    ItemInteraction,
    ItemNote,
    ItemRate,
    ItemTag,
    PreferenceRule,
    RateType,
    RateValue,
    Tag,
)
from app.models.base import utcnow
from app.schemas.collection import ItemNoteRead, ItemNoteUpdate
from app.schemas.item import (
    ItemDetail,
    ItemRead,
    PaginatedItems,
    SimilarItemRead,
    SimilarItemsResponse,
    SkipResponse,
    TagAggregate,
    TagListResponse,
)
from app.services.presenters import (
    build_item_detail,
    build_item_read,
    load_item_collection_ids,
    load_item_magnets,
    load_item_notes,
    load_item_rates,
    load_item_tags,
    load_local_items,
    pagination,
    parse_custom_tags,
)

router = APIRouter(prefix="/items", tags=["items"])
tags_router = APIRouter(prefix="/tags", tags=["tags"])


def _rate_exists(rate_type: int, rate_value: int | None = None):
    query = (
        select(ItemRate.id)
        .where(
            ItemRate.item_id == Item.id,
            ItemRate.rate_type == rate_type,
        )
        .correlate(Item)
    )
    if rate_value is not None:
        query = query.where(ItemRate.rate_value == rate_value)
    return exists(query)


def _apply_rate_status(query, rate_status: str | None):
    if rate_status == "unrated":
        return query.where(~_rate_exists(int(RateType.USER_RATE)))
    if rate_status == "liked":
        return query.where(
            _rate_exists(int(RateType.USER_RATE), int(RateValue.LIKE))
        )
    if rate_status == "disliked":
        return query.where(
            _rate_exists(int(RateType.USER_RATE), int(RateValue.DISLIKE))
        )
    if rate_status == "rated":
        return query.where(_rate_exists(int(RateType.USER_RATE)))
    if rate_status == "recommended":
        return query.where(_rate_exists(int(RateType.SYSTEM_RATE)))
    return query


async def _enabled_rules(session: AsyncSession, rule_type: str) -> list[PreferenceRule]:
    return list(
        (
            await session.scalars(
                select(PreferenceRule).where(
                    PreferenceRule.rule_type == rule_type,
                    PreferenceRule.enabled.is_(True),
                )
            )
        ).all()
    )


def _blacklist_conditions(rules: list[PreferenceRule]) -> list:
    conditions = []
    for rule in rules:
        if rule.target_type == "series_prefix":
            conditions.append(Item.series_prefix == rule.target_value)
        else:
            conditions.append(
                exists(
                    select(ItemTag.id)
                    .join(Tag, Tag.id == ItemTag.tag_id)
                    .where(
                        ItemTag.item_id == Item.id,
                        Tag.type_ == rule.target_type,
                        Tag.value == rule.target_value,
                    )
                )
            )
    return conditions


async def _whitelisted_item_ids(session: AsyncSession, rules: list[PreferenceRule]) -> set[int]:
    ids: set[int] = set()
    series_values = [rule.target_value for rule in rules if rule.target_type == "series_prefix"]
    if series_values:
        ids.update(
            (await session.scalars(select(Item.id).where(Item.series_prefix.in_(series_values)))).all()
        )

    tag_rules = [rule for rule in rules if rule.target_type != "series_prefix"]
    if tag_rules:
        conditions = [
            and_(Tag.type_ == rule.target_type, Tag.value == rule.target_value)
            for rule in tag_rules
        ]
        ids.update(
            (
                await session.scalars(
                    select(ItemTag.item_id).join(Tag, Tag.id == ItemTag.tag_id).where(or_(*conditions))
                )
            ).all()
        )
    return ids


async def _collect_items(
    session: AsyncSession,
    items: list[Item],
    *,
    whitelisted_ids: set[int] | None = None,
) -> list[ItemRead]:
    item_ids = [item.id for item in items]
    tags = await load_item_tags(session, item_ids)
    rates = await load_item_rates(session, item_ids)
    locals_ = await load_local_items(session, item_ids)
    whitelisted_ids = whitelisted_ids or set()
    return [
        build_item_read(
            item,
            tags=tags.get(item.id, []),
            rate=rates.get(item.id),
            local=locals_.get(item.id),
            whitelisted=item.id in whitelisted_ids,
        )
        for item in items
    ]


@router.get("/recommendations", response_model=PaginatedItems)
async def recommendations(
    _user: CurrentUser,
    db: DbSession,
    like: int | None = Query(default=None, ge=0, le=1),
    min_score: float | None = Query(default=None, ge=0.0, le=1.0),
    sort: Literal["score", "id"] = Query(default="score"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> PaginatedItems:
    """System recommendations, with blacklist filtering and whitelist flags."""
    join_condition = ItemRate.item_id == Item.id
    conditions = [ItemRate.rate_type == int(RateType.SYSTEM_RATE)]
    if like is not None:
        conditions.append(ItemRate.rate_value == int(like))
    if min_score is not None:
        conditions.append(ItemRate.score >= min_score)

    blacklist = await _enabled_rules(db, "blacklist")
    blacklist_conditions = _blacklist_conditions(blacklist)

    count_query = (
        select(func.count(Item.id))
        .select_from(Item)
        .join(ItemRate, join_condition)
        .where(*conditions)
    )
    query = select(Item).join(ItemRate, join_condition).where(*conditions)
    if blacklist_conditions:
        blocked = or_(*blacklist_conditions)
        count_query = count_query.where(~blocked)
        query = query.where(~blocked)

    total = await db.scalar(count_query) or 0
    if sort == "id":
        query = query.order_by(Item.id.desc())
    else:
        query = query.order_by(ItemRate.score.desc(), Item.id.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    items = list((await db.scalars(query)).all())
    whitelist = await _enabled_rules(db, "whitelist")
    whitelisted_ids = await _whitelisted_item_ids(db, whitelist) if whitelist else set()
    serialized = await _collect_items(db, items, whitelisted_ids=whitelisted_ids)
    return PaginatedItems(
        items=serialized,
        **pagination(total, page, page_size),
    )


@router.get("/tagging", response_model=PaginatedItems)
async def tagging_items(
    _user: CurrentUser,
    db: DbSession,
    filter: Literal["unrated", "liked", "disliked"] = Query(default="unrated"),
    sort: Literal["latest", "uncertain"] = Query(default="latest"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> PaginatedItems:
    """Items for the fast-tagging page."""
    conditions = []
    if filter == "unrated":
        # "Unrated" means the user has not labelled the item yet; system
        # predictions may still exist and drive active-learning sorting.
        conditions.append(~_rate_exists(int(RateType.USER_RATE)))
    elif filter == "liked":
        conditions.append(_rate_exists(int(RateType.USER_RATE), int(RateValue.LIKE)))
    elif filter == "disliked":
        conditions.append(_rate_exists(int(RateType.USER_RATE), int(RateValue.DISLIKE)))

    count_query = select(func.count(Item.id)).select_from(Item)
    query = select(Item)
    for condition in conditions:
        count_query = count_query.where(condition)
        query = query.where(condition)

    if sort == "uncertain":
        # Active-learning placeholder: 0.5 is maximally uncertain, so sort by
        # distance from 0.5. Unscored items are pushed to the end.
        query = query.outerjoin(
            ItemRate,
            and_(
                ItemRate.item_id == Item.id,
                ItemRate.rate_type == int(RateType.SYSTEM_RATE),
            ),
        ).order_by(
            func.coalesce(func.abs(ItemRate.score - 0.5), 999.0).asc(),
            Item.id.desc(),
        )
    else:
        query = query.order_by(Item.id.desc())

    total = await db.scalar(count_query) or 0
    query = query.offset((page - 1) * page_size).limit(page_size)
    items = list((await db.scalars(query)).all())
    serialized = await _collect_items(db, items)
    return PaginatedItems(items=serialized, **pagination(total, page, page_size))


@router.get("", response_model=PaginatedItems)
async def search_items(
    _user: CurrentUser,
    db: DbSession,
    q: str | None = Query(default=None, max_length=200),
    tag_type: str | None = Query(default=None, max_length=64),
    tag_value: str | None = Query(default=None, max_length=255),
    series_prefix: str | None = Query(default=None, max_length=64),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    rate_status: Literal["unrated", "liked", "disliked", "rated", "recommended"] | None = Query(
        default=None
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> PaginatedItems:
    """Multi-dimensional search across items."""
    conditions = []
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(or_(Item.fanhao.ilike(pattern), Item.title.ilike(pattern)))
    if tag_type or tag_value:
        tag_query = (
            select(ItemTag.id)
            .join(Tag, Tag.id == ItemTag.tag_id)
            .where(ItemTag.item_id == Item.id)
        )
        if tag_type:
            tag_query = tag_query.where(Tag.type_ == tag_type)
        if tag_value:
            tag_query = tag_query.where(Tag.value == tag_value)
        conditions.append(exists(tag_query))
    if series_prefix:
        conditions.append(Item.series_prefix == series_prefix)
    if date_from is not None:
        conditions.append(Item.release_date >= date_from)
    if date_to is not None:
        conditions.append(Item.release_date <= date_to)

    count_query = select(func.count(Item.id)).select_from(Item)
    query = select(Item)
    for condition in conditions:
        count_query = count_query.where(condition)
        query = query.where(condition)

    query = _apply_rate_status(query, rate_status)
    count_query = _apply_rate_status(count_query, rate_status)

    total = await db.scalar(count_query) or 0
    query = query.order_by(Item.id.desc()).offset((page - 1) * page_size).limit(page_size)
    items = list((await db.scalars(query)).all())
    serialized = await _collect_items(db, items)
    return PaginatedItems(items=serialized, **pagination(total, page, page_size))


@router.get("/{item_id}/similar", response_model=SimilarItemsResponse)
async def similar_items(
    item_id: int,
    _user: CurrentUser,
    db: DbSession,
    limit: int = Query(default=8, ge=1, le=50),
    mode: Literal["tags", "visual", "hybrid"] = Query(default="tags"),
) -> SimilarItemsResponse:
    """Return the items most similar to *item_id*.

    ``mode`` selects tag/metadata similarity, cached-cover visual similarity,
    or a hybrid blend that gracefully falls back to tags when no visual
    embedding exists.
    """
    item = await db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")

    results = await find_similar_items(db, item_id, limit=limit, mode=mode)
    if not results:
        return SimilarItemsResponse(items=[])

    serialized = await _collect_items(db, [candidate for candidate, _score in results])
    score_by_id = {candidate.id: score for candidate, score in results}
    return SimilarItemsResponse(
        items=[
            SimilarItemRead(
                **read.model_dump(),
                similarity=score_by_id[read.id],
            )
            for read in serialized
        ]
    )


@router.post("/{item_id}/skip", response_model=SkipResponse)
async def skip_item(
    item_id: int,
    _user: CurrentUser,
    db: DbSession,
) -> SkipResponse:
    """Record an implicit skip (weak negative signal) for *item_id*."""
    item = await db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")

    now = utcnow()
    statement = (
        sqlite_insert(ItemInteraction)
        .values(
            item_id=item_id,
            interaction_type="skip",
            count=1,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=["item_id", "interaction_type"],
            set_={
                "count": ItemInteraction.count + 1,
                "updated_at": now,
            },
        )
    )
    await db.execute(statement)
    await db.commit()
    skip_count = int(
        await db.scalar(
            select(ItemInteraction.count).where(
                ItemInteraction.item_id == item_id,
                ItemInteraction.interaction_type == "skip",
            )
        )
        or 0
    )
    return SkipResponse(item_id=item_id, skip_count=skip_count)


@router.put("/{item_id}/note", response_model=ItemNoteRead)
async def upsert_item_note(
    item_id: int,
    payload: ItemNoteUpdate,
    _user: CurrentUser,
    db: DbSession,
) -> ItemNoteRead:
    """Create or update the private note and custom tags for an item."""
    item = await db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")

    custom_tags: list[str] = []
    seen: set[str] = set()
    for raw in payload.custom_tags:
        tag = str(raw).strip()
        if not tag or tag in seen:
            continue
        seen.add(tag)
        custom_tags.append(tag)

    note = await db.scalar(select(ItemNote).where(ItemNote.item_id == item_id))
    now = utcnow()
    if note is None:
        note = ItemNote(
            item_id=item_id,
            note=payload.note,
            custom_tags_json=json.dumps(custom_tags, ensure_ascii=False),
            updated_at=now,
        )
        db.add(note)
    else:
        note.note = payload.note
        note.custom_tags_json = json.dumps(custom_tags, ensure_ascii=False)
        note.updated_at = now
    await db.commit()
    await db.refresh(note)
    return ItemNoteRead(
        item_id=note.item_id,
        note=note.note,
        custom_tags=parse_custom_tags(note.custom_tags_json),
        updated_at=note.updated_at,
    )


@router.get("/{item_id}", response_model=ItemDetail)
async def get_item(item_id: int, _user: CurrentUser, db: DbSession) -> ItemDetail:
    item = await db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")

    tags = (await load_item_tags(db, [item.id])).get(item.id, [])
    rates = await load_item_rates(db, [item.id])
    locals_ = await load_local_items(db, [item.id])
    magnets = await load_item_magnets(db, [item.id])
    notes = await load_item_notes(db, [item.id])
    collection_ids = await load_item_collection_ids(db, [item.id])
    return build_item_detail(
        item,
        tags=tags,
        rate=rates.get(item.id),
        local=locals_.get(item.id),
        magnets=magnets.get(item.id, []),
        note=notes.get(item.id),
        collection_ids=collection_ids.get(item.id, []),
    )


@tags_router.get("", response_model=TagListResponse)
async def list_tags(
    _user: CurrentUser,
    db: DbSession,
    type: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=500),
) -> TagListResponse:
    """Tag vocabulary with usage counts."""
    base = (
        select(
            Tag.type_.label("tag_type"),
            Tag.value.label("value"),
            Tag.url.label("url"),
            func.count(ItemTag.id).label("count"),
        )
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .group_by(Tag.id)
    )
    if type:
        base = base.where(Tag.type_ == type)
    if q:
        base = base.where(Tag.value.ilike(f"%{q.strip()}%"))

    total = await db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (
        await db.execute(base.order_by(func.count(ItemTag.id).desc(), Tag.value.asc()).limit(limit))
    ).all()
    return TagListResponse(
        items=[
            TagAggregate(type=row.tag_type, value=row.value, url=row.url, count=row.count)
            for row in rows
        ],
        total=total,
    )
