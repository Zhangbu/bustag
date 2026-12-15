"""Collection and private item-note schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    color: str = Field(default="indigo", max_length=32)
    icon: str = Field(default="bookmark", max_length=32)


class CollectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    color: str | None = Field(default=None, max_length=32)
    icon: str | None = Field(default=None, max_length=32)


class CollectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None = None
    color: str
    icon: str
    is_system: bool
    item_count: int = 0
    created_at: datetime
    updated_at: datetime


class CollectionItemAdd(BaseModel):
    item_id: int


class CollectionItemAddResponse(BaseModel):
    collection_id: int
    item_id: int
    added: bool


class ItemNoteUpdate(BaseModel):
    note: str = ""
    custom_tags: list[str] = Field(default_factory=list)


class ItemNoteRead(BaseModel):
    item_id: int
    note: str
    custom_tags: list[str] = Field(default_factory=list)
    updated_at: datetime


__all__ = [
    "CollectionCreate",
    "CollectionItemAdd",
    "CollectionItemAddResponse",
    "CollectionRead",
    "CollectionUpdate",
    "ItemNoteRead",
    "ItemNoteUpdate",
]
