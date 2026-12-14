"""Item magnet / sample gallery persistence and detail API tests."""

from __future__ import annotations

import json
from datetime import date

import pytest
from app.models import ItemMagnet
from helpers import create_item
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


async def test_item_detail_returns_magnets_and_sample_images(
    auth_client: AsyncClient, app_session: AsyncSession
) -> None:
    item = await create_item(app_session, "RICH-001")
    item.sample_images_json = json.dumps(
        ["https://img.test/rich-1.jpg", "https://img.test/rich-2.jpg"]
    )
    app_session.add(
        ItemMagnet(
            item_id=item.id,
            magnet_uri="magnet:?xt=urn:btih:" + "a" * 40,
            info_hash="a" * 40,
            name="RICH-001 高清中字",
            size_text="5.25GB",
            size_bytes=int(5.25 * 1024**3),
            is_hd=True,
            has_subtitle=True,
            release_date=date(2024, 3, 4),
        )
    )
    await app_session.commit()

    response = await auth_client.get(f"/api/v1/items/{item.id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sample_images"] == [
        "https://img.test/rich-1.jpg",
        "https://img.test/rich-2.jpg",
    ]
    assert len(body["magnets"]) == 1
    magnet = body["magnets"][0]
    assert magnet["magnet_uri"].startswith("magnet:?xt=urn:btih:")
    assert magnet["info_hash"] == "a" * 40
    assert magnet["name"] == "RICH-001 高清中字"
    assert magnet["size_text"] == "5.25GB"
    assert magnet["size_bytes"] == int(5.25 * 1024**3)
    assert magnet["is_hd"] is True
    assert magnet["has_subtitle"] is True
    assert magnet["release_date"] == "2024-03-04"
    assert magnet["created_at"] is not None


async def test_item_detail_without_magnets_returns_empty_lists(
    auth_client: AsyncClient, app_session: AsyncSession
) -> None:
    item = await create_item(app_session, "PLAIN-001")
    await app_session.commit()

    body = (await auth_client.get(f"/api/v1/items/{item.id}")).json()
    assert body["magnets"] == []
    assert body["sample_images"] == []


async def test_item_magnet_unique_per_item_and_uri(db_session: AsyncSession) -> None:
    item = await create_item(db_session, "UNIQ-001", release_date=date(2024, 1, 1))
    uri = "magnet:?xt=urn:btih:" + "b" * 40
    db_session.add(ItemMagnet(item_id=item.id, magnet_uri=uri, name="one"))
    await db_session.commit()

    db_session.add(ItemMagnet(item_id=item.id, magnet_uri=uri, name="two"))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


async def test_deleting_item_cascades_magnets(db_session: AsyncSession) -> None:
    item = await create_item(db_session, "CASCADE-001", release_date=date(2024, 1, 1))
    db_session.add(
        ItemMagnet(
            item_id=item.id,
            magnet_uri="magnet:?xt=urn:btih:" + "c" * 40,
            name="cascade",
        )
    )
    await db_session.commit()

    await db_session.delete(item)
    await db_session.commit()

    assert await db_session.scalar(select(func.count()).select_from(ItemMagnet)) == 0
