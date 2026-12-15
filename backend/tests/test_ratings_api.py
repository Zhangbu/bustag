"""Rating / correction / undo / batch API tests."""

from __future__ import annotations

from app.models import ItemRate, RateType, RateValue
from helpers import add_rate, create_item
from httpx import AsyncClient
from sqlalchemy import func, select


async def test_rate_item_upserts_and_undo(auth_client: AsyncClient, app_session) -> None:
    item = await create_item(app_session, "RATE-001")
    await app_session.commit()

    first = await auth_client.post(f"/api/v1/ratings/{item.id}", json={"rate_value": 1})
    assert first.status_code == 200, first.text
    assert first.json()["rate_type"] == int(RateType.USER_RATE)
    assert first.json()["rate_value"] == int(RateValue.LIKE)

    second = await auth_client.post(f"/api/v1/ratings/{item.id}", json={"rate_value": 0})
    assert second.status_code == 200
    assert second.json()["rate_value"] == int(RateValue.DISLIKE)

    async with app_session.begin():
        rates = (await app_session.scalars(select(ItemRate))).all()
    assert len(rates) == 1
    assert rates[0].rate_value == int(RateValue.DISLIKE)

    undo = await auth_client.delete(f"/api/v1/ratings/{item.id}")
    assert undo.status_code == 200
    assert undo.json()["message"] == "Rating removed"

    again = await auth_client.delete(f"/api/v1/ratings/{item.id}")
    assert again.status_code == 404

    invalid = await auth_client.post(f"/api/v1/ratings/{item.id}", json={"rate_value": 2})
    assert invalid.status_code == 422
    missing = await auth_client.post("/api/v1/ratings/999999", json={"rate_value": 1})
    assert missing.status_code == 404


async def test_rating_strength_is_persisted_and_returned(
    auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(app_session, "STR-001")
    other = await create_item(app_session, "STR-002")
    await app_session.commit()

    strong = await auth_client.post(
        f"/api/v1/ratings/{item.id}", json={"rate_value": 1, "strength": 2}
    )
    assert strong.status_code == 200, strong.text
    assert strong.json()["strength"] == 2

    detail = await auth_client.get(f"/api/v1/items/{item.id}")
    assert detail.status_code == 200
    assert detail.json()["strength"] == 2
    assert detail.json()["rate"]["strength"] == 2

    reset = await auth_client.post(
        f"/api/v1/ratings/{item.id}", json={"rate_value": 0}
    )
    assert reset.status_code == 200
    assert reset.json()["strength"] == 1

    too_strong = await auth_client.post(
        f"/api/v1/ratings/{item.id}", json={"rate_value": 1, "strength": 3}
    )
    assert too_strong.status_code == 422
    too_weak = await auth_client.post(
        f"/api/v1/ratings/{item.id}", json={"rate_value": 1, "strength": 0}
    )
    assert too_weak.status_code == 422

    batch = await auth_client.post(
        "/api/v1/ratings/batch",
        json={"item_ids": [item.id, other.id], "rate_value": 1, "strength": 2},
    )
    assert batch.status_code == 200, batch.text

    async with app_session.begin():
        rates = (
            await app_session.scalars(
                select(ItemRate).where(ItemRate.item_id.in_([item.id, other.id]))
            )
        ).all()
    assert {rate.strength for rate in rates} == {2}


async def test_correct_recommendation_can_accept_or_reverse(
    auth_client: AsyncClient, app_session
) -> None:
    accepted = await create_item(app_session, "CORR-001")
    reversed_item = await create_item(app_session, "CORR-002")
    plain = await create_item(app_session, "CORR-003")
    await add_rate(
        app_session,
        accepted,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.9,
    )
    await add_rate(
        app_session,
        reversed_item,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.8,
    )
    await app_session.commit()

    ok = await auth_client.post(
        f"/api/v1/ratings/{accepted.id}/correct", json={"is_correct": True}
    )
    assert ok.status_code == 200
    assert ok.json()["rate_type"] == int(RateType.USER_RATE)
    assert ok.json()["rate_value"] == int(RateValue.LIKE)

    flipped = await auth_client.post(
        f"/api/v1/ratings/{reversed_item.id}/correct", json={"is_correct": False}
    )
    assert flipped.status_code == 200
    assert flipped.json()["rate_type"] == int(RateType.USER_RATE)
    assert flipped.json()["rate_value"] == int(RateValue.DISLIKE)

    no_recommendation = await auth_client.post(
        f"/api/v1/ratings/{plain.id}/correct", json={"is_correct": True}
    )
    assert no_recommendation.status_code == 400


async def test_batch_rating(auth_client: AsyncClient, app_session) -> None:
    first = await create_item(app_session, "BATCH-001")
    second = await create_item(app_session, "BATCH-002")
    await app_session.commit()

    response = await auth_client.post(
        "/api/v1/ratings/batch",
        json={"item_ids": [first.id, second.id, 999999], "rate_value": 1},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["updated"] == 2
    assert body["missing"] == [999999]

    async with app_session.begin():
        count = await app_session.scalar(select(func.count()).select_from(ItemRate))
    assert count == 2

    update = await auth_client.post(
        "/api/v1/ratings/batch",
        json={"item_ids": [first.id], "rate_value": 0},
    )
    assert update.status_code == 200

    async with app_session.begin():
        rate = await app_session.scalar(select(ItemRate).where(ItemRate.item_id == first.id))
    assert rate is not None
    assert rate.rate_value == int(RateValue.DISLIKE)

    empty = await auth_client.post(
        "/api/v1/ratings/batch", json={"item_ids": [], "rate_value": 1}
    )
    assert empty.status_code == 422
