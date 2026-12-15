"""External platform history, analytics and rating-conversion API."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
from fastapi import (
    APIRouter,
    Body,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import delete, func, or_, select

from app.api.deps import CurrentUser, DbSession
from app.api.v1.tasks import get_task_manager
from app.crawler.anti_bot import BlockedByAntiBotError
from app.models import ExternalActivity, Item, ItemRate, RateType, RateValue
from app.models.base import utcnow
from app.schemas.auth import MessageResponse
from app.schemas.external import (
    ConvertRatingCandidate,
    ConvertRatingsRequest,
    ConvertRatingsResponse,
    CrawlMissingResponse,
    DeleteActivitiesResponse,
    ExternalActivityListResponse,
    ExternalActivityRead,
    ExternalActivityType,
    ExternalAnalyticsResponse,
    ExternalImportResponse,
    ExternalSyncRequest,
    ExternalSyncResponse,
    KeywordCount,
    PlatformBreakdown,
    RecentPlatform,
    SeriesPrefixCount,
)
from app.services.external_importer import (
    parse_external_file_detailed,
    parse_external_record,
    parse_tags_json,
    persist_activities,
)
from app.services.external_sync import sync_platform_page
from app.services.presenters import pagination
from app.services.settings import load_app_settings

router = APIRouter(prefix="/external", tags=["external"])


def _activity_to_read(activity: ExternalActivity) -> ExternalActivityRead:
    return ExternalActivityRead(
        id=activity.id,
        platform=activity.platform,
        activity_type=activity.activity_type,
        external_id=activity.external_id,
        url=activity.url,
        title=activity.title,
        fanhao=activity.fanhao,
        matched_item_id=activity.matched_item_id,
        matched=activity.matched_item_id is not None,
        tags=parse_tags_json(activity.tags_json),
        watch_count=activity.watch_count,
        activity_at=activity.activity_at,
        imported_at=activity.imported_at,
    )


@router.get("/activities", response_model=ExternalActivityListResponse)
async def list_activities(
    _user: CurrentUser,
    db: DbSession,
    platform: str | None = Query(default=None, max_length=32),
    activity_type: str | None = Query(default=None, max_length=32),
    matched: bool | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> ExternalActivityListResponse:
    conditions = []
    if platform:
        conditions.append(ExternalActivity.platform == platform.strip().lower())
    if activity_type:
        conditions.append(
            ExternalActivity.activity_type == activity_type.strip().lower()
        )
    if matched is not None:
        if matched:
            conditions.append(ExternalActivity.matched_item_id.is_not(None))
        else:
            conditions.append(ExternalActivity.matched_item_id.is_(None))
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(
                ExternalActivity.title.ilike(pattern),
                ExternalActivity.fanhao.ilike(pattern),
                ExternalActivity.url.ilike(pattern),
            )
        )

    count_query = select(func.count(ExternalActivity.id)).select_from(
        ExternalActivity
    )
    query = select(ExternalActivity)
    for condition in conditions:
        count_query = count_query.where(condition)
        query = query.where(condition)

    total = int(await db.scalar(count_query) or 0)
    query = (
        query.order_by(
            func.coalesce(
                ExternalActivity.activity_at, ExternalActivity.imported_at
            ).desc(),
            ExternalActivity.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await db.scalars(query)).all()
    return ExternalActivityListResponse(
        items=[_activity_to_read(row) for row in rows],
        **pagination(total, page, page_size),
    )


@router.post("/import/file", response_model=ExternalImportResponse)
async def import_external_file(
    _user: CurrentUser,
    db: DbSession,
    file: UploadFile = File(...),
    default_activity_type: ExternalActivityType = Query(default="watch"),
    only_supported_platforms: bool = Query(default=True),
) -> ExternalImportResponse:
    """Upload bookmarks HTML / JSON / CSV / Chrome History SQLite."""
    content = await file.read()
    filename = file.filename or ""
    await file.close()
    try:
        parsed = parse_external_file_detailed(
            content,
            filename,
            default_activity_type=default_activity_type,
            only_supported_platforms=only_supported_platforms,
        )
    except Exception as exc:  # noqa: BLE001 - report malformed uploads clearly
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse uploaded file: {exc}",
        ) from exc
    stats = await persist_activities(
        db, parsed.activities, skipped=parsed.skipped
    )
    return ExternalImportResponse(**stats.as_dict())


@router.post("/import/json", response_model=ExternalImportResponse)
async def import_external_json(
    _user: CurrentUser,
    db: DbSession,
    payload: list[dict[str, Any]] | dict[str, Any] = Body(...),
    default_activity_type: ExternalActivityType = Query(default="watch"),
    only_supported_platforms: bool = Query(default=True),
) -> ExternalImportResponse:
    """Import a JSON array (or ``{"items": [...]}``) of activity records."""
    records: list[Any]
    if isinstance(payload, list):
        records = list(payload)
    elif isinstance(payload, dict):
        for key in ("items", "activities", "history", "records", "data"):
            value = payload.get(key)
            if isinstance(value, list):
                records = list(value)
                break
        else:
            records = [payload]
    else:
        records = []

    activities = []
    skipped = 0
    for record in records:
        if not isinstance(record, Mapping):
            skipped += 1
            continue
        parsed = parse_external_record(
            record,
            default_activity_type=default_activity_type,
            only_supported_platforms=only_supported_platforms,
        )
        if parsed is None:
            skipped += 1
            continue
        activities.append(parsed)
    stats = await persist_activities(db, activities, skipped=skipped)
    return ExternalImportResponse(**stats.as_dict())


@router.post("/sync", response_model=ExternalSyncResponse)
async def sync_external(
    payload: ExternalSyncRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> ExternalSyncResponse:
    """Optionally fetch an authorised page with the user's cookie."""
    settings = await load_app_settings(db)
    proxy = (settings.get("crawl.proxy") or "").strip() or None
    transport = getattr(request.app.state, "http_transport", None)
    try:
        activities = await sync_platform_page(
            payload.platform,
            payload.url,
            payload.cookie,
            proxy=proxy,
            transport=transport,
            activity_type=payload.activity_type,
        )
    except BlockedByAntiBotError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "平台触发反爬/验证码校验，已安全中止同步。"
                "请勿尝试绕过验证码，改用浏览器导出书签或历史文件后通过文件导入。"
                f"({exc})"
            ),
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch external page: {exc}",
        ) from exc

    stats = await persist_activities(db, activities)
    return ExternalSyncResponse(
        platform=payload.platform,
        parsed=len(activities),
        **stats.as_dict(),
    )


@router.get("/analytics", response_model=ExternalAnalyticsResponse)
async def external_analytics(
    _user: CurrentUser, db: DbSession
) -> ExternalAnalyticsResponse:
    rows = list((await db.scalars(select(ExternalActivity))).all())
    total_activities = len(rows)
    total_watches = 0
    total_favorites = 0
    matched_count = 0
    missing_fanhaos: set[str] = set()

    platform_totals: dict[str, dict[str, int]] = {}
    hourly = [0] * 24
    keyword_counts: dict[str, int] = {}
    series_counts: dict[str, int] = {}
    recent: dict[str, tuple[int, Any]] = {}

    for row in rows:
        watch_count = max(1, int(row.watch_count or 1))
        weight = watch_count if row.activity_type == "watch" else 1
        stats = platform_totals.setdefault(
            row.platform, {"total": 0, "watches": 0, "favorites": 0}
        )
        stats["total"] += 1
        if row.activity_type == "watch":
            total_watches += watch_count
            stats["watches"] += watch_count
        elif row.activity_type == "favorite":
            total_favorites += 1
            stats["favorites"] += 1

        if row.matched_item_id is not None:
            matched_count += 1
        elif row.fanhao:
            missing_fanhaos.add(row.fanhao.strip().upper())

        if row.activity_at is not None:
            hourly[row.activity_at.hour] += weight

        for tag in parse_tags_json(row.tags_json):
            keyword = tag.strip()
            if keyword:
                keyword_counts[keyword] = keyword_counts.get(keyword, 0) + 1

        if row.fanhao:
            prefix = row.fanhao.split("-", 1)[0].strip().upper()
            if prefix:
                series_counts[prefix] = series_counts.get(prefix, 0) + weight

        timestamp = row.activity_at or row.imported_at
        current = recent.get(row.platform)
        if current is None:
            recent[row.platform] = (1, timestamp)
        else:
            latest = current[1]
            if timestamp is not None and (latest is None or timestamp > latest):
                latest = timestamp
            recent[row.platform] = (current[0] + 1, latest)

    by_platform = [
        PlatformBreakdown(
            platform=platform,
            total=values["total"],
            watches=values["watches"],
            favorites=values["favorites"],
        )
        for platform, values in sorted(
            platform_totals.items(), key=lambda item: (-item[1]["total"], item[0])
        )
    ]
    top_keywords = [
        KeywordCount(keyword=keyword, value=keyword, count=count)
        for keyword, count in sorted(
            keyword_counts.items(), key=lambda item: (-item[1], item[0])
        )[:20]
    ]
    top_series = [
        SeriesPrefixCount(series_prefix=prefix, value=prefix, count=count)
        for prefix, count in sorted(
            series_counts.items(), key=lambda item: (-item[1], item[0])
        )[:10]
    ]
    recent_platforms = [
        RecentPlatform(
            platform=platform,
            count=count,
            last_activity_at=timestamp,
            last_active_at=timestamp,
        )
        for platform, (count, timestamp) in sorted(
            recent.items(),
            key=lambda item: (
                item[1][1] is None,
                -(item[1][1].timestamp() if item[1][1] is not None else 0),
            ),
        )
    ]

    return ExternalAnalyticsResponse(
        total_activities=total_activities,
        total_watches=total_watches,
        total_favorites=total_favorites,
        matched_count=matched_count,
        missing_fanhao_count=len(missing_fanhaos),
        by_platform=by_platform,
        hourly_distribution=hourly,
        top_keywords=top_keywords,
        top_series=top_series,
        recent_platforms=recent_platforms,
    )


@router.post("/convert-ratings", response_model=ConvertRatingsResponse)
async def convert_external_ratings(
    _user: CurrentUser,
    db: DbSession,
    payload: ConvertRatingsRequest | None = Body(default=None),
    dry_run_query: bool | None = Query(default=None, alias="dry_run"),
    include_favorites_query: bool | None = Query(
        default=None, alias="include_favorites"
    ),
    include_watches_query: bool | None = Query(
        default=None, alias="include_watches"
    ),
    min_watch_count_query: int | None = Query(
        default=None, alias="min_watch_count", ge=1
    ),
    favorite_strength_query: int | None = Query(
        default=None, alias="favorite_strength", ge=1, le=2
    ),
    overwrite_existing_query: bool | None = Query(
        default=None, alias="overwrite_existing"
    ),
) -> ConvertRatingsResponse:
    base = payload or ConvertRatingsRequest()
    options = ConvertRatingsRequest(
        dry_run=base.dry_run if dry_run_query is None else dry_run_query,
        include_favorites=(
            base.include_favorites
            if include_favorites_query is None
            else include_favorites_query
        ),
        include_watches=(
            base.include_watches
            if include_watches_query is None
            else include_watches_query
        ),
        min_watch_count=(
            base.min_watch_count
            if min_watch_count_query is None
            else min_watch_count_query
        ),
        favorite_strength=(
            base.favorite_strength
            if favorite_strength_query is None
            else favorite_strength_query
        ),
        overwrite_existing=(
            base.overwrite_existing
            if overwrite_existing_query is None
            else overwrite_existing_query
        ),
    )

    rows = list(
        (
            await db.scalars(
                select(ExternalActivity)
                .where(ExternalActivity.matched_item_id.is_not(None))
                .order_by(ExternalActivity.id.asc())
            )
        ).all()
    )
    grouped: dict[int, dict[str, Any]] = {}
    for row in rows:
        include = False
        strength = 1
        if row.activity_type == "favorite" and options.include_favorites:
            include = True
            strength = options.favorite_strength
        elif (
            row.activity_type == "watch"
            and options.include_watches
            and int(row.watch_count or 1) >= options.min_watch_count
        ):
            include = True
            strength = 1
        if not include or row.matched_item_id is None:
            continue
        entry = grouped.get(row.matched_item_id)
        if entry is None:
            entry = {
                "item_id": row.matched_item_id,
                "strength": strength,
                "activity_type": "watch",
                "activity_types": [],
                "activity_ids": [],
                "watch_count": 0,
            }
            grouped[row.matched_item_id] = entry
        if strength > entry["strength"]:
            entry["strength"] = strength
        if row.activity_type not in entry["activity_types"]:
            entry["activity_types"].append(row.activity_type)
        if row.activity_type == "favorite":
            entry["activity_type"] = "favorite"
        entry["activity_ids"].append(row.id)
        entry["watch_count"] += max(1, int(row.watch_count or 1))

    candidate_item_ids = sorted(grouped)
    items_map: dict[int, Item] = {}
    rates_map: dict[int, ItemRate] = {}
    if candidate_item_ids:
        items = (
            await db.scalars(select(Item).where(Item.id.in_(candidate_item_ids)))
        ).all()
        items_map = {item.id: item for item in items}
        rates = (
            await db.scalars(
                select(ItemRate).where(ItemRate.item_id.in_(candidate_item_ids))
            )
        ).all()
        rates_map = {rate.item_id: rate for rate in rates}

    candidates: list[ConvertRatingCandidate] = []
    actionable: list[ConvertRatingCandidate] = []
    skipped_existing = 0
    for item_id in candidate_item_ids:
        entry = grouped[item_id]
        rate = rates_map.get(item_id)
        existing_user = (
            rate is not None and rate.rate_type == int(RateType.USER_RATE)
        )
        if existing_user and not options.overwrite_existing:
            skipped_existing += 1
            continue
        item = items_map.get(item_id)
        candidate = ConvertRatingCandidate(
            item_id=item_id,
            fanhao=item.fanhao if item is not None else None,
            title=item.title if item is not None else None,
            strength=int(entry["strength"]),
            activity_type=entry["activity_type"],
            activity_types=list(entry["activity_types"]),
            activity_ids=list(entry["activity_ids"]),
            watch_count=int(entry["watch_count"]),
        )
        candidates.append(candidate)
        actionable.append(candidate)

    converted = 0
    if not options.dry_run:
        now = utcnow()
        for candidate in actionable:
            rate = rates_map.get(candidate.item_id)
            if rate is None:
                rate = ItemRate(
                    item_id=candidate.item_id,
                    rate_type=int(RateType.USER_RATE),
                    rate_value=int(RateValue.LIKE),
                    strength=candidate.strength,
                    rated_at=now,
                )
                db.add(rate)
                rates_map[candidate.item_id] = rate
            else:
                rate.rate_type = int(RateType.USER_RATE)
                rate.rate_value = int(RateValue.LIKE)
                rate.strength = candidate.strength
                rate.rated_at = now
            converted += 1
        await db.commit()

    return ConvertRatingsResponse(
        dry_run=options.dry_run,
        candidates=candidates,
        candidate_count=len(candidates),
        count=len(candidates),
        converted=converted,
        converted_count=converted,
        skipped_existing=skipped_existing,
    )


@router.post("/crawl-missing", response_model=CrawlMissingResponse)
async def crawl_missing_fanhaos(
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> CrawlMissingResponse:
    rows = (
        await db.scalars(
            select(ExternalActivity.fanhao).where(
                ExternalActivity.matched_item_id.is_(None),
                ExternalActivity.fanhao.is_not(None),
            )
        )
    ).all()
    fanhaos = sorted(
        {str(value).strip().upper() for value in rows if value and str(value).strip()}
    )
    if not fanhaos:
        return CrawlMissingResponse(
            job_id=None,
            fanhaos=[],
            count=0,
            fanhao_count=0,
            message="No missing fanhaos",
        )
    settings = await load_app_settings(db)
    root_url = (settings.get("crawl.root_url") or "").strip()
    if not root_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="crawl.root_url is not configured",
        )
    manager = get_task_manager(request)
    job_id = await manager.submit("crawl", {"root_url": root_url, "fanhaos": fanhaos})
    return CrawlMissingResponse(
        job_id=job_id,
        fanhaos=fanhaos,
        count=len(fanhaos),
        fanhao_count=len(fanhaos),
        message="Crawl job submitted",
    )


@router.delete("/activities/{activity_id}", response_model=MessageResponse)
async def delete_activity(
    activity_id: int, _user: CurrentUser, db: DbSession
) -> MessageResponse:
    activity = await db.get(ExternalActivity, activity_id)
    if activity is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="External activity not found",
        )
    await db.delete(activity)
    await db.commit()
    return MessageResponse(message="External activity deleted")


@router.delete("/activities", response_model=DeleteActivitiesResponse)
async def delete_activities(
    _user: CurrentUser,
    db: DbSession,
    platform: str | None = Query(default=None, max_length=32),
) -> DeleteActivitiesResponse:
    stmt = delete(ExternalActivity)
    if platform:
        stmt = stmt.where(ExternalActivity.platform == platform.strip().lower())
    result = await db.execute(stmt)
    await db.commit()
    return DeleteActivitiesResponse(deleted=int(result.rowcount or 0))


__all__ = ["router"]
