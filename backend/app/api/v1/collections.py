"""Collections (folders) and watchlist endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, DbSession
from app.api.v1.items import _collect_items
from app.models import Collection, CollectionItem, Item
from app.models.base import utcnow
from app.schemas.auth import MessageResponse
from app.schemas.collection import (
    CollectionCreate,
    CollectionItemAdd,
    CollectionItemAddResponse,
    CollectionRead,
    CollectionUpdate,
)
from app.schemas.item import PaginatedItems
from app.services.presenters import pagination

router = APIRouter(prefix="/collections", tags=["collections"])

DEFAULT_COLLECTION_NAME = "待看清单"
DEFAULT_COLLECTION_DESCRIPTION = "系统内置待看清单"


def _collection_to_read(collection: Collection, item_count: int = 0) -> CollectionRead:
    return CollectionRead(
        id=collection.id,
        name=collection.name,
        description=collection.description,
        color=collection.color,
        icon=collection.icon,
        is_system=collection.is_system,
        item_count=item_count,
        created_at=collection.created_at,
        updated_at=collection.updated_at,
    )


async def _require_collection(db: AsyncSession, collection_id: int) -> Collection:
    collection = await db.get(Collection, collection_id)
    if collection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Collection not found"
        )
    return collection


async def ensure_default_collections(db: AsyncSession) -> Collection:
    """Idempotently make sure the built-in watchlist collection exists."""
    existing = await db.scalar(
        select(Collection).where(Collection.name == DEFAULT_COLLECTION_NAME)
    )
    if existing is not None:
        if not existing.is_system:
            existing.is_system = True
            await db.commit()
            await db.refresh(existing)
        return existing

    collection = Collection(
        name=DEFAULT_COLLECTION_NAME,
        description=DEFAULT_COLLECTION_DESCRIPTION,
        color="indigo",
        icon="bookmark",
        is_system=True,
    )
    db.add(collection)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = await db.scalar(
            select(Collection).where(Collection.name == DEFAULT_COLLECTION_NAME)
        )
        if existing is not None:
            return existing
        raise
    await db.refresh(collection)
    return collection


@router.get("", response_model=list[CollectionRead])
async def list_collections(_user: CurrentUser, db: DbSession) -> list[CollectionRead]:
    await ensure_default_collections(db)
    rows = (
        await db.execute(
            select(Collection, func.count(CollectionItem.id))
            .outerjoin(
                CollectionItem, CollectionItem.collection_id == Collection.id
            )
            .group_by(Collection.id)
            .order_by(Collection.is_system.desc(), Collection.id.asc())
        )
    ).all()
    return [
        _collection_to_read(collection, int(count or 0))
        for collection, count in rows
    ]


@router.post(
    "", response_model=CollectionRead, status_code=status.HTTP_201_CREATED
)
async def create_collection(
    payload: CollectionCreate, _user: CurrentUser, db: DbSession
) -> CollectionRead:
    await ensure_default_collections(db)
    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Collection name cannot be empty",
        )
    collection = Collection(
        name=name,
        description=payload.description,
        color=payload.color or "indigo",
        icon=payload.icon or "bookmark",
        is_system=False,
    )
    db.add(collection)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A collection with this name already exists",
        ) from exc
    await db.refresh(collection)
    return _collection_to_read(collection, 0)


@router.patch("/{collection_id}", response_model=CollectionRead)
async def update_collection(
    collection_id: int,
    payload: CollectionUpdate,
    _user: CurrentUser,
    db: DbSession,
) -> CollectionRead:
    collection = await _require_collection(db, collection_id)
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and isinstance(updates["name"], str):
        name = updates["name"].strip()
        if not name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Collection name cannot be empty",
            )
        updates["name"] = name
    for field, value in updates.items():
        setattr(collection, field, value)
    collection.updated_at = utcnow()

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A collection with this name already exists",
        ) from exc
    await db.refresh(collection)
    item_count = (
        await db.scalar(
            select(func.count(CollectionItem.id)).where(
                CollectionItem.collection_id == collection.id
            )
        )
        or 0
    )
    return _collection_to_read(collection, int(item_count))


@router.delete("/{collection_id}", response_model=MessageResponse)
async def delete_collection(
    collection_id: int, _user: CurrentUser, db: DbSession
) -> MessageResponse:
    collection = await _require_collection(db, collection_id)
    if collection.is_system:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="System collection cannot be deleted",
        )
    await db.delete(collection)
    await db.commit()
    return MessageResponse(message="Collection deleted")


@router.get("/{collection_id}/items", response_model=PaginatedItems)
async def list_collection_items(
    collection_id: int,
    _user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
) -> PaginatedItems:
    await _require_collection(db, collection_id)
    total = (
        await db.scalar(
            select(func.count(CollectionItem.id)).where(
                CollectionItem.collection_id == collection_id
            )
        )
        or 0
    )
    items = list(
        (
            await db.scalars(
                select(Item)
                .join(CollectionItem, CollectionItem.item_id == Item.id)
                .where(CollectionItem.collection_id == collection_id)
                .order_by(CollectionItem.added_at.desc(), CollectionItem.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    serialized = await _collect_items(db, items)
    return PaginatedItems(
        items=serialized, **pagination(int(total), page, page_size)
    )


@router.post("/{collection_id}/items", response_model=CollectionItemAddResponse)
async def add_item_to_collection(
    collection_id: int,
    payload: CollectionItemAdd,
    _user: CurrentUser,
    db: DbSession,
) -> CollectionItemAddResponse:
    await _require_collection(db, collection_id)
    item = await db.get(Item, payload.item_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )
    existing = await db.scalar(
        select(CollectionItem).where(
            CollectionItem.collection_id == collection_id,
            CollectionItem.item_id == payload.item_id,
        )
    )
    if existing is not None:
        return CollectionItemAddResponse(
            collection_id=collection_id, item_id=payload.item_id, added=False
        )
    db.add(CollectionItem(collection_id=collection_id, item_id=payload.item_id))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return CollectionItemAddResponse(
            collection_id=collection_id, item_id=payload.item_id, added=False
        )
    return CollectionItemAddResponse(
        collection_id=collection_id, item_id=payload.item_id, added=True
    )


@router.delete(
    "/{collection_id}/items/{item_id}", response_model=MessageResponse
)
async def remove_item_from_collection(
    collection_id: int,
    item_id: int,
    _user: CurrentUser,
    db: DbSession,
) -> MessageResponse:
    await _require_collection(db, collection_id)
    link = await db.scalar(
        select(CollectionItem).where(
            CollectionItem.collection_id == collection_id,
            CollectionItem.item_id == item_id,
        )
    )
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item is not in this collection",
        )
    await db.delete(link)
    await db.commit()
    return MessageResponse(message="Item removed from collection")


__all__ = [
    "DEFAULT_COLLECTION_NAME",
    "ensure_default_collections",
    "router",
]
