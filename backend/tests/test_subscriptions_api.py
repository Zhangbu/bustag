"""Subscription CRUD, feed and crawl-notification tests."""

from __future__ import annotations

from typing import Any

import pytest
from app.core.database import AsyncSessionLocal
from app.models import Subscription
from app.services.settings import save_app_settings
from app.tasks import handlers
from helpers import FakeTaskContext, create_item
from httpx import AsyncClient
from sqlalchemy import select


async def test_subscription_crud_and_validation(auth_client: AsyncClient) -> None:
    empty = await auth_client.get("/api/v1/subscriptions")
    assert empty.status_code == 200
    assert empty.json() == []

    created = await auth_client.post(
        "/api/v1/subscriptions",
        json={"target_type": "star", "target_value": " Alice "},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["target_type"] == "star"
    assert body["target_value"] == "Alice"
    assert body["enabled"] is True
    assert body["notify"] is True
    assert body["last_checked_at"] is None
    subscription_id = body["id"]

    duplicate = await auth_client.post(
        "/api/v1/subscriptions",
        json={"target_type": "star", "target_value": "Alice"},
    )
    assert duplicate.status_code == 409

    invalid_type = await auth_client.post(
        "/api/v1/subscriptions",
        json={"target_type": "director", "target_value": "Alice"},
    )
    assert invalid_type.status_code == 422
    blank = await auth_client.post(
        "/api/v1/subscriptions",
        json={"target_type": "star", "target_value": "   "},
    )
    assert blank.status_code == 422

    patched = await auth_client.patch(
        f"/api/v1/subscriptions/{subscription_id}",
        json={"enabled": False, "notify": False, "target_value": "Alicia"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["enabled"] is False
    assert patched.json()["notify"] is False
    assert patched.json()["target_value"] == "Alicia"

    other = await auth_client.post(
        "/api/v1/subscriptions",
        json={"target_type": "star", "target_value": "Bob"},
    )
    assert other.status_code == 201
    conflict = await auth_client.patch(
        f"/api/v1/subscriptions/{other.json()['id']}",
        json={"target_value": "Alicia"},
    )
    assert conflict.status_code == 409

    deleted = await auth_client.delete(f"/api/v1/subscriptions/{subscription_id}")
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "Subscription deleted"

    missing_patch = await auth_client.patch(
        f"/api/v1/subscriptions/{subscription_id}", json={"enabled": True}
    )
    assert missing_patch.status_code == 404
    missing_delete = await auth_client.delete(f"/api/v1/subscriptions/{subscription_id}")
    assert missing_delete.status_code == 404


async def test_subscription_feed_matching_unread_and_mark_read(
    auth_client: AsyncClient, app_session
) -> None:
    alice = await create_item(
        app_session,
        "SUB-001",
        tags={"star": ["Alice"], "genre": ["Drama"]},
    )
    series = await create_item(
        app_session, "XYZ-002", series_prefix="XYZ"
    )
    maker = await create_item(
        app_session, "SUB-003", tags={"maker": ["StudioX"]}
    )
    bob = await create_item(app_session, "SUB-004", tags={"star": ["Bob"]})
    await app_session.commit()

    for payload in (
        {"target_type": "star", "target_value": "Alice"},
        {"target_type": "genre", "target_value": "Drama"},
        {"target_type": "series_prefix", "target_value": "XYZ"},
        {"target_type": "maker", "target_value": "StudioX"},
        {"target_type": "star", "target_value": "Bob", "enabled": False},
    ):
        response = await auth_client.post("/api/v1/subscriptions", json=payload)
        assert response.status_code == 201, response.text

    feed = await auth_client.get(
        "/api/v1/subscriptions/feed", params={"page": 1, "page_size": 20}
    )
    assert feed.status_code == 200, feed.text
    body = feed.json()
    assert body["total"] == 3
    assert body["pages"] == 1
    assert body["unread_count"] == 3
    by_id = {item["id"]: item for item in body["items"]}
    assert set(by_id) == {alice.id, series.id, maker.id}
    assert bob.id not in by_id
    assert set(by_id[alice.id]["matched_subscriptions"]) == {
        "star:Alice",
        "genre:Drama",
    }
    assert by_id[series.id]["matched_subscriptions"] == ["series_prefix:XYZ"]
    assert by_id[maker.id]["matched_subscriptions"] == ["maker:StudioX"]

    paged = await auth_client.get(
        "/api/v1/subscriptions/feed", params={"page": 1, "page_size": 2}
    )
    assert paged.status_code == 200
    paged_body = paged.json()
    assert len(paged_body["items"]) == 2
    assert paged_body["total"] == 3
    assert paged_body["pages"] == 2
    assert paged_body["unread_count"] == 3

    marked = await auth_client.post("/api/v1/subscriptions/mark-read")
    assert marked.status_code == 200, marked.text
    assert marked.json()["updated"] == 4

    after_read = await auth_client.get("/api/v1/subscriptions/feed")
    assert after_read.status_code == 200
    assert after_read.json()["unread_count"] == 0

    fresh = await create_item(
        app_session, "SUB-005", tags={"star": ["Alice"]}
    )
    await app_session.commit()

    after_new = await auth_client.get("/api/v1/subscriptions/feed")
    assert after_new.status_code == 200
    new_body = after_new.json()
    assert new_body["total"] == 4
    assert new_body["unread_count"] == 1
    assert new_body["items"][0]["id"] == fresh.id
    assert new_body["items"][0]["matched_subscriptions"] == ["star:Alice"]

    async with app_session.begin():
        disabled = await app_session.scalar(
            select(Subscription).where(Subscription.target_value == "Bob")
        )
        assert disabled is not None
        assert disabled.last_checked_at is None


async def test_crawl_notifies_matching_subscriptions_only(
    app_session: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_session.add_all(
        [
            Subscription(target_type="star", target_value="Alice", notify=True),
            Subscription(target_type="star", target_value="Bob", notify=False),
        ]
    )
    await app_session.commit()

    async with AsyncSessionLocal() as session:
        await save_app_settings(
            session,
            {
                "notify.enabled": True,
                "notify.channels": "webhook",
                "notify.webhook_url": "https://hooks.test/bustag",
                "ml.auto_recommend_after_crawl": False,
            },
        )

    created: dict[str, int] = {}

    class FakeSummary:
        def as_dict(self) -> dict[str, Any]:
            return {
                "items_created": len(created),
                "items_updated": 0,
                "errors": 0,
                "created_item_ids": list(created.values()),
            }

    class FakeEngine:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

        async def __aenter__(self) -> FakeEngine:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def crawl(self, **kwargs: Any) -> FakeSummary:
            async with AsyncSessionLocal() as session:
                alice_item = await create_item(
                    session, "NEW-001", tags={"star": ["Alice"]}
                )
                bob_item = await create_item(
                    session, "NEW-002", tags={"star": ["Bob"]}
                )
                await session.commit()
            created["alice"] = alice_item.id
            created["bob"] = bob_item.id
            return FakeSummary()

    calls: list[dict[str, Any]] = []

    async def fake_send(
        settings: Any,
        title: str,
        body: str,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        calls.append({"title": title, "body": body, **kwargs})
        return [{"channel": "webhook", "ok": True, "status_code": 200, "error": None}]

    monkeypatch.setattr(handlers, "AsyncCrawlerEngine", FakeEngine)
    monkeypatch.setattr(handlers, "send_notification", fake_send)

    result = await handlers.crawl_task_handler(
        FakeTaskContext(), {"root_url": "https://example.test"}
    )

    assert result["subscription_notification"][0]["ok"] is True
    subscription_calls = [
        call for call in calls if "订阅新片提醒" in call["title"]
    ]
    assert len(subscription_calls) == 1
    call = subscription_calls[0]
    assert "NEW-001" in call["body"]
    assert "NEW-002" not in call["body"]
    assert "star:Alice" in call["body"]
    matches = call["payload"]["matches"]
    assert [match["fanhao"] for match in matches] == ["NEW-001"]
    assert matches[0]["matched_subscriptions"] == ["star:Alice"]
