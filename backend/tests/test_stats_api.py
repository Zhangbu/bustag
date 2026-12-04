"""Statistics overview and preference profile tests."""

from __future__ import annotations

from datetime import date

from app.models import RateType, RateValue
from helpers import add_local, add_model, add_rate, create_item
from httpx import AsyncClient


async def test_overview_counts(auth_client: AsyncClient, app_session) -> None:
    liked = await create_item(
        app_session, "STAT-001", tags={"star": ["Alice"], "genre": ["Drama"]}
    )
    disliked = await create_item(
        app_session, "STAT-002", tags={"star": ["Bob"], "genre": ["Comedy"]}
    )
    recommended = await create_item(
        app_session, "STAT-003", tags={"star": ["Alice"], "genre": ["Drama"]}
    )
    await add_rate(
        app_session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    await add_rate(
        app_session,
        disliked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.DISLIKE),
    )
    await add_rate(
        app_session,
        recommended,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.8,
    )
    await add_local(app_session, liked, "/media/STAT-001.mp4")
    add_model(app_session, "v1", is_active=True, f1=0.77)
    await app_session.commit()

    response = await auth_client.get("/api/v1/stats/overview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_items"] == 3
    assert body["rated_items"] == 2
    assert body["liked_items"] == 1
    assert body["disliked_items"] == 1
    assert body["today_new_items"] == 3
    assert body["today_recommendations"] == 1
    assert body["local_items"] == 1
    assert body["active_model"]["version"] == "v1"
    assert body["active_model"]["f1"] == 0.77


async def test_preferences_top_lists_and_trend(
    auth_client: AsyncClient, app_session
) -> None:
    liked = await create_item(
        app_session,
        "PREF-001",
        tags={"star": ["Alice"], "genre": ["Drama"], "maker": ["Maker A"]},
        series_prefix="PREF",
    )
    disliked = await create_item(
        app_session,
        "PREF-002",
        tags={"star": ["Bob"], "genre": ["Comedy"], "maker": ["Maker B"]},
        series_prefix="OTHER",
    )
    recommended = await create_item(app_session, "PREF-003")
    await add_rate(
        app_session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    await add_rate(
        app_session,
        disliked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.DISLIKE),
    )
    await add_rate(
        app_session,
        recommended,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.6,
    )
    await app_session.commit()

    response = await auth_client.get("/api/v1/stats/preferences")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["liked"]["stars"] == [{"value": "Alice", "count": 1}]
    assert body["liked"]["genres"] == [{"value": "Drama", "count": 1}]
    assert body["liked"]["makers"] == [{"value": "Maker A", "count": 1}]
    assert body["disliked"]["stars"] == [{"value": "Bob", "count": 1}]
    assert body["disliked"]["genres"] == [{"value": "Comedy", "count": 1}]
    assert body["series_prefixes"]["liked"] == [{"value": "PREF", "count": 1}]
    assert body["series_prefixes"]["disliked"] == [{"value": "OTHER", "count": 1}]

    trend = body["trend"]
    assert len(trend["items"]) == 30
    assert len(trend["recommendations"]) == 30
    assert trend["items"][-1]["date"] == date.today().isoformat()
    assert trend["items"][-1]["count"] == 3
    assert trend["recommendations"][-1]["count"] == 1


async def test_stats_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/stats/overview")).status_code == 401
    assert (await client.get("/api/v1/stats/preferences")).status_code == 401
