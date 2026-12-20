"""External platform history / favorites schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExternalActivityType = Literal["watch", "favorite", "playlist"]
ExternalPlatform = Literal["missav", "pornhub", "javbus", "javdb", "other"]


class ExternalActivityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    platform: str
    activity_type: str
    external_id: str | None = None
    url: str
    title: str = ""
    fanhao: str | None = None
    matched_item_id: int | None = None
    matched: bool = False
    tags: list[str] = Field(default_factory=list)
    watch_count: int = 1
    activity_at: datetime | None = None
    imported_at: datetime


class ExternalActivityListResponse(BaseModel):
    items: list[ExternalActivityRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    pages: int


class ExternalImportResponse(BaseModel):
    imported: int = 0
    updated: int = 0
    skipped: int = 0
    matched_items: int = 0
    missing_fanhaos: list[str] = Field(default_factory=list)


class ExternalSyncRequest(BaseModel):
    platform: ExternalPlatform
    url: str = Field(min_length=1, max_length=2048)
    cookie: str = ""
    activity_type: ExternalActivityType = "favorite"


class ExternalSyncResponse(ExternalImportResponse):
    platform: str
    parsed: int = 0


class UserscriptResponse(BaseModel):
    platform: str
    filename: str
    script: str
    origin_placeholder: str = "__BUSTAG_ORIGIN__"
    token_placeholder: str = "__BUSTAG_TOKEN__"


class ConvertRatingsRequest(BaseModel):
    dry_run: bool = True
    include_favorites: bool = True
    include_watches: bool = False
    min_watch_count: int = Field(default=2, ge=1)
    favorite_strength: int = Field(default=2, ge=1, le=2)
    overwrite_existing: bool = False


class ConvertRatingCandidate(BaseModel):
    item_id: int
    fanhao: str | None = None
    title: str | None = None
    strength: int = 1
    activity_type: str = "favorite"
    activity_types: list[str] = Field(default_factory=list)
    activity_ids: list[int] = Field(default_factory=list)
    watch_count: int = 1


class ConvertRatingsResponse(BaseModel):
    dry_run: bool = True
    candidates: list[ConvertRatingCandidate] = Field(default_factory=list)
    candidate_count: int = 0
    count: int = 0
    converted: int = 0
    converted_count: int = 0
    skipped_existing: int = 0


class CrawlMissingResponse(BaseModel):
    job_id: int | None = None
    fanhaos: list[str] = Field(default_factory=list)
    count: int = 0
    fanhao_count: int = 0
    message: str = ""


class DeleteActivitiesResponse(BaseModel):
    deleted: int = 0
    message: str = "External activities deleted"


class EnrichTagsResponse(BaseModel):
    items_updated: int = 0
    tags_added: int = 0


class PlatformBreakdown(BaseModel):
    platform: str
    total: int = 0
    watches: int = 0
    favorites: int = 0


class KeywordCount(BaseModel):
    keyword: str
    value: str
    count: int = 0


class SeriesPrefixCount(BaseModel):
    series_prefix: str
    value: str
    count: int = 0


class RecentPlatform(BaseModel):
    platform: str
    count: int = 0
    last_activity_at: datetime | None = None
    last_active_at: datetime | None = None


class ExternalAnalyticsResponse(BaseModel):
    total_activities: int = 0
    total_watches: int = 0
    total_favorites: int = 0
    matched_count: int = 0
    missing_fanhao_count: int = 0
    by_platform: list[PlatformBreakdown] = Field(default_factory=list)
    hourly_distribution: list[int] = Field(default_factory=list)
    top_keywords: list[KeywordCount] = Field(default_factory=list)
    top_series: list[SeriesPrefixCount] = Field(default_factory=list)
    recent_platforms: list[RecentPlatform] = Field(default_factory=list)


__all__ = [
    "ConvertRatingCandidate",
    "ConvertRatingsRequest",
    "ConvertRatingsResponse",
    "CrawlMissingResponse",
    "DeleteActivitiesResponse",
    "EnrichTagsResponse",
    "ExternalActivityListResponse",
    "ExternalActivityRead",
    "ExternalActivityType",
    "ExternalAnalyticsResponse",
    "ExternalImportResponse",
    "ExternalPlatform",
    "ExternalSyncRequest",
    "ExternalSyncResponse",
    "KeywordCount",
    "PlatformBreakdown",
    "RecentPlatform",
    "SeriesPrefixCount",
]
