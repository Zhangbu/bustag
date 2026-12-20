"""Background task handlers registered with the TaskManager."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.crawler.engine import AsyncCrawlerEngine
from app.legacy_migration import migrate_legacy_db
from app.ml.features import load_training_samples
from app.ml.predictor import load_active_model_version, recommend_items
from app.ml.trainer import register_model, run_training
from app.ml.vision import index_visual_embeddings
from app.models import Item
from app.services.local import import_scanned_files, scan_directory
from app.services.notifications import (
    build_recommendation_highlights,
    send_notification,
)
from app.services.settings import (
    as_bool,
    as_float,
    as_int,
    load_app_settings,
    parse_mirror_urls,
)
from app.services.subscriptions import (
    load_matching_subscriptions,
    subscription_label,
)
from app.tasks.manager import TaskContext, TaskManager

logger = get_logger("tasks.handlers")


async def crawl_task_handler(context: TaskContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Run a paged or fanhao-targeted crawl."""
    async with AsyncSessionLocal() as session:
        settings = await load_app_settings(session)
        max_item_id_before = int(await session.scalar(select(func.max(Item.id))) or 0)

    root_url = (payload.get("root_url") or settings.get("crawl.root_url") or "").strip()
    if not root_url:
        raise ValueError("crawl.root_url is not configured")

    concurrency = max(1, as_int(payload.get("concurrency") or settings.get("crawl.concurrency"), 4))
    delay_min = as_float(settings.get("crawl.delay_min"), 0.0)
    delay_max = as_float(settings.get("crawl.delay_max"), 0.0)
    proxy = (settings.get("crawl.proxy") or "").strip() or None
    cookie = (settings.get("crawl.cookie") or "").strip() or None
    user_agent = (settings.get("crawl.user_agent") or "").strip() or None
    mirror_urls = parse_mirror_urls(settings.get("crawl.mirror_urls"))
    existmag_cookie = as_bool(settings.get("crawl.existmag_cookie"), False)
    referer = (settings.get("crawl.referer") or "").strip() or None

    fanhaos = payload.get("fanhaos")
    if fanhaos is not None:
        fanhaos = [str(value).strip().upper() for value in fanhaos if str(value).strip()]

    max_count = payload.get("max_count")
    if max_count is None:
        max_count = as_int(settings.get("crawl.count"), 100)
    stop_after_existing = payload.get("stop_after_existing")
    if stop_after_existing is None:
        stop_after_existing = as_int(settings.get("crawl.stop_after_existing"), 0)

    engine = AsyncCrawlerEngine(
        concurrency=concurrency,
        delay_range=(delay_min, delay_max),
        proxy=proxy,
        cookie=cookie,
        user_agent=user_agent,
        mirror_urls=mirror_urls,
        existmag_cookie=existmag_cookie,
        referer=referer,
    )
    async with engine:
        summary = await engine.crawl(
            root_url=root_url,
            context=context,
            start_page=as_int(payload.get("start_page"), 1),
            end_page=payload.get("end_page"),
            max_count=as_int(max_count, 100),
            stop_after_existing=as_int(stop_after_existing, 0),
            fanhaos=fanhaos,
        )
    logger.info("Crawl task finished: %s", summary.as_dict())
    result = summary.as_dict()

    if as_bool(settings.get("ml.auto_recommend_after_crawl"), True):
        try:
            async with AsyncSessionLocal() as session:
                version = await load_active_model_version(session)
                if version is not None:
                    result["recommendation"] = await recommend_items(
                        session,
                        recompute_existing=False,
                        model_version=version,
                    )
        except Exception:  # pragma: no cover - recommendation must not fail crawl
            logger.warning("Post-crawl recommendation failed", exc_info=True)

    new_items = as_int(result.get("items_created"), 0)
    recommendation = result.get("recommendation") or {}
    new_recommendations = as_int(recommendation.get("created"), 0)

    if as_bool(settings.get("notify.enabled"), False) and (
        new_items > 0 or new_recommendations > 0
    ):
        try:
            async with AsyncSessionLocal() as session:
                highlights: list[dict[str, Any]] = await build_recommendation_highlights(
                    session, limit=3
                )

            title = f"Bustag 抓取完成：新增 {new_items} 部作品"
            lines = [
                f"本次抓取新增 {new_items} 部作品，新增推荐 {new_recommendations} 条。",
            ]
            if highlights:
                lines.append("高分推荐：")
                for item in highlights:
                    score = round(float(item["score"]) * 100)
                    lines.append(f"· {item['fanhao']} 匹配度 {score}% — {item['title']}")

            result["notification"] = await send_notification(
                settings,
                title,
                "\n".join(lines),
                payload={
                    "new_items": new_items,
                    "new_recommendations": new_recommendations,
                    "highlights": highlights,
                },
            )
        except Exception:  # pragma: no cover - notifications must not fail crawl
            logger.warning("Post-crawl notification failed", exc_info=True)

    subscription_notification = await _notify_subscription_matches(
        settings, result, max_item_id_before
    )
    if subscription_notification is not None:
        result["subscription_notification"] = subscription_notification

    return result


async def _notify_subscription_matches(
    settings: dict[str, str],
    result: dict[str, Any],
    max_item_id_before: int,
) -> list[dict[str, Any]] | None:
    """Send a subscription alert when fresh items match tracked targets."""
    if not as_bool(settings.get("notify.enabled"), False):
        return None
    if as_int(result.get("items_created"), 0) <= 0:
        return None

    try:
        created_ids: set[int] = set()
        for raw in result.get("created_item_ids") or []:
            try:
                created_ids.add(int(raw))
            except (TypeError, ValueError):
                continue

        async with AsyncSessionLocal() as session:
            ids_after = set(
                (
                    await session.scalars(
                        select(Item.id).where(Item.id > max_item_id_before)
                    )
                ).all()
            )
            candidate_ids = sorted(created_ids | ids_after)
            if not candidate_ids:
                return None
            matches = await load_matching_subscriptions(
                session, candidate_ids, notify_only=True
            )
            if not matches:
                return None
            items = {
                item.id: item
                for item in (
                    await session.scalars(
                        select(Item).where(Item.id.in_(list(matches)))
                    )
                ).all()
            }

            highlights: list[dict[str, Any]] = []
            for item_id in sorted(matches, reverse=True):
                item = items.get(item_id)
                if item is None:
                    continue
                labels = [
                    subscription_label(subscription)
                    for subscription in matches[item_id]
                ]
                highlights.append(
                    {
                        "item_id": item.id,
                        "fanhao": item.fanhao,
                        "title": item.title,
                        "matched_subscriptions": labels,
                    }
                )
            if not highlights:
                return None

        lines = [f"本次新入库 {len(highlights)} 部作品命中关注订阅："]
        for highlight in highlights[:10]:
            labels = "、".join(highlight["matched_subscriptions"])
            lines.append(
                f"· {highlight['fanhao']} {highlight['title']}（命中：{labels}）"
            )
        title = f"Bustag 订阅新片提醒：{len(highlights)} 部新片"
        return await send_notification(
            settings,
            title,
            "\n".join(lines),
            payload={"kind": "subscription_feed", "matches": highlights},
        )
    except Exception:  # pragma: no cover - subscription alerts must not fail crawl
        logger.warning("Post-crawl subscription notification failed", exc_info=True)
        return None


async def local_scan_task_handler(context: TaskContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Scan a directory for video files and import their fanhaos."""
    root_path = str(payload.get("root_path") or "").strip()
    if not root_path:
        raise ValueError("root_path is required")

    extensions = payload.get("extensions")
    files = await asyncio.to_thread(scan_directory, root_path, extensions)
    await context.update(
        progress=0,
        total=len(files),
        message=f"Found {len(files)} video files",
    )

    async with AsyncSessionLocal() as session:
        result = await import_scanned_files(session, files, progress=context, total=len(files))
    return {**result, "root_path": root_path}


async def import_db_task_handler(context: TaskContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Import an uploaded legacy SQLite database."""
    path = Path(str(payload.get("path") or "")).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Uploaded database not found: {path}")

    await context.update(progress=0, total=1, message="Migrating legacy database")
    result = await migrate_legacy_db(path, None, backup=False)
    try:
        path.unlink(missing_ok=True)
    except OSError:  # pragma: no cover - best effort cleanup
        logger.warning("Could not remove uploaded database %s", path)

    await context.update(progress=1, total=1, message="Migration complete")
    return result.as_dict()


async def train_task_handler(context: TaskContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Train candidate models, select the best and activate it."""
    async with AsyncSessionLocal() as session:
        settings = await load_app_settings(session)
        use_visual_features = as_bool(
            settings.get("ml.use_visual_features"), True
        )
        use_external_tags = as_bool(settings.get("ml.use_external_tags"), True)
        use_skip_feedback = as_bool(settings.get("ml.use_skip_feedback"), True)
        skip_threshold = as_int(
            settings.get("ml.skip_negative_threshold"), 2
        )
        skip_weight = as_float(settings.get("ml.skip_negative_weight"), 0.35)
        records = await load_training_samples(
            session,
            include_skips=use_skip_feedback,
            skip_threshold=skip_threshold,
            skip_weight=skip_weight,
            use_external_tags=use_external_tags,
        )
        min_samples = as_int(settings.get("ml.min_train_samples"), 50)
        half_life_days = as_float(
            settings.get("ml.time_decay_half_life_days"), 180.0
        )

    await context.update(
        progress=0,
        total=len(records),
        message=f"Training on {len(records)} samples",
    )

    # scikit-learn training is CPU bound; keep the event loop responsive.
    result = await asyncio.to_thread(
        run_training,
        records,
        min_samples=min_samples,
        half_life_days=half_life_days,
        use_visual_features=use_visual_features,
    )

    async with AsyncSessionLocal() as session:
        model = await register_model(session, result)
        model_id = model.id
        model_version = model.version

    summary = result.as_dict()
    summary["model_version_id"] = model_id

    if payload.get("auto_recompute", True):
        async with AsyncSessionLocal() as session:
            version = await load_active_model_version(session)
            if version is not None:
                summary["recommendation"] = await recommend_items(
                    session,
                    recompute_existing=False,
                    model_version=version,
                    progress=context,
                )

    await context.update(
        progress=len(records),
        total=len(records),
        message=f"Activated model {model_version}",
    )
    return summary


async def recommend_task_handler(
    context: TaskContext, payload: dict[str, Any]
) -> dict[str, Any]:
    """Recompute system recommendations with the active model."""
    async with AsyncSessionLocal() as session:
        version = await load_active_model_version(session)
        if version is None:
            raise ValueError("No active model version; train a model first")
        return await recommend_items(
            session,
            recompute_existing=bool(payload.get("recompute_existing", False)),
            model_version=version,
            progress=context,
        )


async def visual_index_task_handler(
    context: TaskContext, payload: dict[str, Any]
) -> dict[str, Any]:
    """Extract cover visual embeddings for cached covers."""
    from app.core.config import get_settings

    cache_dir = payload.get("cover_cache_dir")
    if not cache_dir:
        cache_dir = get_settings().data_dir / "cache" / "covers"

    async with AsyncSessionLocal() as session:
        settings = await load_app_settings(session)
        endpoint = str(
            payload.get("embedding_endpoint")
            or settings.get("ai.embedding_endpoint")
            or ""
        ).strip()
        model = str(
            payload.get("embedding_model")
            or settings.get("ai.embedding_model")
            or ""
        ).strip() or None
        api_key = str(
            payload.get("embedding_api_key")
            or settings.get("ai.embedding_api_key")
            or settings.get("ai.api_key")
            or ""
        ).strip() or None
        return await index_visual_embeddings(
            session,
            Path(str(cache_dir)),
            progress=context,
            embedding_endpoint=endpoint,
            embedding_model=model,
            embedding_api_key=api_key,
        )


def register_task_handlers(manager: TaskManager) -> None:
    """Register the background job handlers."""
    manager.register_handler("crawl", crawl_task_handler)
    manager.register_handler("local_scan", local_scan_task_handler)
    manager.register_handler("import_db", import_db_task_handler)
    manager.register_handler("train", train_task_handler)
    manager.register_handler("recommend", recommend_task_handler)
    manager.register_handler("visual_index", visual_index_task_handler)


__all__ = [
    "crawl_task_handler",
    "import_db_task_handler",
    "local_scan_task_handler",
    "register_task_handlers",
    "visual_index_task_handler",
]
