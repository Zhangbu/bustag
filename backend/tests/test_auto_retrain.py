"""Automatic incremental retrain trigger tests."""

from __future__ import annotations

from typing import Any

from app.models import RateType, RateValue, TaskJob, TaskStatus
from app.services.retrain import maybe_trigger_auto_retrain
from app.services.settings import save_app_settings
from helpers import add_model, add_rate, create_item, wait_for_job
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


class FakeTaskManager:
    def __init__(self, job_id: int = 101) -> None:
        self.job_id = job_id
        self.submissions: list[tuple[str, dict[str, Any]]] = []

    async def submit(self, job_type: str, payload: dict[str, Any] | None = None) -> int:
        self.submissions.append((job_type, payload or {}))
        return self.job_id


async def _configure(
    session: AsyncSession,
    **overrides: Any,
) -> None:
    values: dict[str, Any] = {
        "ml.auto_retrain_enabled": True,
        "ml.auto_retrain_every_n": 30,
        "ml.min_train_samples": 50,
    }
    values.update(overrides)
    await save_app_settings(session, values)


async def _seed_user_rates(
    session: AsyncSession,
    *,
    likes: int = 25,
    dislikes: int = 25,
    prefix: str = "AUTO",
) -> None:
    for index in range(likes + dislikes):
        item = await create_item(session, f"{prefix}-{index:03d}")
        await add_rate(
            session,
            item,
            rate_value=int(
                RateValue.LIKE if index < likes else RateValue.DISLIKE
            ),
        )
    await session.commit()


async def test_auto_retrain_submits_train_job_when_threshold_met(
    db_session: AsyncSession,
) -> None:
    await _configure(db_session)
    await _seed_user_rates(db_session)
    manager = FakeTaskManager()

    job_id = await maybe_trigger_auto_retrain(db_session, manager)
    assert job_id == 101
    assert manager.submissions == [
        (
            "train",
            {"auto_recompute": True, "trigger": "auto_retrain"},
        )
    ]


async def test_auto_retrain_respects_active_model_sample_count(
    db_session: AsyncSession,
) -> None:
    await _configure(db_session)
    await _seed_user_rates(db_session)
    model = add_model(db_session, "already-trained")
    model.sample_count = 25  # 50 new ratings - 25 trained = 25 < 30
    await db_session.commit()

    manager = FakeTaskManager()
    assert await maybe_trigger_auto_retrain(db_session, manager) is None
    assert manager.submissions == []


async def test_auto_retrain_skips_when_train_job_is_active(
    db_session: AsyncSession,
) -> None:
    await _configure(db_session)
    await _seed_user_rates(db_session)
    db_session.add(
        TaskJob(
            job_type="train",
            status=TaskStatus.RUNNING.value,
            progress=0,
            total=0,
        )
    )
    await db_session.commit()

    manager = FakeTaskManager()
    assert await maybe_trigger_auto_retrain(db_session, manager) is None
    assert manager.submissions == []


async def test_auto_retrain_disabled_does_nothing(
    db_session: AsyncSession,
) -> None:
    await _configure(db_session, **{"ml.auto_retrain_enabled": False})
    await _seed_user_rates(db_session)
    manager = FakeTaskManager()

    assert await maybe_trigger_auto_retrain(db_session, manager) is None
    assert manager.submissions == []


async def test_auto_retrain_requires_both_classes(
    db_session: AsyncSession,
) -> None:
    await _configure(db_session)
    await _seed_user_rates(db_session, likes=50, dislikes=0)
    manager = FakeTaskManager()

    assert await maybe_trigger_auto_retrain(db_session, manager) is None
    assert manager.submissions == []


async def test_auto_retrain_requires_min_samples(
    db_session: AsyncSession,
) -> None:
    await _configure(db_session)
    await _seed_user_rates(db_session, likes=10, dislikes=10)
    manager = FakeTaskManager()

    assert await maybe_trigger_auto_retrain(db_session, manager) is None
    assert manager.submissions == []


async def test_rating_endpoint_queues_auto_retrain(
    app_env, auth_client: AsyncClient, app_session: AsyncSession
) -> None:
    received: list[dict[str, Any]] = []

    async def fake_train(context, payload):
        received.append(payload)
        await context.update(progress=1, total=1, message="fake train done")
        return {"ok": True}

    app_env.state.task_manager.register_handler("train", fake_train)
    await _configure(app_session)
    await _seed_user_rates(app_session)

    item = await create_item(app_session, "AUTO-TRIGGER-001")
    await app_session.commit()

    response = await auth_client.post(
        f"/api/v1/ratings/{item.id}", json={"rate_value": 1}
    )
    assert response.status_code == 200, response.text
    assert response.json()["rate_type"] == int(RateType.USER_RATE)

    async with app_session.begin():
        job = await app_session.scalar(
            select(TaskJob)
            .where(TaskJob.job_type == "train")
            .order_by(TaskJob.id.desc())
        )
    assert job is not None
    await wait_for_job(job.id)
    assert received == [{"auto_recompute": True, "trigger": "auto_retrain"}]
