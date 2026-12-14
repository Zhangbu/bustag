"""Push-notification service and API tests."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from app.models import RateType, RateValue
from app.services.notifications import resolve_channels, send_notification
from app.tasks import handlers
from httpx import AsyncClient, MockTransport
from tests.helpers import FakeTaskContext, add_rate, create_item


def _settings(**overrides: str) -> dict[str, str]:
    values = {
        "notify.enabled": "true",
        "notify.channels": "",
        "notify.webhook_url": "https://hooks.test/bustag",
        "notify.telegram_token": "123:abc",
        "notify.telegram_chat_id": "42",
        "notify.bark_url": "https://bark.test/key",
        "notify.wecom_url": "https://wecom.test/hook",
    }
    values.update(overrides)
    return values


def test_resolve_channels_prefers_explicit_setting() -> None:
    settings = _settings(**{"notify.channels": "telegram, bark"})
    assert resolve_channels(settings) == ["telegram", "bark"]


def test_resolve_channels_auto_detects_configured_transports() -> None:
    settings = _settings(**{"notify.bark_url": ""})
    assert resolve_channels(settings) == ["webhook", "telegram", "wecom"]


async def test_send_notification_all_channels() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True})

    settings = _settings(**{"notify.channels": "webhook,telegram,bark,wecom"})
    results = await send_notification(
        settings,
        "Crawl finished",
        "2 new items",
        payload={"new_items": 2},
        transport=MockTransport(handler),
    )

    assert [result["channel"] for result in results] == [
        "webhook",
        "telegram",
        "bark",
        "wecom",
    ]
    assert all(result["ok"] for result in results)
    assert len(requests) == 4

    telegram = next(request for request in requests if "api.telegram.org" in str(request.url))
    assert telegram.url.path == "/bot123:abc/sendMessage"
    bark = next(request for request in requests if "bark.test" in str(request.url))
    assert bark.read()
    wecom = next(request for request in requests if "wecom.test" in str(request.url))
    assert b"markdown" in wecom.read()


async def test_send_notification_isolates_channel_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "bark.test" in str(request.url):
            return httpx.Response(500, text="boom")
        if "wecom.test" in str(request.url):
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(200, text="ok")

    settings = _settings(**{"notify.channels": "webhook,telegram,bark,wecom"})
    results = await send_notification(
        settings,
        "title",
        "body",
        transport=MockTransport(handler),
    )
    by_channel = {result["channel"]: result for result in results}

    assert by_channel["webhook"]["ok"] is True
    assert by_channel["telegram"]["ok"] is True
    assert by_channel["bark"]["ok"] is False
    assert by_channel["bark"]["status_code"] == 500
    assert by_channel["wecom"]["ok"] is False
    assert "offline" in (by_channel["wecom"]["error"] or "")


async def test_notification_test_endpoint(
    auth_client: AsyncClient, app_env: object
) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    app_env.state.http_transport = MockTransport(handler)  # type: ignore[attr-defined]
    response = await auth_client.put(
        "/api/v1/settings",
        json={
            "notify.enabled": True,
            "notify.channels": "webhook,telegram",
            "notify.webhook_url": "https://hooks.test/bustag",
            "notify.telegram_token": "123:abc",
            "notify.telegram_chat_id": "42",
        },
    )
    assert response.status_code == 200, response.text

    result = await auth_client.post("/api/v1/notifications/test", json={})
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["ok"] is True
    assert [item["channel"] for item in body["results"]] == ["webhook", "telegram"]
    assert len(seen) == 2


async def test_notification_secrets_are_masked(auth_client: AsyncClient) -> None:
    response = await auth_client.put(
        "/api/v1/settings",
        json={
            "notify.webhook_url": "https://hooks.test/secret",
            "notify.telegram_token": "123:secret",
            "notify.bark_url": "https://bark.test/secret",
            "notify.wecom_url": "https://wecom.test/secret",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    for key in (
        "notify.webhook_url",
        "notify.telegram_token",
        "notify.bark_url",
        "notify.wecom_url",
    ):
        assert body[key] == "***"


async def test_notification_test_requires_auth(client: AsyncClient) -> None:
    response = await client.post("/api/v1/notifications/test", json={})
    assert response.status_code == 401


async def test_crawl_sends_notification_summary(
    app_session: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    scores = {"TOP-001": 0.91, "TOP-002": 0.82, "TOP-003": 0.73, "TOP-004": 0.64}
    for fanhao, score in scores.items():
        item = await create_item(app_session, fanhao)
        await add_rate(
            app_session,
            item,
            rate_type=int(RateType.SYSTEM_RATE),
            rate_value=int(RateValue.LIKE),
            score=score,
        )
    await app_session.commit()

    class FakeSummary:
        def as_dict(self) -> dict[str, Any]:
            return {"items_created": 5, "items_updated": 0, "errors": 0}

    class FakeEngine:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

        async def __aenter__(self) -> FakeEngine:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def crawl(self, **kwargs: Any) -> FakeSummary:
            return FakeSummary()

    async def fake_recommend(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {"created": 4, "updated": 0, "predicted": 4}

    captured: dict[str, Any] = {}

    async def fake_send(settings: Any, title: str, body: str, **kwargs: Any) -> list[dict[str, Any]]:
        captured["title"] = title
        captured["body"] = body
        captured["payload"] = kwargs.get("payload")
        return [{"channel": "webhook", "ok": True, "status_code": 200, "error": None}]

    monkeypatch.setattr(handlers, "AsyncCrawlerEngine", FakeEngine)
    monkeypatch.setattr(handlers, "load_active_model_version", _active_version)
    monkeypatch.setattr(handlers, "recommend_items", fake_recommend)
    monkeypatch.setattr(handlers, "send_notification", fake_send)

    # Persist notification settings for the handler's own session.
    from app.core.database import AsyncSessionLocal
    from app.services.settings import save_app_settings

    async with AsyncSessionLocal() as session:
        await save_app_settings(
            session,
            {
                "notify.enabled": True,
                "notify.channels": "webhook",
                "notify.webhook_url": "https://hooks.test/bustag",
            },
        )

    result = await handlers.crawl_task_handler(
        FakeTaskContext(), {"root_url": "https://example.test"}
    )

    assert result["notification"][0]["ok"] is True
    assert "新增 5 部" in captured["title"]
    assert "新增推荐 4 条" in captured["body"]
    assert "TOP-001" in captured["body"]
    assert "91%" in captured["body"]
    assert captured["payload"]["highlights"][0]["fanhao"] == "TOP-001"


async def _active_version(*args: Any, **kwargs: Any) -> object:
    return object()
