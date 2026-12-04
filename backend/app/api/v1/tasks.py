"""Background task API and SSE stream."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models import TaskJob
from app.schemas.task import TaskJobRead, TaskListResponse
from app.tasks.manager import TaskManager

router = APIRouter(prefix="/tasks", tags=["tasks"])


def get_task_manager(request: Request) -> TaskManager:
    manager = getattr(request.app.state, "task_manager", None)
    if manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Task manager is not available",
        )
    return manager


def _format_sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("", response_model=TaskListResponse)
async def list_tasks(
    _user: CurrentUser,
    db: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
    job_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> TaskListResponse:
    """List background tasks, newest first."""
    conditions = []
    if status_filter:
        conditions.append(TaskJob.status == status_filter)
    if job_type:
        conditions.append(TaskJob.job_type == job_type)

    query = select(TaskJob).order_by(TaskJob.id.desc()).offset(offset).limit(limit)
    count_query = select(func.count()).select_from(TaskJob)
    for condition in conditions:
        query = query.where(condition)
        count_query = count_query.where(condition)

    jobs = (await db.scalars(query)).all()
    total = await db.scalar(count_query) or 0
    return TaskListResponse(
        items=[TaskJobRead.model_validate(job) for job in jobs],
        total=total,
    )


@router.get("/stream")
async def stream_tasks(request: Request, _user: CurrentUser) -> StreamingResponse:
    """Stream task state changes as Server-Sent Events."""
    manager: TaskManager = get_task_manager(request)
    settings = get_settings()
    queue = manager.subscribe()

    async def event_generator() -> AsyncIterator[str]:
        try:
            async with AsyncSessionLocal() as session:
                snapshot = (
                    await session.scalars(select(TaskJob).order_by(TaskJob.id.desc()).limit(20))
                ).all()
            yield _format_sse(
                "snapshot",
                {"jobs": [TaskJobRead.model_validate(job).model_dump(mode="json") for job in snapshot]},
            )

            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=settings.sse_heartbeat_seconds)
                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield _format_sse(event.event, event.data)
        finally:
            manager.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{job_id}", response_model=TaskJobRead)
async def get_task(job_id: int, _user: CurrentUser, db: DbSession) -> TaskJobRead:
    """Return a single task's state."""
    job = await db.get(TaskJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return TaskJobRead.model_validate(job)
