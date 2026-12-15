"""Subscription matching helpers shared by the API and crawl notifications."""

from __future__ import annotations

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Item, ItemTag, Subscription, Tag
from app.services.presenters import load_item_tags


def subscription_label(subscription: Subscription) -> str:
    return f"{subscription.target_type}:{subscription.target_value}"


def subscription_matches_item(
    subscription: Subscription,
    item: Item,
    tags: list[Tag] | None = None,
) -> bool:
    if subscription.target_type == "series_prefix":
        return (item.series_prefix or "") == subscription.target_value
    return any(
        tag.type_ == subscription.target_type
        and tag.value == subscription.target_value
        for tag in tags or []
    )


def subscription_sql_condition(subscription: Subscription):
    """Return an SQLAlchemy condition matching items for *subscription*."""
    if subscription.target_type == "series_prefix":
        return Item.series_prefix == subscription.target_value
    tag_query = (
        select(ItemTag.id)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.item_id == Item.id,
            Tag.type_ == subscription.target_type,
            Tag.value == subscription.target_value,
        )
        .correlate(Item)
    )
    return exists(tag_query)


async def load_matching_subscriptions(
    session: AsyncSession,
    item_ids: list[int],
    *,
    notify_only: bool = False,
) -> dict[int, list[Subscription]]:
    """Map item ids to the enabled subscriptions they match."""
    if not item_ids:
        return {}
    stmt = select(Subscription).where(Subscription.enabled.is_(True))
    if notify_only:
        stmt = stmt.where(Subscription.notify.is_(True))
    subscriptions = list(
        (await session.scalars(stmt.order_by(Subscription.id.asc()))).all()
    )
    if not subscriptions:
        return {}

    items = list(
        (await session.scalars(select(Item).where(Item.id.in_(item_ids)))).all()
    )
    tags_map = await load_item_tags(session, [item.id for item in items])
    result: dict[int, list[Subscription]] = {}
    for item in items:
        matched = [
            subscription
            for subscription in subscriptions
            if subscription_matches_item(
                subscription, item, tags_map.get(item.id, [])
            )
        ]
        if matched:
            result[item.id] = matched
    return result


__all__ = [
    "load_matching_subscriptions",
    "subscription_label",
    "subscription_matches_item",
    "subscription_sql_condition",
]
