"""Content-organisation ORM models: collections, private notes and subscriptions."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Collection(Base):
    """A user-visible collection (folder) of items."""

    __tablename__ = "collections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(
        String(128), unique=True, index=True, nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str] = mapped_column(String(32), default="indigo", nullable=False)
    icon: Mapped[str] = mapped_column(String(32), default="bookmark", nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Collection id={self.id} name={self.name!r} system={self.is_system}>"


class CollectionItem(Base):
    """Association between a :class:`Collection` and an :class:`Item`."""

    __tablename__ = "collection_items"
    __table_args__ = (
        UniqueConstraint(
            "collection_id", "item_id", name="uq_collection_items_collection_item"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<CollectionItem collection_id={self.collection_id} "
            f"item_id={self.item_id}>"
        )


class ItemNote(Base):
    """Private per-item note and custom tags."""

    __tablename__ = "item_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("items.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    custom_tags_json: Mapped[str] = mapped_column(
        Text, default="[]", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<ItemNote item_id={self.item_id}>"


class Subscription(Base):
    """A tracked actor / series / maker / genre for new-item notifications."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint(
            "target_type", "target_value", name="uq_subscriptions_target"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    target_type: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False
    )
    target_value: Mapped[str] = mapped_column(String(255), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<Subscription id={self.id} {self.target_type}:{self.target_value} "
            f"enabled={self.enabled}>"
        )


__all__ = ["Collection", "CollectionItem", "ItemNote", "Subscription"]
