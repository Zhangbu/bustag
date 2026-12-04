"""Shared test utilities and data factories."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any

from app.core.database import AsyncSessionLocal
from app.ml.features import ItemFeatureRecord, load_training_samples
from app.ml.trainer import register_model, run_training
from app.models import (
    Item,
    ItemRate,
    ItemTag,
    LocalItem,
    ModelVersion,
    PreferenceRule,
    RateType,
    RateValue,
    Tag,
    TaskJob,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def wait_for_job(job_id: int, timeout: float = 5.0) -> TaskJob:
    """Poll until a task job reaches a terminal state."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        async with AsyncSessionLocal() as session:
            job = await session.get(TaskJob, job_id)
            if job is not None and job.status in ("completed", "failed"):
                return job
        await asyncio.sleep(0.01)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


class FakeTaskContext:
    """Minimal TaskContext stand-in that records progress updates."""

    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []

    async def update(self, **kwargs: Any) -> None:
        self.updates.append(kwargs)


async def create_item(
    session: AsyncSession,
    fanhao: str,
    *,
    title: str | None = None,
    tags: dict[str, list[str]] | None = None,
    release_date: date | None = date(2024, 1, 1),
    series_prefix: str | None = None,
    add_date: datetime | None = None,
    source_site: str = "javbus",
    cover_img_url: str | None = "https://img.test/cover.jpg",
    url: str | None = None,
    length_minutes: int | None = None,
) -> Item:
    item = Item(
        fanhao=fanhao,
        title=title or f"Title {fanhao}",
        url=url or f"/{fanhao}",
        release_date=release_date,
        length_minutes=length_minutes,
        series_prefix=series_prefix if series_prefix is not None else fanhao.split("-", 1)[0],
        source_site=source_site,
        cover_img_url=cover_img_url,
    )
    if add_date is not None:
        item.add_date = add_date
    session.add(item)
    await session.flush()

    for tag_type, values in (tags or {}).items():
        for value in values:
            tag = await session.scalar(
                select(Tag).where(Tag.type_ == tag_type, Tag.value == value)
            )
            if tag is None:
                tag = Tag(type_=tag_type, value=value, url=f"/{tag_type}/{value}")
                session.add(tag)
                await session.flush()
            existing = await session.scalar(
                select(ItemTag).where(ItemTag.item_id == item.id, ItemTag.tag_id == tag.id)
            )
            if existing is None:
                session.add(ItemTag(item_id=item.id, tag_id=tag.id))
    await session.flush()
    return item


async def add_rate(
    session: AsyncSession,
    item: Item,
    *,
    rate_type: int = int(RateType.USER_RATE),
    rate_value: int = int(RateValue.LIKE),
    score: float | None = None,
    explain: str | None = None,
    rated_at: datetime | None = None,
    model_version_id: int | None = None,
) -> ItemRate:
    rate = ItemRate(
        item_id=item.id,
        rate_type=rate_type,
        rate_value=rate_value,
        score=score,
        explain_json=explain,
        rated_at=rated_at or datetime.now(),
        model_version_id=model_version_id,
    )
    session.add(rate)
    await session.flush()
    return rate


async def add_local(
    session: AsyncSession,
    item: Item,
    path: str,
    *,
    size: int | None = 1024,
    view_times: int = 0,
) -> LocalItem:
    local = LocalItem(item_id=item.id, path=path, size=size, view_times=view_times)
    session.add(local)
    await session.flush()
    return local


def add_rule(
    session: AsyncSession,
    rule_type: str,
    target_type: str,
    target_value: str,
    *,
    enabled: bool = True,
) -> PreferenceRule:
    rule = PreferenceRule(
        rule_type=rule_type,
        target_type=target_type,
        target_value=target_value,
        enabled=enabled,
    )
    session.add(rule)
    return rule


def add_model(
    session: AsyncSession,
    version: str = "v1",
    *,
    is_active: bool = True,
    f1: float = 0.8,
) -> ModelVersion:
    model = ModelVersion(
        name="LogisticRegression",
        version=version,
        artifact_path=f"/models/{version}.joblib",
        sample_count=100,
        positive_count=60,
        negative_count=40,
        precision=0.81,
        recall=0.79,
        f1=f1,
        roc_auc=0.88,
        metrics_json="{}",
        is_active=is_active,
    )
    session.add(model)
    return model


_LIKED_PROFILES = (
    (["star:Alice Smith", "genre:Drama"], "ALICE"),
    (["star:Carol", "genre:Romance"], "CAROL"),
)
_DISLIKED_PROFILES = (
    (["star:Bob", "genre:Comedy"], "BOB"),
    (["star:Dave", "genre:Horror"], "DAVE"),
)


def synthetic_records(count: int = 72) -> list[ItemFeatureRecord]:
    """Build a balanced, clearly separable synthetic training set."""
    records: list[ItemFeatureRecord] = []
    for index in range(count):
        liked = index % 2 == 0
        profiles = _LIKED_PROFILES if liked else _DISLIKED_PROFILES
        tags, series = profiles[(index // 2) % len(profiles)]
        records.append(
            ItemFeatureRecord(
                item_id=index + 1,
                fanhao=f"SYN-{index:03d}",
                tags=list(tags),
                series_prefix=series,
                length_minutes=60 + (index * 7) % 80,
                release_year=2015 + index % 10,
                label=1 if liked else 0,
            )
        )
    return records


async def seed_ml_dataset(
    session: AsyncSession,
    count: int = 72,
    *,
    prefix: str = "ML",
) -> list[ItemFeatureRecord]:
    """Persist synthetic rated items and return the in-memory records."""
    records = synthetic_records(count)
    for record in records:
        grouped: dict[str, list[str]] = {}
        for token in record.tags:
            tag_type, value = token.split(":", 1)
            grouped.setdefault(tag_type, []).append(value)
        item = await create_item(
            session,
            f"{prefix}-{record.item_id:03d}",
            tags=grouped,
            series_prefix=record.series_prefix,
            release_date=date(record.release_year or 2020, 1, 1),
            length_minutes=record.length_minutes,
        )
        await add_rate(
            session,
            item,
            rate_type=int(RateType.USER_RATE),
            rate_value=int(record.label or 0),
        )
    await session.commit()
    return records


async def train_test_model(session: AsyncSession, *, count: int = 72) -> ModelVersion:
    """Seed synthetic data, train, register and return the active model."""
    await seed_ml_dataset(session, count)
    records = await load_training_samples(session)
    result = await asyncio.to_thread(run_training, records, min_samples=50)
    return await register_model(session, result)


__all__ = [
    "FakeTaskContext",
    "add_local",
    "add_model",
    "add_rate",
    "add_rule",
    "create_item",
    "seed_ml_dataset",
    "synthetic_records",
    "train_test_model",
    "wait_for_job",
]
