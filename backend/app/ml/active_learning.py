"""Active-learning helpers built on model uncertainty."""

from __future__ import annotations

from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Item, ItemRate, RateType


def compute_uncertainty(probability: float) -> float:
    """Return uncertainty for a like-probability (1.0 at 0.5, 0.0 at 0/1)."""
    value = min(max(float(probability), 0.0), 1.0)
    return 1.0 - abs(2.0 * value - 1.0)


def uncertainty_sort_key(score: float | None) -> tuple[bool, float]:
    """Sort key placing the most uncertain items first and unscored last."""
    if score is None:
        return (True, 0.0)
    return (False, -compute_uncertainty(score))


def sort_by_uncertainty(rows: list[tuple[int, float | None]]) -> list[int]:
    """Order ``(item_id, score)`` pairs by descending uncertainty."""
    return [item_id for item_id, _score in sorted(rows, key=lambda row: uncertainty_sort_key(row[1]))]


async def rank_unrated_items(
    session: AsyncSession, *, limit: int = 200
) -> list[int]:
    """Return unrated item ids ordered by active-learning priority."""
    system_score = (
        select(ItemRate.score)
        .where(
            ItemRate.item_id == Item.id,
            ItemRate.rate_type == int(RateType.SYSTEM_RATE),
        )
        .scalar_subquery()
    )
    stmt = (
        select(Item.id, system_score)
        .where(
            ~exists(
                select(ItemRate.id).where(
                    ItemRate.item_id == Item.id,
                    ItemRate.rate_type == int(RateType.USER_RATE),
                )
            )
        )
        .order_by(Item.id.desc())
    )
    rows = (await session.execute(stmt)).all()
    ordered = sort_by_uncertainty([(row[0], row[1]) for row in rows])
    return ordered[: max(0, limit)]


async def refresh_uncertainty_scores(
    session: AsyncSession,
    *,
    recompute_existing: bool = False,
) -> dict[str, Any]:
    """Score unrated items with the active model so uncertainty is available.

    Delegates to :func:`app.ml.predictor.recommend_items`; imported lazily to
    avoid a module-level import cycle.
    """
    from app.ml.predictor import recommend_items

    return await recommend_items(
        session, recompute_existing=recompute_existing
    )


__all__ = [
    "compute_uncertainty",
    "rank_unrated_items",
    "refresh_uncertainty_scores",
    "sort_by_uncertainty",
    "uncertainty_sort_key",
]
