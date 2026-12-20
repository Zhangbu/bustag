"""Item, tag and rating related ORM models."""

from __future__ import annotations

from datetime import date, datetime
from enum import IntEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow

if TYPE_CHECKING:
    from app.models.ml import ModelVersion


class RateType(IntEnum):
    NOT_RATE = 0
    USER_RATE = 1
    SYSTEM_RATE = 2


class RateValue(IntEnum):
    DISLIKE = 0
    LIKE = 1


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fanhao: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), unique=True, nullable=False)
    release_date: Mapped[date | None] = mapped_column(Date, index=True, nullable=True)
    length_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    series_prefix: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    cover_img_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    cover_local_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    source_site: Mapped[str] = mapped_column(String(64), default="javbus", nullable=False)
    meta_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    sample_images_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    add_date: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)

    item_tags: Mapped[list[ItemTag]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    magnets: Mapped[list[ItemMagnet]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    rate: Mapped[ItemRate | None] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )
    local_item: Mapped[LocalItem | None] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )
    tags: Mapped[list[Tag]] = relationship(
        secondary="item_tags",
        viewonly=True,
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Item id={self.id} fanhao={self.fanhao!r}>"


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("type", "value", name="uq_tags_type_value"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    type_: Mapped[str] = mapped_column("type", String(64), index=True, nullable=False)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    item_tags: Mapped[list[ItemTag]] = relationship(
        back_populates="tag",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    items: Mapped[list[Item]] = relationship(
        secondary="item_tags",
        viewonly=True,
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Tag {self.type_}:{self.value}>"


class ItemTag(Base):
    __tablename__ = "item_tags"
    __table_args__ = (
        UniqueConstraint("item_id", "tag_id", name="uq_item_tags_item_tag"),
        Index("ix_item_tags_tag_id", "tag_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), nullable=False)

    item: Mapped[Item] = relationship(back_populates="item_tags")
    tag: Mapped[Tag] = relationship(back_populates="item_tags")


class ItemMagnet(Base):
    """A magnet link attached to an :class:`Item`."""

    __tablename__ = "item_magnets"
    __table_args__ = (
        UniqueConstraint("item_id", "magnet_uri", name="uq_item_magnets_item_uri"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    magnet_uri: Mapped[str] = mapped_column(Text, nullable=False)
    info_hash: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    size_text: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    is_hd: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_subtitle: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    item: Mapped[Item] = relationship(back_populates="magnets")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<ItemMagnet id={self.id} item_id={self.item_id} hash={self.info_hash!r}>"


class ItemRate(Base):
    __tablename__ = "item_rates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    rate_type: Mapped[int] = mapped_column(Integer, default=int(RateType.NOT_RATE), index=True, nullable=False)
    rate_value: Mapped[int] = mapped_column(Integer, default=int(RateValue.DISLIKE), index=True, nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    strength: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    explain_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True
    )
    rated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)

    item: Mapped[Item] = relationship(back_populates="rate")
    model_version: Mapped[ModelVersion | None] = relationship(back_populates="rates")


class LocalItem(Base):
    __tablename__ = "local_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    add_date: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_view_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    view_times: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    item: Mapped[Item] = relationship(back_populates="local_item")


class ItemInteraction(Base):
    """Lightweight implicit interaction signals (e.g. ``skip``) per item."""

    __tablename__ = "item_interactions"
    __table_args__ = (
        UniqueConstraint(
            "item_id", "interaction_type", name="uq_item_interactions_item_type"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"), index=True, nullable=False
    )
    interaction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<ItemInteraction item_id={self.item_id} "
            f"type={self.interaction_type!r} count={self.count}>"
        )


__all__ = [
    "Item",
    "ItemInteraction",
    "ItemMagnet",
    "ItemRate",
    "ItemTag",
    "LocalItem",
    "RateType",
    "RateValue",
    "Tag",
]
