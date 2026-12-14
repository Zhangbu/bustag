"""Item-to-item similarity API tests (model and TF-IDF fallback paths)."""

from __future__ import annotations

import pytest
from helpers import create_item, train_test_model
from httpx import AsyncClient


async def test_similar_items_tfidf_fallback_without_model(
    auth_client: AsyncClient, app_session
) -> None:
    tags = {"star": ["Alice"], "genre": ["Drama"]}
    target = await create_item(app_session, "SIM-001", tags=tags, series_prefix="SIM")
    candidate = await create_item(app_session, "SIM-002", tags=tags, series_prefix="SIM")
    unrelated = await create_item(
        app_session,
        "SIM-003",
        tags={"star": ["Bob"], "genre": ["Comedy"]},
        series_prefix="OTHER",
    )
    await app_session.commit()

    response = await auth_client.get(f"/api/v1/items/{target.id}/similar")
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    assert items[0]["id"] == candidate.id
    assert items[0]["similarity"] == pytest.approx(1.0)
    assert target.id not in {item["id"] for item in items}

    # No shared tags means no positive similarity, so the result is empty.
    limited = await auth_client.get(
        f"/api/v1/items/{unrelated.id}/similar", params={"limit": 1}
    )
    assert limited.status_code == 200
    assert len(limited.json()["items"]) == 0


async def test_similar_items_uses_active_model_features(
    auth_client: AsyncClient, app_session
) -> None:
    await train_test_model(app_session)
    tags = {
        "star": ["Alice Smith", "Bob"],
        "genre": ["Drama", "Comedy"],
    }
    target = await create_item(
        app_session, "SIM-MODEL-001", tags=tags, series_prefix="SIMX"
    )
    candidate = await create_item(
        app_session, "SIM-MODEL-002", tags=tags, series_prefix="SIMX"
    )
    await create_item(
        app_session,
        "SIM-MODEL-003",
        tags={"star": ["Carol"], "genre": ["Romance"]},
        series_prefix="SIMX",
    )
    await app_session.commit()

    response = await auth_client.get(
        f"/api/v1/items/{target.id}/similar", params={"limit": 5}
    )
    assert response.status_code == 200, response.text
    items = response.json()["items"]

    assert items
    assert items[0]["id"] == candidate.id
    assert items[0]["similarity"] > 0.9
    assert target.id not in {item["id"] for item in items}
    assert all(0.0 <= item["similarity"] <= 1.0 for item in items)


async def test_similar_items_missing_item_returns_404(
    auth_client: AsyncClient,
) -> None:
    response = await auth_client.get("/api/v1/items/999999/similar")
    assert response.status_code == 404


async def test_similar_items_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/items/1/similar")).status_code == 401
