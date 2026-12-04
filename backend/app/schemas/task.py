"""Background task schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class TaskJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_type: str
    status: str
    progress: int
    total: int
    message: str | None = None
    result_json: str | None = None
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class TaskListResponse(BaseModel):
    items: list[TaskJobRead]
    total: int


class TaskSubmitResponse(BaseModel):
    job_id: int
    status: str
