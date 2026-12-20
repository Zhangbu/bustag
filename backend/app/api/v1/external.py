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
from app.models import (
    ExternalActivity,
    Item,
    ItemRate,
    ItemTag,
    RateType,
    RateValue,
    Tag,
)
from app.models.base import utcnow
from app.schemas.auth import MessageResponse
from app.schemas.external import (
    ConvertRatingCandidate,
    ConvertRatingsRequest,
    ConvertRatingsResponse,
    CrawlMissingResponse,
    DeleteActivitiesResponse,
    EnrichTagsResponse,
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
    UserscriptResponse,
)
from app.services.external_importer import (
    normalize_external_tag,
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


@router.post("/enrich-tags", response_model=EnrichTagsResponse)
async def enrich_external_tags(
    _user: CurrentUser,
    db: DbSession,
) -> EnrichTagsResponse:
    """Sync matched external platform labels into internal ``external`` tags."""
    rows = list(
        (
            await db.scalars(
                select(ExternalActivity).where(
                    ExternalActivity.matched_item_id.is_not(None)
                )
            )
        ).all()
    )
    if not rows:
        return EnrichTagsResponse()

    tags_by_item: dict[int, set[str]] = {}
    for row in rows:
        if row.matched_item_id is None:
            continue
        bucket = tags_by_item.setdefault(row.matched_item_id, set())
        for raw in (row.platform, row.activity_type, *parse_tags_json(row.tags_json)):
            slug = normalize_external_tag(raw)
            if slug:
                bucket.add(slug)

    all_values = sorted(
        {value for values in tags_by_item.values() for value in values}
    )
    existing_tags: dict[str, Tag] = {}
    if all_values:
        existing_tags = {
            tag.value: tag
            for tag in (
                await db.scalars(
                    select(Tag).where(
                        Tag.type_ == "external",
                        Tag.value.in_(all_values),
                    )
                )
            ).all()
        }

    item_ids = sorted(tags_by_item)
    existing_links: set[tuple[int, str]] = set()
    if item_ids:
        link_rows = (
            await db.execute(
                select(ItemTag.item_id, Tag.value)
                .join(Tag, Tag.id == ItemTag.tag_id)
                .where(
                    ItemTag.item_id.in_(item_ids),
                    Tag.type_ == "external",
                )
            )
        ).all()
        existing_links = {(item_id, value) for item_id, value in link_rows}

    items_updated = 0
    tags_added = 0
    for item_id in item_ids:
        added_for_item = 0
        for value in sorted(tags_by_item[item_id]):
            tag = existing_tags.get(value)
            if tag is None:
                tag = Tag(
                    type_="external",
                    value=value,
                    url=f"/external/{value}",
                )
                db.add(tag)
                await db.flush()
                existing_tags[value] = tag
            if (item_id, value) in existing_links:
                continue
            db.add(ItemTag(item_id=item_id, tag_id=tag.id))
            existing_links.add((item_id, value))
            tags_added += 1
            added_for_item += 1
        if added_for_item:
            items_updated += 1

    await db.commit()
    return EnrichTagsResponse(items_updated=items_updated, tags_added=tags_added)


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


# ---------------------------------------------------------------------------
# Tampermonkey userscript generator (compliance: current-page DOM only)
# ---------------------------------------------------------------------------
_USERSCRIPT_TEMPLATE = r"""// ==UserScript==
// @name         Bustag 外部记录一键直推 (__PLATFORM_LABEL__)
// @namespace    https://bustag.local/
// @version      1.3.0
// @description  仅读取你当前浏览页面的 DOM，使用 localStorage 跨页累积，点击悬浮按钮时通过 GM_xmlhttpRequest 推送到自己的 Bustag 实例。不包含任何自动翻页或验证码绕过逻辑。
// @match        __MATCH_PATTERNS__
// @grant        GM_xmlhttpRequest
// @connect      *
// @run-at       document-idle
// ==/UserScript==

(function () {
  "use strict";

  const BUSTAG_ORIGIN = "__BUSTAG_ORIGIN__";
  const BUSTAG_TOKEN = "__BUSTAG_TOKEN__";
  const PLATFORM = "__PLATFORM__";
  const STORAGE_KEY = "bustag_userscript_queue_" + PLATFORM;
  const FANHAO_RE = /([a-z0-9]+(?:-[a-z0-9]+)*-\d{2,8})/i;

  function loadQueue() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list : [];
    } catch (error) {
      return [];
    }
  }

  function saveQueue(list) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(list.slice(-500)));
    } catch (error) {
      /* storage full or disabled */
    }
  }

  function upsert(record) {
    if (!record || !record.url) return;
    const list = loadQueue();
    const index = list.findIndex(function (entry) {
      return entry.url === record.url;
    });
    if (index >= 0) {
      list[index] = Object.assign({}, list[index], record);
    } else {
      list.push(record);
    }
    saveQueue(list);
    updateBadge();
  }

  function cleanTitle(raw, suffixRe) {
    return String(raw || "").replace(suffixRe, "").trim();
  }

  function extractMissav() {
    const path = decodeURIComponent(location.pathname || "");
    const source = path + " " + (document.title || "");
    const match = source.match(FANHAO_RE);
    if (!match) return;
    const fanhao = match[1].toUpperCase();
    const heading = document.querySelector("h1");
    const title = cleanTitle(
      (heading && heading.textContent) || document.title || "",
      /\s*[-|–—]\s*missav(?:\.\w+)?\s*$/i
    );
    const tags = [];
    if (/chinese-subtitles?/i.test(path)) tags.push("chinese-subtitle");
    if (/uncensored/i.test(path)) tags.push("uncensored");
    upsert({
      platform: "missav",
      activity_type: "watch",
      url: location.href,
      external_id: fanhao,
      title: title,
      fanhao: fanhao,
      tags: tags,
      watch_count: 1,
      activity_at: new Date().toISOString(),
    });
  }

  function extractPornhub() {
    const url = new URL(location.href);
    const viewkey = url.searchParams.get("viewkey");
    const isVideoPath = /^\/(video|embed)\//i.test(url.pathname);
    if (!viewkey && !isVideoPath) return;
    const heading = document.querySelector("h1");
    const title = cleanTitle(
      (heading && heading.textContent) || document.title || "",
      /\s*[-|–—]\s*pornhub(?:\.com)?\s*$/i
    );
    const match = (title + " " + decodeURIComponent(url.pathname)).match(FANHAO_RE);
    const segments = url.pathname.split("/").filter(Boolean);
    upsert({
      platform: "pornhub",
      activity_type: "watch",
      url: location.href,
      external_id: viewkey || (segments.length ? segments[segments.length - 1] : null),
      title: title,
      fanhao: match ? match[1].toUpperCase() : null,
      tags: [],
      watch_count: 1,
      activity_at: new Date().toISOString(),
    });
  }

  const button = document.createElement("button");
  button.type = "button";
  button.style.cssText =
    "position:fixed;right:18px;bottom:18px;z-index:2147483647;padding:10px 14px;" +
    "border:0;border-radius:999px;background:#4f46e5;color:#fff;font-size:13px;" +
    "font-weight:600;cursor:pointer;box-shadow:0 6px 18px rgba(79,70,229,.35);";
  button.textContent = "推送至 Bustag (0)";

  function updateBadge() {
    button.textContent = "推送至 Bustag (" + loadQueue().length + ")";
  }

  button.addEventListener("click", function () {
    const queue = loadQueue();
    if (!queue.length) {
      alert("当前队列为空：请先浏览目标视频页面。");
      return;
    }
    if (!BUSTAG_TOKEN || BUSTAG_TOKEN.indexOf("__BUSTAG_") === 0) {
      alert("尚未配置 Bustag API Token，请回到 Bustag 设置页重新生成脚本。");
      return;
    }
    const endpoint =
      BUSTAG_ORIGIN.replace(/\/+$/, "") + "/api/v1/external/import/json";
    button.disabled = true;
    button.textContent = "正在推送…";
    GM_xmlhttpRequest({
      method: "POST",
      url: endpoint,
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + BUSTAG_TOKEN,
      },
      data: JSON.stringify(queue),
      onload: function (response) {
        button.disabled = false;
        if (response.status >= 200 && response.status < 300) {
          let body = {};
          try {
            body = JSON.parse(response.responseText || "{}");
          } catch (error) {
            body = {};
          }
          localStorage.removeItem(STORAGE_KEY);
          updateBadge();
          alert(
            "已推送 " +
              (typeof body.imported === "number" ? body.imported : queue.length) +
              " 条记录到 Bustag"
          );
        } else {
          updateBadge();
          alert(
            "推送失败 (HTTP " + response.status + "): " +
              String(response.responseText || "").slice(0, 200)
          );
        }
      },
      onerror: function () {
        button.disabled = false;
        updateBadge();
        alert("无法连接到 Bustag 服务器，请检查地址与网络。");
      },
    });
  });

  function collectCurrentPage() {
    if (PLATFORM === "missav") {
      extractMissav();
    } else if (PLATFORM === "pornhub") {
      extractPornhub();
    }
  }

  function mount() {
    if (!document.body) return;
    if (!document.body.contains(button)) {
      document.body.appendChild(button);
    }
    collectCurrentPage();
    updateBadge();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount, { once: true });
  } else {
    mount();
  }
})();
"""

_USERSCRIPT_PLATFORMS: dict[str, dict[str, str]] = {
    "missav": {
        "label": "MissAV",
        "matches": "\n// @match        https://missav.com/*\n"
        "// @match        https://missav.ws/*\n"
        "// @match        https://missav.ai/*\n"
        "// @match        https://missav.wtf/*",
    },
    "pornhub": {
        "label": "Pornhub",
        "matches": "\n// @match        https://*.pornhub.com/*\n"
        "// @match        https://pornhub.com/*",
    },
}


def build_userscript(platform: str) -> str:
    """Render the Tampermonkey script for a supported external platform."""
    config = _USERSCRIPT_PLATFORMS[platform]
    return (
        _USERSCRIPT_TEMPLATE.replace("__PLATFORM_LABEL__", config["label"])
        .replace("__PLATFORM__", platform)
        .replace("__MATCH_PATTERNS__", config["matches"])
    )


@router.get("/userscript", response_model=UserscriptResponse)
async def get_userscript(
    _user: CurrentUser,
    platform: str = Query(default="missav", max_length=32),
) -> UserscriptResponse:
    """Return a ready-to-use Tampermonkey script template for a platform."""
    normalized = platform.strip().lower()
    if normalized not in _USERSCRIPT_PLATFORMS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="platform must be one of: missav, pornhub",
        )
    return UserscriptResponse(
        platform=normalized,
        filename=f"bustag-{normalized}.user.js",
        script=build_userscript(normalized),
    )
