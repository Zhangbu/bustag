"""Subscription CRUD and matched-item feed endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, DbSession
from app.api.v1.items import _collect_items
from app.models import Item, Subscription
from app.models.base import utcnow
from app.schemas.auth import MessageResponse
from app.schemas.subscription import (
    SubscriptionCreate,
    SubscriptionFeedItem,
    SubscriptionFeedResponse,
    SubscriptionMarkReadResponse,
    SubscriptionRead,
    SubscriptionUpdate,
)
from app.services.presenters import load_item_tags, pagination
from app.services.subscriptions import (
    subscription_label,
    subscription_matches_item,
    subscription_sql_condition,
)

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("", response_model=list[SubscriptionRead])
async def list_subscriptions(
    _user: CurrentUser, db: DbSession
) -> list[SubscriptionRead]:
    rows = (
        await db.scalars(select(Subscription).order_by(Subscription.id.asc()))
    ).all()
    return [SubscriptionRead.model_validate(row) for row in rows]


@router.post(
    "", response_model=SubscriptionRead, status_code=status.HTTP_201_CREATED
)
async def create_subscription(
    payload: SubscriptionCreate, _user: CurrentUser, db: DbSession
) -> SubscriptionRead:
    target_value = payload.target_value.strip()
    if not target_value:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Subscription target_value cannot be empty",
        )
    existing = await db.scalar(
        select(Subscription).where(
            Subscription.target_type == payload.target_type,
            Subscription.target_value == target_value,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Subscription already exists",
        )
    subscription = Subscription(
        target_type=payload.target_type,
        target_value=target_value,
        enabled=payload.enabled,
        notify=payload.notify,
    )
    db.add(subscription)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Subscription already exists",
        ) from exc
    await db.refresh(subscription)
    return SubscriptionRead.model_validate(subscription)


@router.get("/feed", response_model=SubscriptionFeedResponse)
async def subscription_feed(
    _user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> SubscriptionFeedResponse:
    """Newest items matched by any enabled subscription."""
    subscriptions = list(
        (
            await db.scalars(
                select(Subscription)
                .where(Subscription.enabled.is_(True))
                .order_by(Subscription.id.asc())
            )
        ).all()
    )
    if not subscriptions:
        return SubscriptionFeedResponse(
            items=[], total=0, page=page, page_size=page_size, pages=0, unread_count=0
        )

    match_clause = or_(
        *(subscription_sql_condition(sub) for sub in subscriptions)
    )
    total = (
        await db.scalar(
            select(func.count(Item.id)).select_from(Item).where(match_clause)
        )
        or 0
    )
    items = list(
        (
            await db.scalars(
                select(Item)
                .where(match_clause)
                .order_by(Item.add_date.desc(), Item.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    serialized = await _collect_items(db, items)
    tags_map = await load_item_tags(db, [item.id for item in items])
    labels_by_id: dict[int, list[str]] = {}
    for item in items:
        tags = tags_map.get(item.id, [])
        labels_by_id[item.id] = [
            subscription_label(subscription)
            for subscription in subscriptions
            if subscription_matches_item(subscription, item, tags)
        ]

    unread_conditions = []
    for subscription in subscriptions:
        clause = subscription_sql_condition(subscription)
        if subscription.last_checked_at is None:
            unread_conditions.append(clause)
        else:
            unread_conditions.append(
                and_(clause, Item.add_date > subscription.last_checked_at)
            )
    unread_count = (
        await db.scalar(
            select(func.count(Item.id))
            .select_from(Item)
            .where(or_(*unread_conditions))
        )
        or 0
    )

    feed_items = [
        SubscriptionFeedItem(
            **read.model_dump(),
            matched_subscriptions=labels_by_id.get(read.id, []),
        )
        for read in serialized
    ]
    return SubscriptionFeedResponse(
        items=feed_items,
        unread_count=int(unread_count),
        **pagination(int(total), page, page_size),
    )


@router.post("/mark-read", response_model=SubscriptionMarkReadResponse)
async def mark_subscriptions_read(
    _user: CurrentUser, db: DbSession
) -> SubscriptionMarkReadResponse:
    subscriptions = list(
        (
            await db.scalars(
                select(Subscription).where(Subscription.enabled.is_(True))
            )
        ).all()
    )
    now = utcnow()
    for subscription in subscriptions:
        subscription.last_checked_at = now
    await db.commit()
    return SubscriptionMarkReadResponse(updated=len(subscriptions))


@router.patch("/{subscription_id}", response_model=SubscriptionRead)
async def update_subscription(
    subscription_id: int,
    payload: SubscriptionUpdate,
    _user: CurrentUser,
    db: DbSession,
) -> SubscriptionRead:
    subscription = await db.get(Subscription, subscription_id)
    if subscription is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found",
        )
    updates = payload.model_dump(exclude_unset=True)
    if "target_value" in updates and isinstance(updates["target_value"], str):
        value = updates["target_value"].strip()
        if not value:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Subscription target_value cannot be empty",
            )
        updates["target_value"] = value
    for field, value in updates.items():
        setattr(subscription, field, value)

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Subscription already exists",
        ) from exc
    await db.refresh(subscription)
    return SubscriptionRead.model_validate(subscription)


@router.delete("/{subscription_id}", response_model=MessageResponse)
async def delete_subscription(
    subscription_id: int, _user: CurrentUser, db: DbSession
) -> MessageResponse:
    subscription = await db.get(Subscription, subscription_id)
    if subscription is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found",
        )
    await db.delete(subscription)
    await db.commit()
    return MessageResponse(message="Subscription deleted")


__all__ = ["router"]
