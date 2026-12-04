"""Statistics and preference-profile schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ActiveModelInfo(BaseModel):
    id: int
    name: str
    version: str
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    roc_auc: float | None = None


class OverviewResponse(BaseModel):
    total_items: int
    rated_items: int
    liked_items: int
    disliked_items: int
    today_new_items: int
    today_recommendations: int
    local_items: int
    active_model: ActiveModelInfo | None = None


class TagCount(BaseModel):
    value: str
    count: int


class SeriesCount(BaseModel):
    value: str
    count: int


class PreferenceGroup(BaseModel):
    stars: list[TagCount] = Field(default_factory=list)
    genres: list[TagCount] = Field(default_factory=list)
    makers: list[TagCount] = Field(default_factory=list)


class SeriesGroup(BaseModel):
    liked: list[SeriesCount] = Field(default_factory=list)
    disliked: list[SeriesCount] = Field(default_factory=list)


class TrendPoint(BaseModel):
    date: str
    count: int


class TrendResponse(BaseModel):
    items: list[TrendPoint] = Field(default_factory=list)
    recommendations: list[TrendPoint] = Field(default_factory=list)


class PreferencesResponse(BaseModel):
    liked: PreferenceGroup = Field(default_factory=PreferenceGroup)
    disliked: PreferenceGroup = Field(default_factory=PreferenceGroup)
    series_prefixes: SeriesGroup = Field(default_factory=SeriesGroup)
    trend: TrendResponse = Field(default_factory=TrendResponse)
