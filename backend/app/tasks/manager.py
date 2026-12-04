"""Asynchronous background task manager.

Jobs are persisted in the ``task_jobs`` table, queued in an in-process
``asyncio.Queue`` and executed by a single background worker. Every state
change is broadcast to in-memory subscribers, which powers the SSE endpoint.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.models import TaskJob, TaskStatus
from app.models.base import utcnow

logger = get_logger("tasks.manager")

JobHandler = Callable[["TaskContext", dict[str, Any]], Awaitable[Any]]

TERMINAL_STATUSES = {TaskStatus.COMPLETED.value, TaskStatus.FAILED.value}


@dataclass(slots=True)
class TaskSubmission:
    job_id: int
    job_type: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TaskEvent:
    event: str
    data: dict[str, Any]


def _json_default(value: Any) -> str:
    return value.isoformat() if isinstance(value, (datetime,)) else str(value)


class TaskContext:
    """Handle passed to job handlers for progress reporting."""

    def __init__(self, manager: TaskManager, job_id: int) -> None:
        self._manager = manager
        self.job_id = job_id
        self.result: Any = None

    async def update(
        self,
        *,
        progress: int | None = None,
        total: int | None = None,
        message: str | None = None,
        result: Any = None,
    ) -> None:
        """Persist progress and broadcast it to subscribers."""
        if result is not None:
            self.result = result

        def mutate(job: TaskJob) -> None:
            if job.status in TERMINAL_STATUSES:
                return
            if progress is not None:
                job.progress = max(0, int(progress))
            if total is not None:
                job.total = max(0, int(total))
            if message is not None:
                job.message = message
            if result is not None:
                job.result_json = json.dumps(result, ensure_ascii=False, default=_json_default)

        data = await self._manager._mutate_job(self.job_id, mutate)
        if data is not None:
            await self._manager._broadcast("task.updated", data)


class TaskManager:
    """Persistent, single-worker async task queue."""

    def __init__(self, session_factory: Callable[..., Any] | None = None) -> None:
        self._session_factory = session_factory or AsyncSessionLocal
        self._handlers: dict[str, JobHandler] = {}
        self._queue: asyncio.Queue[TaskSubmission] | None = None
        self._worker: asyncio.Task[None] | None = None
        self._subscribers: set[asyncio.Queue[TaskEvent]] = set()
        self._stopping = False

    # -- lifecycle ---------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._worker is not None and not self._worker.done()

    async def start(self) -> None:
        """Start the background worker (idempotent)."""
        if self.running:
            return
        self._stopping = False
        self._queue = asyncio.Queue()
        self._worker = asyncio.create_task(self._worker_loop(), name="bustag-task-worker")
        logger.info("Task manager started")

    async def stop(self) -> None:
        """Cancel the worker and clear subscribers."""
        self._stopping = True
        worker = self._worker
        self._worker = None
        if worker is not None and not worker.done():
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
        self._subscribers.clear()
        logger.info("Task manager stopped")

    # -- handler registration ---------------------------------------------
    def register_handler(self, job_type: str, handler: JobHandler) -> None:
        """Register the coroutine function that executes *job_type*."""
        if not inspect.iscoroutinefunction(handler):
            raise TypeError("Task handler must be an async function")
        self._handlers[job_type] = handler

    def has_handler(self, job_type: str) -> bool:
        return job_type in self._handlers

    # -- submissions -------------------------------------------------------
    async def submit(self, job_type: str, payload: dict[str, Any] | None = None) -> int:
        """Persist a pending job and enqueue it. Returns the job id."""
        if self._queue is None or not self.running:
            raise RuntimeError("Task manager is not running")

        async with self._session_factory() as session:
            job = TaskJob(
                job_type=job_type,
                status=TaskStatus.PENDING.value,
                progress=0,
                total=0,
            )
            session.add(job)
            await session.commit()
            await session.refresh(job)
            job_id = job.id
            data = serialize_job(job)

        await self._queue.put(TaskSubmission(job_id=job_id, job_type=job_type, payload=payload or {}))
        await self._broadcast("task.created", data)
        return job_id

    # -- subscriptions -----------------------------------------------------
    def subscribe(self) -> asyncio.Queue[TaskEvent]:
        queue: asyncio.Queue[TaskEvent] = asyncio.Queue(maxsize=256)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[TaskEvent]) -> None:
        self._subscribers.discard(queue)

    async def _broadcast(self, event: str, data: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(TaskEvent(event=event, data=data))
            except asyncio.QueueFull:  # pragma: no cover - slow consumer
                logger.warning("Dropping task event for slow subscriber")

    # -- worker ------------------------------------------------------------
    async def _worker_loop(self) -> None:
        queue = self._queue
        if queue is None:  # pragma: no cover - defensive
            return
        while True:
            submission = await queue.get()
            try:
                if self._stopping:
                    break
                await self._execute(submission)
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - defensive
                logger.exception("Unexpected task worker failure")
            finally:
                queue.task_done()

    async def _execute(self, submission: TaskSubmission) -> None:
        job = await self._get_job(submission.job_id)
        if job is None:
            logger.warning("Job %s no longer exists", submission.job_id)
            return

        def mark_running(job_row: TaskJob) -> None:
            job_row.status = TaskStatus.RUNNING.value
            job_row.started_at = utcnow()
            job_row.message = "Running"

        data = await self._mutate_job(submission.job_id, mark_running)
        if data is not None:
            await self._broadcast("task.updated", data)

        handler = self._handlers.get(submission.job_type)
        context = TaskContext(self, submission.job_id)

        if handler is None:
            await self._finish_failed(submission.job_id, f"No handler registered for job type {submission.job_type!r}")
            return

        try:
            result = await handler(context, submission.payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Task %s (%s) failed", submission.job_id, submission.job_type)
            await self._finish_failed(
                submission.job_id,
                f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=10)}",
            )
            return

        await self._finish_completed(submission.job_id, context.result if context.result is not None else result)

    async def _finish_completed(self, job_id: int, result: Any) -> None:
        result_json = json.dumps(result, ensure_ascii=False, default=_json_default) if result is not None else None

        def mutate(job: TaskJob) -> None:
            job.status = TaskStatus.COMPLETED.value
            job.finished_at = utcnow()
            job.error = None
            if result_json is not None:
                job.result_json = result_json
            if job.total > 0:
                job.progress = job.total
            if not job.message:
                job.message = "Completed"

        data = await self._mutate_job(job_id, mutate)
        if data is not None:
            await self._broadcast("task.completed", data)

    async def _finish_failed(self, job_id: int, error: str) -> None:
        def mutate(job: TaskJob) -> None:
            job.status = TaskStatus.FAILED.value
            job.finished_at = utcnow()
            job.error = error[:8000]
            job.message = "Failed"

        data = await self._mutate_job(job_id, mutate)
        if data is not None:
            await self._broadcast("task.failed", data)

    # -- persistence helpers ----------------------------------------------
    async def _get_job(self, job_id: int) -> TaskJob | None:
        async with self._session_factory() as session:
            return await session.get(TaskJob, job_id)

    async def _mutate_job(self, job_id: int, mutate: Callable[[TaskJob], None]) -> dict[str, Any] | None:
        async with self._session_factory() as session:
            job = await session.get(TaskJob, job_id)
            if job is None:
                return None
            mutate(job)
            await session.commit()
            await session.refresh(job)
            return serialize_job(job)


def serialize_job(job: TaskJob) -> dict[str, Any]:
    """Serialize a job row into an SSE/JSON friendly dictionary."""
    return {
        "id": job.id,
        "job_type": job.job_type,
        "status": job.status,
        "progress": job.progress,
        "total": job.total,
        "message": job.message,
        "result_json": job.result_json,
        "error": job.error,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


__all__ = ["TaskContext", "TaskEvent", "TaskManager", "serialize_job"]
