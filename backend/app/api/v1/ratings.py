"""User rating endpoints: rate, correct, undo, batch."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.core.logging import get_logger
from app.models import Item, ItemRate, RateType, RateValue
from app.models.base import utcnow
from app.schemas.auth import MessageResponse
from app.schemas.item import (
    BatchRatingRequest,
    BatchRatingResponse,
    CorrectionRequest,
    RatingRequest,
    RatingResponse,
)
from app.services.retrain import maybe_trigger_auto_retrain

logger = get_logger("api.ratings")

router = APIRouter(prefix="/ratings", tags=["ratings"])


async def _trigger_auto_retrain(request: Request, db: AsyncSession) -> None:
    """Best-effort auto-retrain hook; never breaks the rating response."""
    manager = getattr(request.app.state, "task_manager", None)
    if manager is None:
        return
    try:
        job_id = await maybe_trigger_auto_retrain(db, manager)
        if job_id is not None:
            logger.info("Auto retrain queued from rating action: job=%s", job_id)
    except Exception:  # noqa: BLE001 - tagging must never fail because of ML
        logger.warning("Auto retrain check failed", exc_info=True)


async def _require_item(db: AsyncSession, item_id: int) -> Item:
    item = await db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item


async def _apply_user_rate(
    db: AsyncSession, item: Item, rate_value: int, strength: int = 1
) -> ItemRate:
    rate = await db.scalar(select(ItemRate).where(ItemRate.item_id == item.id))
    if rate is None:
        rate = ItemRate(
            item_id=item.id,
            rate_type=int(RateType.USER_RATE),
            rate_value=int(rate_value),
            strength=int(strength),
            rated_at=utcnow(),
        )
        db.add(rate)
    else:
        rate.rate_type = int(RateType.USER_RATE)
        rate.rate_value = int(rate_value)
        rate.strength = int(strength)
        rate.rated_at = utcnow()
    return rate


@router.post("/batch", response_model=BatchRatingResponse)
async def batch_rate(
    payload: BatchRatingRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> BatchRatingResponse:
    """Rate many items in one transaction."""
    requested = list(dict.fromkeys(payload.item_ids))
    items = list((await db.scalars(select(Item).where(Item.id.in_(requested)))).all())
    found_ids = {item.id for item in items}
    missing = [item_id for item_id in requested if item_id not in found_ids]

    rates: dict[int, ItemRate] = {}
    if found_ids:
        rates = {
            rate.item_id: rate
            for rate in (
                await db.scalars(select(ItemRate).where(ItemRate.item_id.in_(found_ids)))
            ).all()
        }

    now = utcnow()
    for item in items:
        rate = rates.get(item.id)
        if rate is None:
            db.add(
                ItemRate(
                    item_id=item.id,
                    rate_type=int(RateType.USER_RATE),
                    rate_value=payload.rate_value,
                    strength=payload.strength,
                    rated_at=now,
                )
            )
        else:
            rate.rate_type = int(RateType.USER_RATE)
            rate.rate_value = payload.rate_value
            rate.strength = payload.strength
            rate.rated_at = now

    await db.commit()
    await _trigger_auto_retrain(request, db)
    return BatchRatingResponse(updated=len(items), missing=missing)


@router.post("/{item_id}", response_model=RatingResponse)
async def rate_item(
    item_id: int,
    payload: RatingRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> RatingResponse:
    """Create or update a user rating (like / dislike)."""
    item = await _require_item(db, item_id)
    rate = await _apply_user_rate(db, item, payload.rate_value, payload.strength)
    await db.commit()
    await db.refresh(rate)
    await _trigger_auto_retrain(request, db)
    return RatingResponse.model_validate(rate)


@router.post("/{item_id}/correct", response_model=RatingResponse)
async def correct_recommendation(
    item_id: int,
    payload: CorrectionRequest,
    request: Request,
    _user: CurrentUser,
    db: DbSession,
) -> RatingResponse:
    """Convert a system recommendation into a user rating.

    ``is_correct=true`` accepts the recommendation; ``false`` reverses it.
    """
    item = await _require_item(db, item_id)
    rate = await db.scalar(select(ItemRate).where(ItemRate.item_id == item.id))
    if rate is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Item has no recommendation to correct",
        )

    rate.rate_type = int(RateType.USER_RATE)
    if not payload.is_correct:
        rate.rate_value = int(
            RateValue.DISLIKE if rate.rate_value == int(RateValue.LIKE) else RateValue.LIKE
        )
    if not rate.strength:
        rate.strength = 1
    rate.rated_at = utcnow()

    await db.commit()
    await db.refresh(rate)
    await _trigger_auto_retrain(request, db)
    return RatingResponse.model_validate(rate)


@router.delete("/{item_id}", response_model=MessageResponse)
async def undo_rating(item_id: int, _user: CurrentUser, db: DbSession) -> MessageResponse:
    """Delete a rating so the item can be tagged again."""
    await _require_item(db, item_id)
    rate = await db.scalar(select(ItemRate).where(ItemRate.item_id == item_id))
    if rate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rating not found")
    await db.delete(rate)
    await db.commit()
    return MessageResponse(message="Rating removed")
