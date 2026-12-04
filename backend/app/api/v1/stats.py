"""Dashboard statistics and preference profile."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.models import Item, ItemRate, ItemTag, LocalItem, ModelVersion, RateType, RateValue, Tag
from app.schemas.stats import (
    ActiveModelInfo,
    OverviewResponse,
    PreferenceGroup,
    PreferencesResponse,
    SeriesCount,
    SeriesGroup,
    TagCount,
    TrendPoint,
    TrendResponse,
)

router = APIRouter(prefix="/stats", tags=["stats"])


async def _count(db: DbSession, query) -> int:
    return int(await db.scalar(query) or 0)


@router.get("/overview", response_model=OverviewResponse)
async def overview(_user: CurrentUser, db: DbSession) -> OverviewResponse:
    today_start = datetime.combine(date.today(), time.min)

    total_items = await _count(db, select(func.count()).select_from(Item))
    rated_items = await _count(
        db,
        select(func.count())
        .select_from(ItemRate)
        .where(ItemRate.rate_type == int(RateType.USER_RATE)),
    )
    liked_items = await _count(
        db,
        select(func.count())
        .select_from(ItemRate)
        .where(
            ItemRate.rate_type == int(RateType.USER_RATE),
            ItemRate.rate_value == int(RateValue.LIKE),
        ),
    )
    disliked_items = await _count(
        db,
        select(func.count())
        .select_from(ItemRate)
        .where(
            ItemRate.rate_type == int(RateType.USER_RATE),
            ItemRate.rate_value == int(RateValue.DISLIKE),
        ),
    )
    today_new_items = await _count(
        db,
        select(func.count()).select_from(Item).where(Item.add_date >= today_start),
    )
    today_recommendations = await _count(
        db,
        select(func.count())
        .select_from(ItemRate)
        .where(
            ItemRate.rate_type == int(RateType.SYSTEM_RATE),
            ItemRate.rated_at >= today_start,
        ),
    )
    local_items = await _count(db, select(func.count()).select_from(LocalItem))

    active = await db.scalar(
        select(ModelVersion)
        .where(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.id.desc())
        .limit(1)
    )
    active_model = (
        ActiveModelInfo(
            id=active.id,
            name=active.name,
            version=active.version,
            precision=active.precision,
            recall=active.recall,
            f1=active.f1,
            roc_auc=active.roc_auc,
        )
        if active is not None
        else None
    )

    return OverviewResponse(
        total_items=total_items,
        rated_items=rated_items,
        liked_items=liked_items,
        disliked_items=disliked_items,
        today_new_items=today_new_items,
        today_recommendations=today_recommendations,
        local_items=local_items,
        active_model=active_model,
    )


async def _tag_counts(db: DbSession, tag_type: str, rate_value: int) -> list[TagCount]:
    count_expr = func.count(ItemTag.id)
    rows = (
        await db.execute(
            select(Tag.value, count_expr.label("count"))
            .select_from(ItemRate)
            .join(ItemTag, ItemTag.item_id == ItemRate.item_id)
            .join(Tag, Tag.id == ItemTag.tag_id)
            .where(
                ItemRate.rate_type == int(RateType.USER_RATE),
                ItemRate.rate_value == rate_value,
                Tag.type_ == tag_type,
            )
            .group_by(Tag.value)
            .order_by(count_expr.desc(), Tag.value.asc())
            .limit(10)
        )
    ).all()
    return [TagCount(value=row.value, count=row.count) for row in rows]


async def _series_counts(db: DbSession, rate_value: int) -> list[SeriesCount]:
    count_expr = func.count(ItemRate.id)
    rows = (
        await db.execute(
            select(Item.series_prefix, count_expr.label("count"))
            .select_from(ItemRate)
            .join(Item, Item.id == ItemRate.item_id)
            .where(
                ItemRate.rate_type == int(RateType.USER_RATE),
                ItemRate.rate_value == rate_value,
                Item.series_prefix.is_not(None),
                Item.series_prefix != "",
            )
            .group_by(Item.series_prefix)
            .order_by(count_expr.desc(), Item.series_prefix.asc())
            .limit(10)
        )
    ).all()
    return [SeriesCount(value=row.series_prefix, count=row.count) for row in rows]


async def _group(db: DbSession, rate_value: int) -> PreferenceGroup:
    return PreferenceGroup(
        stars=await _tag_counts(db, "star", rate_value),
        genres=await _tag_counts(db, "genre", rate_value),
        makers=await _tag_counts(db, "maker", rate_value),
    )


def _fill_trend(rows: list[tuple[str, int]], days: int = 30) -> list[TrendPoint]:
    values = {str(day): int(count) for day, count in rows}
    today = date.today()
    points: list[TrendPoint] = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        key = day.isoformat()
        points.append(TrendPoint(date=key, count=values.get(key, 0)))
    return points


@router.get("/preferences", response_model=PreferencesResponse)
async def preferences(_user: CurrentUser, db: DbSession) -> PreferencesResponse:
    liked_value = int(RateValue.LIKE)
    disliked_value = int(RateValue.DISLIKE)

    start_day = date.today() - timedelta(days=29)
    start_dt = datetime.combine(start_day, time.min)

    item_rows = (
        await db.execute(
            select(func.date(Item.add_date).label("day"), func.count().label("count"))
            .where(Item.add_date >= start_dt)
            .group_by(func.date(Item.add_date))
        )
    ).all()
    recommendation_rows = (
        await db.execute(
            select(func.date(ItemRate.rated_at).label("day"), func.count().label("count"))
            .where(
                ItemRate.rate_type == int(RateType.SYSTEM_RATE),
                ItemRate.rated_at >= start_dt,
            )
            .group_by(func.date(ItemRate.rated_at))
        )
    ).all()

    return PreferencesResponse(
        liked=await _group(db, liked_value),
        disliked=await _group(db, disliked_value),
        series_prefixes=SeriesGroup(
            liked=await _series_counts(db, liked_value),
            disliked=await _series_counts(db, disliked_value),
        ),
        trend=TrendResponse(
            items=_fill_trend([(row.day, row.count) for row in item_rows]),
            recommendations=_fill_trend([(row.day, row.count) for row in recommendation_rows]),
        ),
    )
