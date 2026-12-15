"""Item, tag and rating schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TagRead(BaseModel):
    id: int
    type: str
    value: str
    url: str | None = None


class RateRead(BaseModel):
    rate_type: int
    rate_value: int
    strength: int = 1
    score: float | None = None
    explain: list[dict[str, Any]] = Field(default_factory=list)
    model_version_id: int | None = None
    rated_at: datetime | None = None


class LocalInfo(BaseModel):
    id: int
    path: str | None = None
    size: int | None = None
    view_times: int = 0
    last_view_date: datetime | None = None


class ItemRead(BaseModel):
    id: int
    fanhao: str
    title: str
    url: str
    release_date: date | None = None
    length_minutes: int | None = None
    series_prefix: str | None = None
    cover_img_url: str | None = None
    source_site: str
    add_date: datetime
    tags: dict[str, list[str]] = Field(default_factory=dict)
    tag_details: list[TagRead] = Field(default_factory=list)
    rate: RateRead | None = None
    local: LocalInfo | None = None
    score: float | None = None
    explain: list[dict[str, Any]] = Field(default_factory=list)
    whitelisted: bool = False
    strength: int = 1


class ItemMagnetRead(BaseModel):
    id: int
    magnet_uri: str
    info_hash: str | None = None
    name: str
    size_text: str | None = None
    size_bytes: int | None = None
    is_hd: bool = False
    has_subtitle: bool = False
    release_date: date | None = None
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ItemDetail(ItemRead):
    meta: dict[str, Any] = Field(default_factory=dict)
    meta_json: str | None = None
    cover_local_path: str | None = None
    magnets: list[ItemMagnetRead] = Field(default_factory=list)
    sample_images: list[str] = Field(default_factory=list)
    note: str = ""
    custom_tags: list[str] = Field(default_factory=list)
    collection_ids: list[int] = Field(default_factory=list)


class SimilarItemRead(ItemRead):
    similarity: float


class SimilarItemsResponse(BaseModel):
    items: list[SimilarItemRead] = Field(default_factory=list)


class PaginatedItems(BaseModel):
    items: list[ItemRead]
    total: int
    page: int
    page_size: int
    pages: int


class TagAggregate(BaseModel):
    type: str
    value: str
    url: str | None = None
    count: int


class TagListResponse(BaseModel):
    items: list[TagAggregate]
    total: int


class RatingRequest(BaseModel):
    rate_value: Literal[0, 1]
    strength: int = Field(default=1, ge=1, le=2)


class CorrectionRequest(BaseModel):
    is_correct: bool


class BatchRatingRequest(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=500)
    rate_value: Literal[0, 1]
    strength: int = Field(default=1, ge=1, le=2)


class BatchRatingResponse(BaseModel):
    updated: int
    missing: list[int] = Field(default_factory=list)


class RatingResponse(BaseModel):
    item_id: int
    rate_type: int
    rate_value: int
    strength: int = 1
    rated_at: datetime

    model_config = ConfigDict(from_attributes=True)
