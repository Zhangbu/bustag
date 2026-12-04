"""Prediction, explanation, rule fusion and active-learning tests."""

from __future__ import annotations

import json

import pytest
from app.ml.active_learning import (
    compute_uncertainty,
    rank_unrated_items,
    sort_by_uncertainty,
)
from app.ml.predictor import NoActiveModelError, recommend_items
from app.models import ItemRate, RateType, RateValue
from app.services.settings import save_app_settings
from helpers import add_rate, add_rule, create_item, train_test_model
from sqlalchemy import select


async def _item(session, fanhao: str, tags: dict[str, list[str]], series: str = "TEST"):
    return await create_item(session, fanhao, tags=tags, series_prefix=series)


async def test_recommendations_explanations_and_rule_fusion(app_session) -> None:
    model = await train_test_model(app_session)

    whitelisted = await _item(app_session, "RULE-001", {"star": ["Whitelist Only"]})
    blacklisted = await _item(app_session, "RULE-002", {"star": ["Blacklist Only"]})
    liked = await _item(
        app_session, "RULE-003", {"star": ["Alice Smith"], "genre": ["Drama"]}
    )
    disliked = await _item(
        app_session, "RULE-004", {"star": ["Bob"], "genre": ["Comedy"]}
    )
    user_rated = await _item(app_session, "RULE-005", {"star": ["Alice Smith"]})
    await add_rate(
        app_session,
        user_rated,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.DISLIKE),
    )
    existing_system = await _item(app_session, "RULE-006", {"star": ["Bob"]})
    await add_rate(
        app_session,
        existing_system,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.5,
        explain="[]",
    )
    add_rule(app_session, "whitelist", "star", "Whitelist Only")
    add_rule(app_session, "blacklist", "star", "Blacklist Only")
    await app_session.commit()

    summary = await recommend_items(app_session, recompute_existing=True)
    assert summary["created"] == 4
    assert summary["updated"] == 1
    assert summary["predicted"] == 5
    assert summary["model_version_id"] == model.id

    rates = {
        rate.item_id: rate
        for rate in (
            await app_session.scalars(select(ItemRate))
        ).all()
    }

    white = rates[whitelisted.id]
    assert white.rate_type == int(RateType.SYSTEM_RATE)
    assert white.rate_value == int(RateValue.LIKE)
    assert white.score == pytest.approx(0.95)
    white_explain = json.loads(white.explain_json)
    assert any(reason["feature"].startswith("rule:whitelist:") for reason in white_explain)
    assert any(reason["weight"] == 1.0 for reason in white_explain)

    black = rates[blacklisted.id]
    assert black.rate_value == int(RateValue.DISLIKE)
    assert black.score == pytest.approx(0.05)
    black_explain = json.loads(black.explain_json)
    assert any(reason["feature"].startswith("rule:blacklist:") for reason in black_explain)
    assert any(reason["weight"] == -1.0 for reason in black_explain)

    liked_rate = rates[liked.id]
    assert liked_rate.score is not None and liked_rate.score > 0.5
    assert liked_rate.rate_value == int(RateValue.LIKE)
    liked_explain = json.loads(liked_rate.explain_json)
    assert liked_explain, "model explanations must not be empty"
    assert any(
        reason["feature"] in {"star:Alice Smith", "genre:Drama"}
        for reason in liked_explain
    )

    disliked_rate = rates[disliked.id]
    assert disliked_rate.score is not None and disliked_rate.score < 0.5
    assert disliked_rate.rate_value == int(RateValue.DISLIKE)

    user_rate = rates[user_rated.id]
    assert user_rate.rate_type == int(RateType.USER_RATE)
    assert user_rate.rate_value == int(RateValue.DISLIKE)
    assert user_rate.model_version_id is None

    recomputed = rates[existing_system.id]
    assert recomputed.rate_type == int(RateType.SYSTEM_RATE)
    assert recomputed.model_version_id == model.id
    assert json.loads(recomputed.explain_json) != []


async def test_non_recompute_skips_existing_and_threshold_config(app_session) -> None:
    await train_test_model(app_session)

    await _item(app_session, "THR-001", {"star": ["Alice Smith"]})
    existing = await _item(app_session, "THR-002", {"star": ["Bob"]})
    await add_rate(
        app_session,
        existing,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.5,
        explain="[]",
    )
    await app_session.commit()

    summary = await recommend_items(app_session, recompute_existing=False)
    assert summary["created"] == 1
    assert summary["updated"] == 0

    old = await app_session.scalar(
        select(ItemRate).where(ItemRate.item_id == existing.id)
    )
    assert old.score == pytest.approx(0.5)
    assert old.explain_json == "[]"

    await save_app_settings(app_session, {"ml.recommend_threshold": "1.0"})
    second = await _item(app_session, "THR-003", {"star": ["Alice Smith"]})
    await app_session.commit()
    await recommend_items(app_session, recompute_existing=False)

    second_rate = await app_session.scalar(
        select(ItemRate).where(ItemRate.item_id == second.id)
    )
    assert second_rate.rate_value == int(RateValue.DISLIKE)
    assert second_rate.score is not None and second_rate.score < 1.0


async def test_recommend_requires_active_model(app_session) -> None:
    with pytest.raises(NoActiveModelError, match="No active model"):
        await recommend_items(app_session)


def test_compute_uncertainty_values() -> None:
    assert compute_uncertainty(0.5) == pytest.approx(1.0)
    assert compute_uncertainty(0.0) == pytest.approx(0.0)
    assert compute_uncertainty(1.0) == pytest.approx(0.0)
    assert compute_uncertainty(0.8) == pytest.approx(0.4)
    assert compute_uncertainty(1.5) == pytest.approx(0.0)


def test_sort_by_uncertainty_places_unscored_last() -> None:
    rows = [(1, 0.5), (2, 0.9), (3, None), (4, 0.1)]
    assert sort_by_uncertainty(rows) == [1, 2, 4, 3]


async def test_rank_unrated_items(app_session) -> None:
    uncertain = await create_item(app_session, "ACT-001")
    confident = await create_item(app_session, "ACT-002")
    unscored = await create_item(app_session, "ACT-003")
    labelled = await create_item(app_session, "ACT-004")
    await add_rate(
        app_session,
        uncertain,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.5,
    )
    await add_rate(
        app_session,
        confident,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.99,
    )
    await add_rate(
        app_session,
        labelled,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    await app_session.commit()

    ordered = await rank_unrated_items(app_session)
    assert ordered[0] == uncertain.id
    assert ordered[1] == confident.id
    assert ordered[-1] == unscored.id
    assert labelled.id not in ordered
