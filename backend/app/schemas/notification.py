"""Push-notification API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class NotificationTestRequest(BaseModel):
    title: str = Field(default="Bustag 通知测试", max_length=200)
    body: str = Field(
        default="如果你收到这条消息，说明通知通道配置正确。",
        max_length=4000,
    )


class NotificationResult(BaseModel):
    channel: str
    ok: bool
    status_code: int | None = None
    error: str | None = None


class NotificationTestResponse(BaseModel):
    ok: bool
    results: list[NotificationResult] = Field(default_factory=list)
