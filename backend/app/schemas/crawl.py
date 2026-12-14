"""Crawler request/response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class CrawlRunRequest(BaseModel):
    start_page: int = Field(default=1, ge=1)
    end_page: int | None = Field(default=None, ge=1)
    max_count: int | None = Field(default=None, ge=1, le=10000)
    stop_after_existing: int | None = Field(default=None, ge=0, le=10000)


class FanhaoCrawlRequest(BaseModel):
    fanhaos: list[str] = Field(min_length=1, max_length=500)


class CrawlJobResponse(BaseModel):
    job_id: int
    status: str = "pending"


class ProxyTestRequest(BaseModel):
    url: str | None = None


class ProxyTestResponse(BaseModel):
    ok: bool
    status_code: int | None = None
    latency_ms: float | None = None
    url: str | None = None
    proxy_used: bool = False
    blocked: bool = False
    error: str | None = None


class MirrorStatus(BaseModel):
    url: str
    ok: bool
    status_code: int | None = None
    latency_ms: float | None = None
    blocked: bool = False
    error: str | None = None


class MirrorTestResponse(BaseModel):
    mirrors: list[MirrorStatus]


class TaskJobSubmitted(BaseModel):
    job_id: int
    job_type: Literal["crawl", "local_scan", "import_db"]
    status: str = "pending"
    detail: dict[str, Any] | None = None
