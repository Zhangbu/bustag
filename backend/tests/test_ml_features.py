"""Feature engineering and sample loading tests."""

from __future__ import annotations

from datetime import date

import numpy as np
from app.ml.features import (
    EMPTY_TAG_TOKEN,
    ItemFeatureRecord,
    build_pipeline,
    extract_feature_names,
    load_new_unrated_samples,
    load_recommendation_samples,
    load_system_rated_samples,
    load_training_samples,
    load_unrated_samples,
    records_to_matrix,
)
from app.models import RateType, RateValue
from helpers import add_rate, create_item
from httpx import AsyncClient


def _record(
    index: int,
    *,
    tags: list[str] | None = None,
    series: str | None = None,
    length: int | None = None,
    year: int | None = None,
    label: int | None = None,
) -> ItemFeatureRecord:
    return ItemFeatureRecord(
        item_id=index,
        fanhao=f"FEAT-{index:03d}",
        tags=tags or [],
        series_prefix=series,
        length_minutes=length,
        release_year=year,
        label=label,
    )


async def test_feature_loaders_partition_samples(app_session) -> None:
    liked = await create_item(
        app_session,
        "FEAT-001",
        tags={"star": ["三上 悠亚"], "genre": ["中文 标签"]},
        series_prefix="ABC",
        release_date=date(2021, 5, 6),
    )
    await add_rate(
        app_session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    unrated = await create_item(app_session, "FEAT-002")
    system = await create_item(app_session, "FEAT-003")
    await add_rate(
        app_session,
        system,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.DISLIKE),
        score=0.1,
    )
    await app_session.commit()

    training = await load_training_samples(app_session)
    assert len(training) == 1
    record = training[0]
    assert record.item_id == liked.id
    assert record.label == int(RateValue.LIKE)
    assert record.release_year == 2021
    assert record.tags == sorted(["star:三上 悠亚", "genre:中文 标签"])
    assert "star:三上 悠亚" in record.tag_text
    assert record.rated_at is not None

    unrated_records = await load_unrated_samples(app_session)
    assert {item.item_id for item in unrated_records} == {unrated.id, system.id}
    assert all(item.label is None for item in unrated_records)

    new_records = await load_new_unrated_samples(app_session)
    assert [item.item_id for item in new_records] == [unrated.id]

    system_records = await load_system_rated_samples(app_session)
    assert [item.item_id for item in system_records] == [system.id]

    recompute = await load_recommendation_samples(app_session, recompute_existing=True)
    assert {item.item_id for item in recompute} == {unrated.id, system.id}
    fresh = await load_recommendation_samples(app_session, recompute_existing=False)
    assert [item.item_id for item in fresh] == [unrated.id]


def test_tag_tokens_preserve_spaces_and_unknown_categories() -> None:
    records = [
        _record(
            1,
            tags=["star:Alice Smith", "genre:中文 标签"],
            series="ABC",
            length=120,
            year=2020,
            label=1,
        ),
        _record(
            2,
            tags=["star:Bob", "genre:Drama"],
            series="DEF",
            length=None,
            year=2019,
            label=0,
        ),
        _record(
            3,
            tags=["star:Alice Smith"],
            series="ABC",
            length=90,
            year=2021,
            label=1,
        ),
        _record(4, tags=["genre:Comedy"], series="DEF", label=0),
    ]
    matrix = records_to_matrix(records)
    assert matrix.shape == (4, 4)

    pipeline = build_pipeline(_logistic())
    pipeline.fit(matrix, np.asarray([record.label for record in records]))
    names = extract_feature_names(pipeline)
    assert "star:Alice Smith" in names
    assert "genre:中文 标签" in names
    assert "series:ABC" in names
    assert "length_minutes" in names
    assert "release_year" in names

    unseen = records_to_matrix(
        [
            _record(
                99,
                tags=["star:Brand New Person", "genre:Never Seen"],
                series="ZZZ",
                length=None,
                year=None,
            )
        ]
    )
    probabilities = pipeline.predict_proba(unseen)
    assert probabilities.shape == (1, 2)
    assert np.isfinite(probabilities).all()
    assert 0.0 <= float(probabilities[0, 1]) <= 1.0


def test_empty_tags_use_sentinel_token() -> None:
    record = _record(1)
    assert record.tag_text == EMPTY_TAG_TOKEN
    matrix = records_to_matrix([record])
    assert matrix.shape == (1, 4)


def _logistic():
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(max_iter=200)


async def test_ml_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/ml/models")).status_code == 401
