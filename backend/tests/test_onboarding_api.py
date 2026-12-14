"""Cold-start onboarding status / apply API tests."""

from __future__ import annotations

from app.models import ItemRate, PreferenceRule, RateType, RateValue
from helpers import add_rate, create_item, train_test_model
from httpx import AsyncClient
from sqlalchemy import func, select


async def test_onboarding_status_empty_database(auth_client: AsyncClient) -> None:
    response = await auth_client.get("/api/v1/ml/onboarding/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user_rated_count"] == 0
    assert body["min_train_samples"] == 50
    assert body["has_active_model"] is False
    assert body["needs_onboarding"] is True
    assert body["top_stars"] == []
    assert body["top_genres"] == []


async def test_onboarding_status_includes_popular_tags(
    auth_client: AsyncClient, app_session
) -> None:
    await create_item(app_session, "ONB-TAG-001", tags={"star": ["Alice"], "genre": ["Drama"]})
    await create_item(app_session, "ONB-TAG-002", tags={"star": ["Alice"], "genre": ["Drama"]})
    await create_item(app_session, "ONB-TAG-003", tags={"star": ["Bob"], "genre": ["Comedy"]})
    await app_session.commit()

    body = (await auth_client.get("/api/v1/ml/onboarding/status")).json()
    assert body["top_stars"][0] == {
        "type": "star",
        "value": "Alice",
        "url": "/star/Alice",
        "count": 2,
    }
    assert body["top_genres"][0]["value"] == "Drama"
    assert body["top_genres"][0]["count"] == 2


async def test_onboarding_status_with_active_model(
    auth_client: AsyncClient, app_session
) -> None:
    await train_test_model(app_session)
    body = (await auth_client.get("/api/v1/ml/onboarding/status")).json()
    assert body["has_active_model"] is True
    assert body["user_rated_count"] == 72
    assert body["needs_onboarding"] is False


async def test_onboarding_apply_writes_rules_and_seeds_recommendations(
    auth_client: AsyncClient, app_session
) -> None:
    liked = await create_item(
        app_session,
        "ONB-APPLY-001",
        tags={"star": ["Alice"], "genre": ["Drama"]},
    )
    seeded = await create_item(
        app_session,
        "ONB-APPLY-002",
        tags={"star": ["Alice"], "genre": ["Drama"]},
    )
    await add_rate(
        app_session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.DISLIKE),
    )
    await app_session.commit()

    response = await auth_client.post(
        "/api/v1/ml/onboarding/apply",
        json={
            "liked_stars": ["Alice"],
            "liked_genres": ["Drama"],
            "disliked_genres": ["Comedy"],
            "seed_recommendations": True,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"rules_created": 3, "seeded_recommendations": 1}

    async with app_session.begin():
        rules = (await app_session.scalars(select(PreferenceRule))).all()
    assert {(rule.rule_type, rule.target_type, rule.target_value) for rule in rules} == {
        ("whitelist", "star", "Alice"),
        ("whitelist", "genre", "Drama"),
        ("blacklist", "genre", "Comedy"),
    }

    async with app_session.begin():
        rates = {
            rate.item_id: rate
            for rate in (await app_session.scalars(select(ItemRate))).all()
        }
    # The user's own label is never overwritten.
    assert rates[liked.id].rate_type == int(RateType.USER_RATE)
    assert rates[liked.id].rate_value == int(RateValue.DISLIKE)

    seeded_rate = rates[seeded.id]
    assert seeded_rate.rate_type == int(RateType.SYSTEM_RATE)
    assert seeded_rate.rate_value == int(RateValue.LIKE)
    assert seeded_rate.score == 0.95
    assert "rule:whitelist:star:Alice" in (seeded_rate.explain_json or "")
    assert "rule:whitelist:genre:Drama" in (seeded_rate.explain_json or "")


async def test_onboarding_apply_is_idempotent(
    auth_client: AsyncClient, app_session
) -> None:
    await create_item(
        app_session,
        "ONB-IDEM-001",
        tags={"star": ["Alice"], "genre": ["Drama"]},
    )
    await app_session.commit()
    payload = {
        "liked_stars": ["Alice"],
        "liked_genres": ["Drama"],
        "disliked_genres": ["Comedy"],
        "seed_recommendations": True,
    }

    first = (await auth_client.post("/api/v1/ml/onboarding/apply", json=payload)).json()
    second = (await auth_client.post("/api/v1/ml/onboarding/apply", json=payload)).json()

    assert first == {"rules_created": 3, "seeded_recommendations": 1}
    assert second == {"rules_created": 0, "seeded_recommendations": 0}

    async with app_session.begin():
        rule_count = await app_session.scalar(
            select(func.count()).select_from(PreferenceRule)
        )
        rate_count = await app_session.scalar(
            select(func.count())
            .select_from(ItemRate)
            .where(ItemRate.rate_type == int(RateType.SYSTEM_RATE))
        )
    assert rule_count == 3
    assert rate_count == 1


async def test_onboarding_apply_can_skip_seeding(
    auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(
        app_session, "ONB-NOSEED-001", tags={"star": ["Alice"]}
    )
    await app_session.commit()

    body = (
        await auth_client.post(
            "/api/v1/ml/onboarding/apply",
            json={
                "liked_stars": ["Alice"],
                "seed_recommendations": False,
            },
        )
    ).json()
    assert body == {"rules_created": 1, "seeded_recommendations": 0}

    async with app_session.begin():
        rate = await app_session.scalar(
            select(ItemRate).where(ItemRate.item_id == item.id)
        )
    assert rate is None


async def test_onboarding_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/ml/onboarding/status")).status_code == 401
    assert (
        await client.post("/api/v1/ml/onboarding/apply", json={})
    ).status_code == 401
