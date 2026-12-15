"""Subscription tracking schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.item import ItemRead

SubscriptionTargetType = Literal["star", "series_prefix", "maker", "genre"]


class SubscriptionCreate(BaseModel):
    target_type: SubscriptionTargetType
    target_value: str = Field(min_length=1, max_length=255)
    enabled: bool = True
    notify: bool = True


class SubscriptionUpdate(BaseModel):
    target_type: SubscriptionTargetType | None = None
    target_value: str | None = Field(default=None, min_length=1, max_length=255)
    enabled: bool | None = None
    notify: bool | None = None


class SubscriptionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_type: str
    target_value: str
    enabled: bool
    notify: bool
    last_checked_at: datetime | None = None
    created_at: datetime


class SubscriptionFeedItem(ItemRead):
    matched_subscriptions: list[str] = Field(default_factory=list)


class SubscriptionFeedResponse(BaseModel):
    items: list[SubscriptionFeedItem] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    pages: int
    unread_count: int = 0


class SubscriptionMarkReadResponse(BaseModel):
    updated: int
    message: str = "Subscriptions marked as read"


__all__ = [
    "SubscriptionCreate",
    "SubscriptionFeedItem",
    "SubscriptionFeedResponse",
    "SubscriptionMarkReadResponse",
    "SubscriptionRead",
    "SubscriptionTargetType",
    "SubscriptionUpdate",
]
