"""Items, tagging list, search, detail and tag aggregate API tests."""

from __future__ import annotations

import json
from datetime import date

from app.models import RateType, RateValue
from helpers import add_local, add_rate, add_rule, create_item
from httpx import AsyncClient


async def test_recommendations_filtering_blacklist_and_whitelist(
    auth_client: AsyncClient, app_session
) -> None:
    strong = await create_item(
        app_session,
        "AAA-001",
        title="Alice drama",
        tags={"star": ["Alice"], "genre": ["Drama"]},
    )
    weak = await create_item(
        app_session,
        "BBB-002",
        title="Comedy item",
        tags={"genre": ["Comedy"]},
    )
    blocked = await create_item(
        app_session,
        "CCC-003",
        tags={"star": ["Alice"], "genre": ["Comedy"]},
    )
    await add_rate(
        app_session,
        strong,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.9,
        explain=json.dumps([{"feature": "star:Alice", "weight": 0.5}]),
    )
    await add_rate(
        app_session,
        weak,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.4,
    )
    await add_rate(
        app_session,
        blocked,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.95,
    )
    add_rule(app_session, "blacklist", "genre", "Comedy")
    add_rule(app_session, "whitelist", "star", "Alice")
    await app_session.commit()

    response = await auth_client.get(
        "/api/v1/items/recommendations", params={"like": 1, "min_score": 0.5}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert [item["fanhao"] for item in body["items"]] == ["AAA-001"]
    item = body["items"][0]
    assert item["score"] == 0.9
    assert item["whitelisted"] is True
    assert item["explain"] == [{"feature": "star:Alice", "weight": 0.5}]
    assert item["tags"]["star"] == ["Alice"]
    assert item["rate"]["rate_type"] == int(RateType.SYSTEM_RATE)

    # min_score no longer excludes the weaker item, but the blacklist still does.
    no_min = await auth_client.get("/api/v1/items/recommendations", params={"like": 1})
    assert [item["fanhao"] for item in no_min.json()["items"]] == ["AAA-001"]


async def test_recommendations_sort_by_score_and_id(
    auth_client: AsyncClient, app_session
) -> None:
    low = await create_item(app_session, "SORT-001")
    high = await create_item(app_session, "SORT-002")
    await add_rate(
        app_session,
        low,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.2,
    )
    await add_rate(
        app_session,
        high,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.8,
    )
    await app_session.commit()

    by_score = await auth_client.get("/api/v1/items/recommendations", params={"sort": "score"})
    assert [item["fanhao"] for item in by_score.json()["items"]] == ["SORT-002", "SORT-001"]

    by_id = await auth_client.get("/api/v1/items/recommendations", params={"sort": "id"})
    assert [item["fanhao"] for item in by_id.json()["items"]] == ["SORT-002", "SORT-001"]


async def test_tagging_filters_and_uncertain_sort(
    auth_client: AsyncClient, app_session
) -> None:
    unrated = await create_item(app_session, "TAG-001")
    liked = await create_item(app_session, "TAG-002")
    disliked = await create_item(app_session, "TAG-003")
    uncertain_mid = await create_item(app_session, "TAG-004")
    uncertain_high = await create_item(app_session, "TAG-005")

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
        uncertain_mid,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.55,
    )
    await add_rate(
        app_session,
        uncertain_high,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.95,
    )
    await app_session.commit()

    unrated_resp = await auth_client.get("/api/v1/items/tagging", params={"filter": "unrated"})
    assert unrated_resp.status_code == 200
    assert {item["fanhao"] for item in unrated_resp.json()["items"]} == {
        "TAG-001",
        "TAG-004",
        "TAG-005",
    }

    liked_resp = await auth_client.get("/api/v1/items/tagging", params={"filter": "liked"})
    assert [item["fanhao"] for item in liked_resp.json()["items"]] == ["TAG-002"]

    disliked_resp = await auth_client.get("/api/v1/items/tagging", params={"filter": "disliked"})
    assert [item["fanhao"] for item in disliked_resp.json()["items"]] == ["TAG-003"]

    uncertainty = await auth_client.get(
        "/api/v1/items/tagging", params={"filter": "unrated", "sort": "uncertain"}
    )
    fanhaos = [item["fanhao"] for item in uncertainty.json()["items"]]
    assert fanhaos[:2] == ["TAG-004", "TAG-005"]
    assert fanhaos[-1] == "TAG-001"
    assert unrated.id and liked.id and disliked.id


async def test_global_search_dimensions(auth_client: AsyncClient, app_session) -> None:
    first = await create_item(
        app_session,
        "SEARCH-001",
        title="Special Drama",
        tags={"star": ["Alice"], "genre": ["Drama"]},
        release_date=date(2020, 1, 15),
        series_prefix="SEARCH",
    )
    second = await create_item(
        app_session,
        "OTHER-002",
        title="Other Comedy",
        tags={"star": ["Bob"], "genre": ["Comedy"]},
        release_date=date(2024, 6, 1),
        series_prefix="OTHER",
    )
    await add_rate(
        app_session,
        first,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    await add_rate(
        app_session,
        second,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.DISLIKE),
    )
    await app_session.commit()

    by_q = await auth_client.get("/api/v1/items", params={"q": "Special"})
    assert [item["fanhao"] for item in by_q.json()["items"]] == ["SEARCH-001"]

    by_fanhao = await auth_client.get("/api/v1/items", params={"q": "OTHER-"})
    assert [item["fanhao"] for item in by_fanhao.json()["items"]] == ["OTHER-002"]

    by_tag = await auth_client.get(
        "/api/v1/items", params={"tag_type": "star", "tag_value": "Alice"}
    )
    assert [item["fanhao"] for item in by_tag.json()["items"]] == ["SEARCH-001"]

    by_series = await auth_client.get("/api/v1/items", params={"series_prefix": "OTHER"})
    assert [item["fanhao"] for item in by_series.json()["items"]] == ["OTHER-002"]

    by_date = await auth_client.get(
        "/api/v1/items", params={"date_from": "2024-01-01", "date_to": "2024-12-31"}
    )
    assert [item["fanhao"] for item in by_date.json()["items"]] == ["OTHER-002"]

    liked = await auth_client.get("/api/v1/items", params={"rate_status": "liked"})
    assert [item["fanhao"] for item in liked.json()["items"]] == ["SEARCH-001"]

    disliked = await auth_client.get("/api/v1/items", params={"rate_status": "disliked"})
    assert [item["fanhao"] for item in disliked.json()["items"]] == ["OTHER-002"]

    unrated = await auth_client.get("/api/v1/items", params={"rate_status": "unrated"})
    assert unrated.json()["total"] == 0


async def test_item_detail_includes_tags_local_meta_and_explain(
    auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(
        app_session,
        "DETAIL-001",
        title="Detailed item",
        tags={"star": ["Alice"], "maker": ["Maker"]},
    )
    item.meta_json = json.dumps({"sample": "value"})
    await add_rate(
        app_session,
        item,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.77,
        explain=json.dumps([{"feature": "maker:Maker", "weight": 0.2}]),
    )
    local = await add_local(app_session, item, "/media/DETAIL-001.mp4", size=2048, view_times=4)
    await app_session.commit()

    response = await auth_client.get(f"/api/v1/items/{item.id}")
    assert response.status_code == 200
    body = response.json()
    assert body["fanhao"] == "DETAIL-001"
    assert body["tags"]["star"] == ["Alice"]
    assert body["meta"] == {"sample": "value"}
    assert body["local"]["id"] == local.id
    assert body["local"]["view_times"] == 4
    assert body["score"] == 0.77
    assert body["explain"] == [{"feature": "maker:Maker", "weight": 0.2}]

    missing = await auth_client.get("/api/v1/items/999999")
    assert missing.status_code == 404


async def test_tag_aggregation_and_filters(auth_client: AsyncClient, app_session) -> None:
    first = await create_item(app_session, "TAGS-001", tags={"star": ["Alice"], "genre": ["Drama"]})
    second = await create_item(app_session, "TAGS-002", tags={"star": ["Alice"], "genre": ["Comedy"]})
    await app_session.commit()
    assert first.id and second.id

    all_tags = await auth_client.get("/api/v1/tags")
    assert all_tags.status_code == 200
    body = all_tags.json()
    assert body["total"] == 3
    counts = {(item["type"], item["value"]): item["count"] for item in body["items"]}
    assert counts[("star", "Alice")] == 2
    assert counts[("genre", "Drama")] == 1

    stars = await auth_client.get("/api/v1/tags", params={"type": "star"})
    assert [item["value"] for item in stars.json()["items"]] == ["Alice"]

    search = await auth_client.get("/api/v1/tags", params={"q": "com"})
    assert [item["value"] for item in search.json()["items"]] == ["Comedy"]


async def test_items_endpoints_require_auth(client: AsyncClient) -> None:
    for path in ("/api/v1/items", "/api/v1/items/recommendations", "/api/v1/tags"):
        response = await client.get(path)
        assert response.status_code == 401
