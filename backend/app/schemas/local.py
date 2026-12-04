"""Local media schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.item import ItemRead


class LocalListItem(BaseModel):
    id: int
    path: str | None = None
    size: int | None = None
    add_date: datetime
    last_view_date: datetime | None = None
    view_times: int = 0
    item: ItemRead | None = None


class LocalListResponse(BaseModel):
    items: list[LocalListItem]
    total: int
    page: int
    page_size: int
    pages: int


class ImportFanhaosRequest(BaseModel):
    text: str = Field(min_length=1)
    tag_like: bool = False


class ImportFanhaosResponse(BaseModel):
    imported: int
    local_items_created: int
    local_items_updated: int
    placeholders_created: int
    liked: int
    invalid_lines: list[str] = Field(default_factory=list)
    missing_fanhaos: list[str] = Field(default_factory=list)
    job_id: int | None = None


class ScanRequest(BaseModel):
    root_path: str = Field(min_length=1)
    extensions: list[str] | None = None


class PlaybackResponse(BaseModel):
    local_id: int
    item_id: int
    fanhao: str
    path: str | None = None
    view_times: int
    last_view_date: datetime | None = None
