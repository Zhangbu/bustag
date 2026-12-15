"""AI taste reports, natural-language search and connectivity tests."""

from __future__ import annotations

import json
from datetime import date, datetime

import httpx
from app.models import (
    AIReport,
    Collection,
    CollectionItem,
    ExternalActivity,
    RateType,
    RateValue,
    Subscription,
)
from app.services.ai import parse_nl_query_rules
from helpers import add_rate, create_item
from httpx import AsyncClient
from sqlalchemy import func, select


def _chat_response(content: str, model: str = "mock-model") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"role": "assistant", "content": content}}],
        },
    )


async def _configure_ai(
    auth_client: AsyncClient,
    *,
    api_base: str = "https://ai.test/v1",
    api_key: str = "secret-key",
    model: str = "test-model",
) -> None:
    response = await auth_client.put(
        "/api/v1/settings",
        json={
            "ai.api_base": api_base,
            "ai.api_key": api_key,
            "ai.model": model,
            "ai.timeout_seconds": "20",
        },
    )
    assert response.status_code == 200, response.text


async def test_ai_settings_mask_api_key(auth_client: AsyncClient) -> None:
    await _configure_ai(auth_client)
    response = await auth_client.get("/api/v1/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["ai.api_base"] == "https://ai.test/v1"
    assert data["ai.model"] == "test-model"
    assert data["ai.api_key"] == "***"

    # Saving the masked placeholder must keep the stored secret intact.
    saved = await auth_client.put(
        "/api/v1/settings",
        json={"ai.api_key": "***", "ai.model": "test-model-2"},
    )
    assert saved.status_code == 200
    assert saved.json()["ai.api_key"] == "***"
    assert saved.json()["ai.model"] == "test-model-2"


def test_rule_parser_handles_chinese_and_english_queries() -> None:
    filters = parse_nl_query_rules(
        "2024年之后片长120分钟以上的Alice高分推荐"
    )
    assert filters["date_from"] == "2024-01-01"
    assert filters["min_length"] == 120
    assert filters["min_score"] == 0.8
    assert filters["rate_status"] == "recommended"
    assert filters["q"] == "Alice"

    english = parse_nl_query_rules("after 2022 under 90 min star:Alice liked")
    assert english["date_from"] == "2022-01-01"
    assert english["max_length"] == 90
    assert english["tag_type"] == "star"
    assert english["tag_value"] == "Alice"
    assert english["rate_status"] == "liked"

    range_filters = parse_nl_query_rules("2020-2022 90分钟以上 评分8分以上")
    assert range_filters["date_from"] == "2020-01-01"
    assert range_filters["date_to"] == "2022-12-31"
    assert range_filters["min_length"] == 90
    assert range_filters["min_score"] == 0.8


async def test_taste_report_local_fallback_and_report_management(
    auth_client: AsyncClient, app_session
) -> None:
    liked = await create_item(
        app_session,
        "TST-001",
        title="Masterpiece",
        tags={"star": ["Alice"], "genre": ["Drama"]},
        series_prefix="TST",
    )
    rate = await add_rate(
        app_session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.9,
    )
    rate.strength = 2
    collection = Collection(name="Favorites", color="pink")
    app_session.add(collection)
    await app_session.flush()
    app_session.add(CollectionItem(collection_id=collection.id, item_id=liked.id))
    app_session.add(
        Subscription(target_type="star", target_value="Alice", enabled=True)
    )
    app_session.add(
        ExternalActivity(
            platform="missav",
            activity_type="favorite",
            url="https://missav.com/alice-001",
            title="Alice External",
            fanhao="EXT-001",
            tags_json=json.dumps(["drama", "hd"]),
            watch_count=3,
            activity_at=datetime(2024, 5, 1, 20, 0, 0),
        )
    )
    await app_session.commit()

    response = await auth_client.post("/api/v1/ai/taste-report")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["report_type"] == "taste_profile"
    assert report["provider"] == "local_fallback"
    assert report["model_name"] is None
    assert report["title"]
    assert "TST-001" in report["content_markdown"]
    assert "Alice" in report["content_markdown"]
    assert "missav" in report["content_markdown"]
    context = report["context_summary"]
    assert context["library"]["strong_likes"] == 1
    assert context["external"]["total_activities"] == 1
    assert context["external"]["by_platform"][0]["platform"] == "missav"
    assert context["collections"][0]["name"] == "Favorites"
    assert context["subscriptions"][0]["target_value"] == "Alice"

    reports = await auth_client.get("/api/v1/ai/reports")
    assert reports.status_code == 200
    listing = reports.json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == report["id"]

    deleted = await auth_client.delete(f"/api/v1/ai/reports/{report['id']}")
    assert deleted.status_code == 200
    assert (await auth_client.delete(f"/api/v1/ai/reports/{report['id']}")).status_code == 404
    remaining = await app_session.scalar(select(func.count(AIReport.id)))
    assert remaining == 0


async def test_taste_report_uses_llm_and_falls_back_on_failure(
    auth_client: AsyncClient, app_env
) -> None:
    await _configure_ai(auth_client)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _chat_response("# AI 深度口味报告\n\n你偏好剧情片。", model="mock-model")

    app_env.state.http_transport = httpx.MockTransport(handler)
    response = await auth_client.post("/api/v1/ai/taste-report")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["provider"] == "llm"
    assert report["model_name"] == "mock-model"
    assert "AI 深度口味报告" in report["content_markdown"]
    assert len(requests) == 1
    sent = requests[0]
    assert str(sent.url) == "https://ai.test/v1/chat/completions"
    assert sent.headers["authorization"] == "Bearer secret-key"
    payload = json.loads(sent.content)
    assert payload["model"] == "test-model"
    assert payload["messages"]

    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "boom"})

    app_env.state.http_transport = httpx.MockTransport(failing_handler)
    fallback = await auth_client.post("/api/v1/ai/taste-report")
    assert fallback.status_code == 200, fallback.text
    assert fallback.json()["provider"] == "local_fallback"
    assert fallback.json()["content_markdown"].startswith("# 我的口味画像报告")

    # force_local bypasses the configured LLM entirely.
    forced = await auth_client.post(
        "/api/v1/ai/taste-report", json={"force_local": True}
    )
    assert forced.status_code == 200
    assert forced.json()["provider"] == "local_fallback"


async def test_nl_search_rule_fallback_executes_filters(
    auth_client: AsyncClient, app_session
) -> None:
    alice_2024 = await create_item(
        app_session,
        "NLS-001",
        title="Alice New",
        tags={"star": ["Alice"]},
        release_date=date(2024, 6, 1),
        length_minutes=130,
    )
    await add_rate(
        app_session,
        alice_2024,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.9,
    )
    await create_item(
        app_session,
        "NLS-002",
        title="Alice Old",
        tags={"star": ["Alice"]},
        release_date=date(2023, 6, 1),
        length_minutes=150,
    )
    bob_2024 = await create_item(
        app_session,
        "NLS-003",
        title="Bob New",
        tags={"star": ["Bob"]},
        release_date=date(2024, 6, 1),
        length_minutes=130,
    )
    await add_rate(
        app_session,
        bob_2024,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.95,
    )
    await app_session.commit()

    response = await auth_client.post(
        "/api/v1/ai/nl-search",
        json={"query": "2024年之后片长120分钟以上的Alice高分推荐", "page": 1, "page_size": 10},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "local_fallback"
    filters = body["parsed_filters"]
    assert filters["tag_type"] == "star"
    assert filters["tag_value"] == "Alice"
    assert filters["date_from"] == "2024-01-01"
    assert filters["min_length"] == 120
    assert filters["min_score"] == 0.8
    assert filters["rate_status"] == "recommended"
    assert body["total"] == 1
    assert [item["fanhao"] for item in body["items"]] == ["NLS-001"]
    assert body["page"] == 1
    assert body["page_size"] == 10
    assert body["pages"] == 1


async def test_nl_search_uses_llm_json_and_falls_back(
    auth_client: AsyncClient, app_env, app_session
) -> None:
    target = await create_item(
        app_session,
        "NLL-001",
        title="LLM Target",
        tags={"star": ["Alice"]},
        release_date=date(2024, 1, 1),
        length_minutes=140,
    )
    await add_rate(
        app_session,
        target,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
    )
    await app_session.commit()
    await _configure_ai(auth_client)

    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        content = json.dumps(
            {
                "q": None,
                "tag_type": "star",
                "tag_value": "Alice",
                "date_from": "2024-01-01",
                "date_to": None,
                "min_length": 120,
                "max_length": None,
                "min_score": None,
                "rate_status": "liked",
            }
        )
        return _chat_response(content)

    app_env.state.http_transport = httpx.MockTransport(handler)
    response = await auth_client.post(
        "/api/v1/ai/nl-search",
        json={"query": "Alice liked 2024 long videos"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "llm"
    assert body["parsed_filters"]["tag_value"] == "Alice"
    assert body["parsed_filters"]["min_length"] == 120
    assert body["parsed_filters"]["rate_status"] == "liked"
    assert [item["fanhao"] for item in body["items"]] == ["NLL-001"]
    assert len(captured) == 1
    sent_payload = json.loads(captured[0].content)
    assert sent_payload["response_format"] == {"type": "json_object"}

    def broken_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json at all")

    app_env.state.http_transport = httpx.MockTransport(broken_handler)
    fallback = await auth_client.post(
        "/api/v1/ai/nl-search",
        json={"query": "Alice 2024年之后 120分钟以上 liked"},
    )
    assert fallback.status_code == 200, fallback.text
    assert fallback.json()["provider"] == "local_fallback"


async def test_ai_connectivity_endpoint(
    auth_client: AsyncClient, app_env
) -> None:
    unconfigured = await auth_client.post("/api/v1/ai/test")
    assert unconfigured.status_code == 200
    assert unconfigured.json()["ok"] is False
    assert unconfigured.json()["configured"] is False
    assert unconfigured.json()["latency_ms"] is None

    await _configure_ai(auth_client)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _chat_response("pong", model="mock-model")

    app_env.state.http_transport = httpx.MockTransport(handler)
    ok_response = await auth_client.post("/api/v1/ai/test")
    assert ok_response.status_code == 200, ok_response.text
    body = ok_response.json()
    assert body["ok"] is True
    assert body["configured"] is True
    assert body["status_code"] == 200
    assert body["model"] == "mock-model"
    assert body["model_name"] == "mock-model"
    assert isinstance(body["latency_ms"], float)
    assert len(requests) == 1
    assert requests[0].headers["authorization"] == "Bearer secret-key"

    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid key"})

    app_env.state.http_transport = httpx.MockTransport(failing_handler)
    failed = await auth_client.post("/api/v1/ai/test")
    assert failed.status_code == 200
    failed_body = failed.json()
    assert failed_body["ok"] is False
    assert failed_body["status_code"] == 401
    assert failed_body["error"] == "HTTP 401"

    # Per-request overrides allow testing unsaved form values.
    override_requests: list[httpx.Request] = []

    def override_handler(request: httpx.Request) -> httpx.Response:
        override_requests.append(request)
        return _chat_response("pong", model="override-model")

    app_env.state.http_transport = httpx.MockTransport(override_handler)
    overridden = await auth_client.post(
        "/api/v1/ai/test",
        json={
            "api_base": "https://override.test/v1",
            "api_key": "other-key",
            "model": "override-model",
        },
    )
    assert overridden.status_code == 200
    assert overridden.json()["ok"] is True
    assert str(override_requests[0].url) == "https://override.test/v1/chat/completions"
    assert override_requests[0].headers["authorization"] == "Bearer other-key"
