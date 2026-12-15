"""External platform watch-history / favorites ORM model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class ExternalActivity(Base):
    """A watch / favorite / playlist record imported from an external site."""

    __tablename__ = "external_activities"
    __table_args__ = (
        UniqueConstraint(
            "platform",
            "activity_type",
            "url",
            name="uq_external_activities_platform_type_url",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    platform: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    activity_type: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False
    )
    external_id: Mapped[str | None] = mapped_column(
        String(128), index=True, nullable=True
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    fanhao: Mapped[str | None] = mapped_column(
        String(64), index=True, nullable=True
    )
    matched_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("items.id", ondelete="SET NULL"), index=True, nullable=True
    )
    tags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    watch_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    activity_at: Mapped[datetime | None] = mapped_column(
        DateTime, index=True, nullable=True
    )
    imported_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return (
            f"<ExternalActivity id={self.id} {self.platform}:{self.activity_type} "
            f"fanhao={self.fanhao!r}>"
        )


__all__ = ["ExternalActivity"]
