"""AI taste-report and natural-language-search schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.item import ItemRead


class TasteReportRequest(BaseModel):
    force_local: bool = False


class AIReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_type: str
    provider: str
    model_name: str | None = None
    title: str
    content_markdown: str
    context_summary_json: str
    context_summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AIReportListResponse(BaseModel):
    items: list[AIReportRead] = Field(default_factory=list)
    total: int = 0


class NLSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)


class ParsedSearchFilters(BaseModel):
    q: str | None = None
    tag_type: str | None = None
    tag_value: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    min_length: int | None = None
    max_length: int | None = None
    min_score: float | None = None
    rate_status: str | None = None


class NLSearchResponse(BaseModel):
    query: str
    provider: str
    parsed_filters: ParsedSearchFilters
    items: list[ItemRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    pages: int


class AITestRequest(BaseModel):
    api_base: str | None = None
    api_key: str | None = None
    model: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0, le=300)


class AITestResponse(BaseModel):
    ok: bool
    configured: bool = False
    provider: str = "llm"
    model: str | None = None
    model_name: str | None = None
    api_base: str | None = None
    status_code: int | None = None
    latency_ms: float | None = None
    error: str | None = None
    message: str | None = None


__all__ = [
    "AIReportListResponse",
    "AIReportRead",
    "AITestRequest",
    "AITestResponse",
    "NLSearchRequest",
    "NLSearchResponse",
    "ParsedSearchFilters",
    "TasteReportRequest",
]
