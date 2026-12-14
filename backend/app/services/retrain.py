"""Automatic incremental retraining trigger.

The trigger is deliberately cheap: it only runs a handful of aggregate
queries and, when every condition holds, submits the existing ``train`` task.
It never trains inline, so a rating request stays fast.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import ItemRate, ModelVersion, RateType, RateValue, TaskJob, TaskStatus
from app.services.settings import as_bool, as_int, load_app_settings

logger = get_logger("services.retrain")

MIN_CLASS_SAMPLES = 5


async def maybe_trigger_auto_retrain(
    session: AsyncSession,
    task_manager: Any,
) -> int | None:
    """Submit a background training job when the configured cadence is met.

    Returns the job id when a job was queued, otherwise ``None``.
    """
    settings = await load_app_settings(session)
    if not as_bool(settings.get("ml.auto_retrain_enabled"), False):
        return None

    every_n = max(1, as_int(settings.get("ml.auto_retrain_every_n"), 30))
    min_samples = max(0, as_int(settings.get("ml.min_train_samples"), 50))

    user_rate = ItemRate.rate_type == int(RateType.USER_RATE)
    total = int(
        await session.scalar(
            select(func.count()).select_from(ItemRate).where(user_rate)
        )
        or 0
    )
    if total < min_samples:
        return None

    positive = int(
        await session.scalar(
            select(func.count())
            .select_from(ItemRate)
            .where(user_rate, ItemRate.rate_value == int(RateValue.LIKE))
        )
        or 0
    )
    negative = int(
        await session.scalar(
            select(func.count())
            .select_from(ItemRate)
            .where(user_rate, ItemRate.rate_value == int(RateValue.DISLIKE))
        )
        or 0
    )
    if positive < MIN_CLASS_SAMPLES or negative < MIN_CLASS_SAMPLES:
        return None

    active = await session.scalar(
        select(ModelVersion)
        .where(ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.id.desc())
        .limit(1)
    )
    trained_count = int(active.sample_count) if active is not None else 0
    if total - trained_count < every_n:
        return None

    pending = int(
        await session.scalar(
            select(func.count())
            .select_from(TaskJob)
            .where(
                TaskJob.job_type == "train",
                TaskJob.status.in_(
                    (TaskStatus.PENDING.value, TaskStatus.RUNNING.value)
                ),
            )
        )
        or 0
    )
    if pending:
        return None

    job_id = await task_manager.submit(
        "train",
        {"auto_recompute": True, "trigger": "auto_retrain"},
    )
    logger.info(
        "Auto retrain queued (job=%s, user_rates=%s, last_sample_count=%s)",
        job_id,
        total,
        trained_count,
    )
    return job_id


__all__ = ["MIN_CLASS_SAMPLES", "maybe_trigger_auto_retrain"]
