"""ORM model constraint, relationship and cascade tests."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from app.models import (
    AppSetting,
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
    User,
)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload


def make_item(fanhao: str = "ABC-001", **overrides) -> Item:
    values = {
        "fanhao": fanhao,
        "title": f"Title {fanhao}",
        "url": f"/{fanhao}",
        "release_date": date(2024, 1, 2),
        "series_prefix": "ABC",
        "cover_img_url": "https://example.test/cover.jpg",
    }
    values.update(overrides)
    return Item(**values)


async def test_item_tag_rate_local_relationships(db_session: AsyncSession) -> None:
    item = make_item()
    star = Tag(type_="star", value="Alice", url="/star/alice")
    genre = Tag(type_="genre", value="Drama", url="/genre/drama")
    db_session.add_all([item, star, genre])
    await db_session.flush()

    db_session.add_all(
        [
            ItemTag(item_id=item.id, tag_id=star.id),
            ItemTag(item_id=item.id, tag_id=genre.id),
            ItemRate(
                item_id=item.id,
                rate_type=int(RateType.USER_RATE),
                rate_value=int(RateValue.LIKE),
                score=0.92,
                explain_json='[{"feature": "star:Alice", "weight": 0.4}]',
            ),
            LocalItem(item_id=item.id, path="/media/ABC-001.mp4", size=123456, view_times=2),
        ]
    )
    await db_session.commit()

    loaded = await db_session.scalar(
        select(Item)
        .where(Item.id == item.id)
        .options(
            selectinload(Item.item_tags).selectinload(ItemTag.tag),
            selectinload(Item.rate),
            selectinload(Item.local_item),
        )
        .execution_options(populate_existing=True)
    )
    assert loaded is not None
    assert {link.tag.value for link in loaded.item_tags} == {"Alice", "Drama"}
    assert loaded.rate is not None
    assert loaded.rate.rate_value == int(RateValue.LIKE)
    assert loaded.local_item is not None
    assert loaded.local_item.view_times == 2

    # Convenience many-to-many view.
    refreshed = await db_session.scalar(
        select(Item)
        .where(Item.id == item.id)
        .options(selectinload(Item.tags))
        .execution_options(populate_existing=True)
    )
    assert refreshed is not None
    assert {tag.value for tag in refreshed.tags} == {"Alice", "Drama"}


async def test_item_fanhao_is_unique(db_session: AsyncSession) -> None:
    db_session.add(make_item("DUP-001", url="/DUP-001-a"))
    await db_session.commit()

    db_session.add(make_item("DUP-001", url="/DUP-001-b"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_tag_type_value_is_unique(db_session: AsyncSession) -> None:
    db_session.add(Tag(type_="star", value="Alice"))
    await db_session.commit()

    db_session.add(Tag(type_="star", value="Alice", url="/star/alice-2"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Same value with a different namespace is allowed.
    db_session.add(Tag(type_="director", value="Alice"))
    await db_session.commit()


async def test_item_tag_and_rate_are_unique(db_session: AsyncSession) -> None:
    item = make_item()
    tag = Tag(type_="genre", value="Drama")
    db_session.add_all([item, tag])
    await db_session.flush()
    item_id, tag_id = item.id, tag.id

    db_session.add(ItemTag(item_id=item_id, tag_id=tag_id))
    await db_session.commit()

    db_session.add(ItemTag(item_id=item_id, tag_id=tag_id))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    db_session.add(ItemRate(item_id=item_id, rate_type=1, rate_value=1))
    await db_session.commit()

    db_session.add(ItemRate(item_id=item_id, rate_type=2, rate_value=0))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_deleting_item_cascades_children(db_session: AsyncSession) -> None:
    item = make_item()
    tag = Tag(type_="star", value="Alice")
    db_session.add_all([item, tag])
    await db_session.flush()
    db_session.add_all(
        [
            ItemTag(item_id=item.id, tag_id=tag.id),
            ItemRate(item_id=item.id, rate_type=1, rate_value=1),
            LocalItem(item_id=item.id, path="/media/ABC-001.mp4"),
        ]
    )
    await db_session.commit()

    await db_session.delete(item)
    await db_session.commit()

    for model in (ItemTag, ItemRate, LocalItem):
        count = await db_session.scalar(select(func.count()).select_from(model))
        assert count == 0, model.__name__
    # Tags are shared vocabulary and must survive item deletion.
    assert await db_session.scalar(select(func.count()).select_from(Tag)) == 1


async def test_model_version_and_task_job_fields(db_session: AsyncSession) -> None:
    version = ModelVersion(
        name="LogisticRegression",
        version="v1",
        artifact_path="/models/v1.joblib",
        sample_count=100,
        positive_count=60,
        negative_count=40,
        precision=0.8,
        recall=0.7,
        f1=0.75,
        roc_auc=0.85,
        is_active=True,
        metrics_json="{}",
    )
    job = TaskJob(job_type="crawl", status="pending", message="queued")
    user = User(username="tester", password_hash="$argon2-fake", is_admin=False)
    rule = PreferenceRule(rule_type="blacklist", target_type="star", target_value="Bob")
    setting = AppSetting(key="download.count", value="100")
    db_session.add_all([version, job, user, rule, setting])
    await db_session.commit()

    assert version.created_at is not None
    assert job.created_at is not None
    assert job.is_terminal is False
    assert user.created_at is not None
    assert setting.updated_at is not None

    version_id = version.id
    item = make_item("LINK-001")
    db_session.add(item)
    await db_session.flush()
    db_session.add(
        ItemRate(item_id=item.id, rate_type=2, rate_value=1, model_version_id=version_id)
    )
    await db_session.commit()

    rate = await db_session.scalar(select(ItemRate).where(ItemRate.item_id == item.id))
    assert rate is not None
    assert rate.model_version_id == version_id

    # Deleting a model version nulls the reference, keeping the rating.
    await db_session.delete(version)
    await db_session.commit()
    await db_session.refresh(rate)
    assert rate.model_version_id is None


async def test_preference_rule_unique(db_session: AsyncSession) -> None:
    db_session.add(PreferenceRule(rule_type="whitelist", target_type="star", target_value="Alice"))
    await db_session.commit()

    db_session.add(PreferenceRule(rule_type="whitelist", target_type="star", target_value="Alice"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_defaults_applied(db_session: AsyncSession) -> None:
    item = Item(fanhao="DEF-001", title="t", url="/DEF-001", add_date=datetime(2024, 1, 1))
    db_session.add(item)
    await db_session.commit()
    assert item.source_site == "javbus"
    assert item.id is not None
