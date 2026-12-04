"""Dynamic settings API tests."""

from __future__ import annotations

from app.models import AppSetting
from app.services.settings import DEFAULT_SETTINGS
from httpx import AsyncClient
from sqlalchemy import select


async def test_get_settings_merges_defaults_and_masks_secrets(
    auth_client: AsyncClient,
) -> None:
    response = await auth_client.get("/api/v1/settings")
    assert response.status_code == 200
    body = response.json()
    assert body["crawl.count"] == DEFAULT_SETTINGS["crawl.count"]
    assert body["crawl.root_url"] == DEFAULT_SETTINGS["crawl.root_url"]
    assert body["crawl.proxy"] == ""
    assert body["crawl.enabled"] == "false"

    await auth_client.put(
        "/api/v1/settings",
        json={"crawl.proxy": "http://user:pass@proxy.test:8080"},
    )
    masked = (await auth_client.get("/api/v1/settings")).json()
    assert masked["crawl.proxy"] == "***"


async def test_update_settings_flat_and_wrapped(
    auth_client: AsyncClient, app_session
) -> None:
    flat = await auth_client.put(
        "/api/v1/settings",
        json={"crawl.count": 25, "crawl.enabled": True},
    )
    assert flat.status_code == 200, flat.text
    assert flat.json()["crawl.count"] == "25"
    assert flat.json()["crawl.enabled"] == "true"

    wrapped = await auth_client.put(
        "/api/v1/settings",
        json={"settings": {"ml.min_train_samples": 80}},
    )
    assert wrapped.status_code == 200
    assert wrapped.json()["ml.min_train_samples"] == "80"

    async with app_session.begin():
        row = await app_session.scalar(select(AppSetting).where(AppSetting.key == "crawl.count"))
    assert row is not None
    assert row.value == "25"


async def test_masked_secret_is_not_overwritten(auth_client: AsyncClient, app_session) -> None:
    await auth_client.put(
        "/api/v1/settings", json={"crawl.cookie": "session=secret-cookie"}
    )
    echo = await auth_client.put(
        "/api/v1/settings",
        json={"crawl.cookie": "***", "crawl.count": 10},
    )
    assert echo.status_code == 200
    assert echo.json()["crawl.cookie"] == "***"

    async with app_session.begin():
        row = await app_session.scalar(
            select(AppSetting).where(AppSetting.key == "crawl.cookie")
        )
    assert row is not None
    assert row.value == "session=secret-cookie"


async def test_unknown_setting_rejected(auth_client: AsyncClient) -> None:
    response = await auth_client.put(
        "/api/v1/settings", json={"not.a.real.setting": "x"}
    )
    assert response.status_code == 400


async def test_scheduler_reloads_when_enabled(auth_client: AsyncClient, app_env) -> None:
    scheduler = app_env.state.scheduler.scheduler
    assert scheduler.get_job("scheduled-crawl") is None

    await auth_client.put(
        "/api/v1/settings",
        json={"crawl.enabled": True, "crawl.interval_seconds": 120},
    )
    job = scheduler.get_job("scheduled-crawl")
    assert job is not None
    assert job.trigger.interval.total_seconds() == 120

    await auth_client.put("/api/v1/settings", json={"crawl.enabled": False})
    assert scheduler.get_job("scheduled-crawl") is None


async def test_settings_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/settings")).status_code == 401
    assert (await client.put("/api/v1/settings", json={"crawl.count": 1})).status_code == 401
