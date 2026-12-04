"""TaskManager persistence, execution and SSE tests."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from app.core.database import AsyncSessionLocal
from app.models import TaskJob
from app.tasks.manager import TaskContext, TaskManager
from httpx import AsyncClient


async def wait_for_terminal(job_id: int, timeout: float = 5.0) -> TaskJob:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        async with AsyncSessionLocal() as session:
            job = await session.get(TaskJob, job_id)
            if job is not None and job.status in ("completed", "failed"):
                return job
        await asyncio.sleep(0.01)
    raise AssertionError(f"Job {job_id} did not finish within {timeout}s")


async def wait_for_event(
    queue: asyncio.Queue,
    event_name: str,
    timeout: float = 5.0,
) -> list[str]:
    """Drain events until *event_name* arrives, returning every seen event name."""
    seen: list[str] = []
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        event = await asyncio.wait_for(queue.get(), timeout=max(deadline - loop.time(), 0.01))
        seen.append(event.event)
        if event.event == event_name:
            return seen
    raise AssertionError(f"Event {event_name!r} not received within {timeout}s")


@pytest.fixture
async def manager(db_env: Path):
    task_manager = TaskManager()
    await task_manager.start()
    try:
        yield task_manager
    finally:
        await task_manager.stop()


async def test_successful_job_lifecycle(manager: TaskManager) -> None:
    queue = manager.subscribe()

    async def handler(context: TaskContext, payload: dict[str, Any]) -> dict[str, Any]:
        await context.update(progress=1, total=3, message="halfway")
        await context.update(progress=2, total=3, message="almost")
        return {"fanhao": payload["fanhao"], "count": 3}

    manager.register_handler("echo", handler)
    job_id = await manager.submit("echo", {"fanhao": "ABC-123"})

    # Wait for the broadcast, not just the DB commit: the terminal update is
    # committed before it is enqueued to subscribers.
    events = await wait_for_event(queue, "task.completed")
    job = await wait_for_terminal(job_id)

    assert job.status == "completed"
    assert job.progress == job.total == 3
    assert job.started_at is not None
    assert job.finished_at is not None
    assert job.error is None
    assert json.loads(job.result_json) == {"fanhao": "ABC-123", "count": 3}

    assert "task.created" in events
    assert "task.updated" in events
    assert "task.completed" in events


async def test_failing_job_is_marked_failed(manager: TaskManager) -> None:
    async def handler(context: TaskContext, payload: dict[str, Any]) -> None:
        await context.update(progress=1, total=10, message="boom")
        raise ValueError("kaput")

    manager.register_handler("explode", handler)
    job_id = await manager.submit("explode")
    job = await wait_for_terminal(job_id)

    assert job.status == "failed"
    assert "ValueError: kaput" in job.error
    assert job.finished_at is not None
    assert job.progress == 1


async def test_missing_handler_fails_job(manager: TaskManager) -> None:
    job_id = await manager.submit("unknown-job")
    job = await wait_for_terminal(job_id)
    assert job.status == "failed"
    assert "No handler registered" in job.error


async def test_submit_requires_running_manager(db_env: Path) -> None:
    task_manager = TaskManager()
    with pytest.raises(RuntimeError):
        await task_manager.submit("noop")

    await task_manager.start()
    await task_manager.start()  # idempotent
    await task_manager.stop()
    await task_manager.stop()  # idempotent


async def test_task_api_list_and_detail(app_env: Any, auth_client: AsyncClient) -> None:
    manager: TaskManager = app_env.state.task_manager

    async def handler(context: TaskContext, payload: dict[str, Any]) -> dict[str, bool]:
        return {"ready": True}

    manager.register_handler("noop", handler)
    job_id = await manager.submit("noop", {"x": 1})
    await wait_for_terminal(job_id)

    listing = await auth_client.get("/api/v1/tasks")
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == job_id
    assert body["items"][0]["status"] == "completed"

    detail = await auth_client.get(f"/api/v1/tasks/{job_id}")
    assert detail.status_code == 200
    assert detail.json()["job_type"] == "noop"

    missing = await auth_client.get("/api/v1/tasks/999999")
    assert missing.status_code == 404


async def test_task_api_filters(app_env: Any, auth_client: AsyncClient) -> None:
    manager: TaskManager = app_env.state.task_manager

    async def handler(context: TaskContext, payload: dict[str, Any]) -> None:
        return None

    manager.register_handler("noop", handler)
    first = await manager.submit("noop")
    second = await manager.submit("noop")
    await wait_for_terminal(first)
    await wait_for_terminal(second)

    completed = await auth_client.get("/api/v1/tasks", params={"status": "completed"})
    assert completed.json()["total"] == 2

    pending = await auth_client.get("/api/v1/tasks", params={"status": "pending"})
    assert pending.json()["total"] == 0

    by_type = await auth_client.get("/api/v1/tasks", params={"job_type": "noop"})
    assert by_type.json()["total"] == 2


async def test_task_sse_snapshot(app_env: Any) -> None:
    from app.api.v1.tasks import stream_tasks
    from starlette.requests import Request

    manager: TaskManager = app_env.state.task_manager

    async def handler(context: TaskContext, payload: dict[str, Any]) -> None:
        return None

    manager.register_handler("noop", handler)
    job_id = await manager.submit("noop")
    await wait_for_terminal(job_id)

    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/v1/tasks/stream",
            "headers": [],
            "query_string": b"",
            "app": app_env,
        }
    )
    response = await stream_tasks(request, None)  # type: ignore[arg-type]
    assert response.media_type == "text/event-stream"

    iterator = response.body_iterator
    try:
        chunk = await asyncio.wait_for(iterator.__anext__(), timeout=5)
    finally:
        await iterator.aclose()  # type: ignore[attr-defined]

    text = chunk.decode() if isinstance(chunk, bytes) else chunk
    lines = text.splitlines()
    assert lines[0] == "event: snapshot"
    payload_data = json.loads(lines[1][len("data: ") :])
    assert any(job["id"] == job_id for job in payload_data["jobs"])


async def test_sse_requires_auth(client: AsyncClient) -> None:
    response = await client.get("/api/v1/tasks/stream")
    assert response.status_code == 401
