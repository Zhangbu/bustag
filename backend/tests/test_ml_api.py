"""Machine-learning REST API integration tests."""

from __future__ import annotations

import json
from pathlib import Path

from app.core.database import AsyncSessionLocal
from app.models import ItemRate, RateType
from helpers import add_model, create_item, seed_ml_dataset, train_test_model, wait_for_job
from httpx import AsyncClient
from sqlalchemy import func, select


async def test_model_list_and_active_are_empty(auth_client: AsyncClient) -> None:
    listing = await auth_client.get("/api/v1/ml/models")
    assert listing.status_code == 200
    assert listing.json() == {"items": [], "active_id": None}

    active = await auth_client.get("/api/v1/ml/models/active")
    assert active.status_code == 200
    assert active.json() == {"active": None}


async def test_train_job_registers_and_activates_model(
    app_env, auth_client: AsyncClient, app_session
) -> None:
    await seed_ml_dataset(app_session, 72)

    submitted = await auth_client.post("/api/v1/ml/train", json={})
    assert submitted.status_code == 200, submitted.text
    job_id = submitted.json()["job_id"]
    assert submitted.json()["job_type"] == "train"

    job = await wait_for_job(job_id, timeout=30)
    assert job.status == "completed", job.error
    result = json.loads(job.result_json)
    assert result["candidate"] in {
        "logistic_regression",
        "hist_gradient_boosting",
        "complement_nb",
    }
    assert Path(result["artifact_path"]).is_file()
    assert result["sample_count"] == 72
    assert len(result["candidates"]) == 3

    listing = (await auth_client.get("/api/v1/ml/models")).json()
    assert len(listing["items"]) == 1
    model = listing["items"][0]
    assert model["is_active"] is True
    assert listing["active_id"] == model["id"]
    assert model["version"] == result["version"]
    assert len(model["metrics"]["candidates"]) == 3
    assert model["metrics"]["selection"]["best"] == result["candidate"]

    active = (await auth_client.get("/api/v1/ml/models/active")).json()["active"]
    assert active["id"] == model["id"]


async def test_recommend_job_scores_new_items(app_env, auth_client: AsyncClient, app_session) -> None:
    await train_test_model(app_session)
    new_items = [
        await create_item(app_session, f"NEW-{index:03d}") for index in range(3)
    ]
    await app_session.commit()

    submitted = await auth_client.post(
        "/api/v1/ml/recommend", json={"recompute_existing": False}
    )
    assert submitted.status_code == 200, submitted.text
    job = await wait_for_job(submitted.json()["job_id"], timeout=30)
    assert job.status == "completed", job.error
    summary = json.loads(job.result_json)
    assert summary["created"] == 3
    assert summary["updated"] == 0

    async with AsyncSessionLocal() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(ItemRate)
            .where(
                ItemRate.rate_type == int(RateType.SYSTEM_RATE),
                ItemRate.item_id.in_([item.id for item in new_items]),
            )
        )
    assert count == 3


async def test_activate_rollback_and_delete_versions(
    app_env, auth_client: AsyncClient, app_session
) -> None:
    await train_test_model(app_session)
    first = (await auth_client.get("/api/v1/ml/models")).json()["items"][0]
    artifact = Path(first["artifact_path"])

    rollback = add_model(app_session, "manual-v2", is_active=False)
    await app_session.commit()
    await app_session.refresh(rollback)

    activated = await auth_client.post(f"/api/v1/ml/models/{rollback.id}/activate")
    assert activated.status_code == 200, activated.text
    assert activated.json()["is_active"] is True
    assert activated.json()["id"] == rollback.id

    active = (await auth_client.get("/api/v1/ml/models/active")).json()["active"]
    assert active["id"] == rollback.id

    blocked = await auth_client.delete(f"/api/v1/ml/models/{rollback.id}")
    assert blocked.status_code == 409

    deleted = await auth_client.delete(f"/api/v1/ml/models/{first['id']}")
    assert deleted.status_code == 200, deleted.text
    assert not artifact.exists()

    missing = await auth_client.delete("/api/v1/ml/models/999999")
    assert missing.status_code == 404
    missing_activate = await auth_client.post("/api/v1/ml/models/999999/activate")
    assert missing_activate.status_code == 404


async def test_train_job_reports_insufficient_samples(
    app_env, auth_client: AsyncClient, app_session
) -> None:
    await seed_ml_dataset(app_session, 10)
    submitted = await auth_client.post("/api/v1/ml/train", json={})
    job = await wait_for_job(submitted.json()["job_id"], timeout=10)
    assert job.status == "failed"
    assert "Not enough training samples" in (job.error or "")


async def test_recommend_job_without_model_fails(
    app_env, auth_client: AsyncClient
) -> None:
    submitted = await auth_client.post("/api/v1/ml/recommend", json={})
    job = await wait_for_job(submitted.json()["job_id"], timeout=10)
    assert job.status == "failed"
    assert "No active model version" in (job.error or "")


async def test_ml_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/ml/models")).status_code == 401
    assert (await client.get("/api/v1/ml/models/active")).status_code == 401
    assert (await client.post("/api/v1/ml/train", json={})).status_code == 401
    assert (await client.post("/api/v1/ml/recommend", json={})).status_code == 401
    assert (await client.post("/api/v1/ml/models/1/activate")).status_code == 401
    assert (await client.delete("/api/v1/ml/models/1")).status_code == 401
