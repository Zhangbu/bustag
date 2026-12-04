"""Preference rule schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RuleType = Literal["whitelist", "blacklist"]
TargetType = Literal["star", "genre", "maker", "series_prefix"]


class RuleCreate(BaseModel):
    rule_type: RuleType
    target_type: TargetType
    target_value: str = Field(min_length=1, max_length=255)
    enabled: bool = True


class RuleUpdate(BaseModel):
    rule_type: RuleType | None = None
    target_type: TargetType | None = None
    target_value: str | None = Field(default=None, min_length=1, max_length=255)
    enabled: bool | None = None


class RuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_type: str
    target_type: str
    target_value: str
    enabled: bool
    created_at: datetime
