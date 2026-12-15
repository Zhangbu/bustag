"""Collections, watchlist, private notes and custom tags API tests."""

from __future__ import annotations

from app.models import Collection, CollectionItem, ItemNote
from helpers import create_item
from httpx import AsyncClient
from sqlalchemy import func, select


async def test_default_watchlist_is_created_idempotently(
    auth_client: AsyncClient, app_session
) -> None:
    first = await auth_client.get("/api/v1/collections")
    assert first.status_code == 200, first.text
    collections = first.json()
    assert len(collections) == 1
    watchlist = collections[0]
    assert watchlist["name"] == "待看清单"
    assert watchlist["is_system"] is True
    assert watchlist["item_count"] == 0
    assert watchlist["color"] == "indigo"
    assert watchlist["icon"] == "bookmark"

    second = await auth_client.get("/api/v1/collections")
    assert second.status_code == 200
    assert len(second.json()) == 1

    async with app_session.begin():
        count = await app_session.scalar(select(func.count()).select_from(Collection))
    assert count == 1


async def test_collection_crud_and_system_protection(auth_client: AsyncClient) -> None:
    listed = await auth_client.get("/api/v1/collections")
    system = next(c for c in listed.json() if c["is_system"])

    created = await auth_client.post(
        "/api/v1/collections",
        json={
            "name": "  我的收藏  ",
            "description": "精选",
            "color": "rose",
            "icon": "heart",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["name"] == "我的收藏"
    assert body["color"] == "rose"
    assert body["icon"] == "heart"
    assert body["is_system"] is False
    assert body["item_count"] == 0
    collection_id = body["id"]

    duplicate = await auth_client.post(
        "/api/v1/collections", json={"name": "我的收藏"}
    )
    assert duplicate.status_code == 409

    blank = await auth_client.post("/api/v1/collections", json={"name": "   "})
    assert blank.status_code == 422

    patched = await auth_client.patch(
        f"/api/v1/collections/{collection_id}",
        json={"name": "稍后再看", "color": "emerald"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "稍后再看"
    assert patched.json()["color"] == "emerald"
    assert patched.json()["icon"] == "heart"

    conflict = await auth_client.patch(
        f"/api/v1/collections/{collection_id}", json={"name": "待看清单"}
    )
    assert conflict.status_code == 409

    forbidden = await auth_client.delete(f"/api/v1/collections/{system['id']}")
    assert forbidden.status_code == 409

    deleted = await auth_client.delete(f"/api/v1/collections/{collection_id}")
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "Collection deleted"

    missing_patch = await auth_client.patch(
        f"/api/v1/collections/{collection_id}", json={"color": "blue"}
    )
    assert missing_patch.status_code == 404
    missing_delete = await auth_client.delete(f"/api/v1/collections/{collection_id}")
    assert missing_delete.status_code == 404
    missing_items = await auth_client.get(f"/api/v1/collections/{collection_id}/items")
    assert missing_items.status_code == 404


async def test_collection_items_add_list_remove_idempotent(
    auth_client: AsyncClient, app_session
) -> None:
    first = await create_item(app_session, "COL-001")
    second = await create_item(app_session, "COL-002")
    await app_session.commit()

    collections = (await auth_client.get("/api/v1/collections")).json()
    watchlist_id = next(c["id"] for c in collections if c["is_system"])

    added = await auth_client.post(
        f"/api/v1/collections/{watchlist_id}/items", json={"item_id": first.id}
    )
    assert added.status_code == 200, added.text
    assert added.json() == {
        "collection_id": watchlist_id,
        "item_id": first.id,
        "added": True,
    }
    again = await auth_client.post(
        f"/api/v1/collections/{watchlist_id}/items", json={"item_id": first.id}
    )
    assert again.status_code == 200
    assert again.json()["added"] is False

    missing_item = await auth_client.post(
        f"/api/v1/collections/{watchlist_id}/items", json={"item_id": 999999}
    )
    assert missing_item.status_code == 404
    missing_collection = await auth_client.post(
        "/api/v1/collections/999999/items", json={"item_id": first.id}
    )
    assert missing_collection.status_code == 404

    await auth_client.post(
        f"/api/v1/collections/{watchlist_id}/items", json={"item_id": second.id}
    )
    async with app_session.begin():
        link_count = await app_session.scalar(
            select(func.count()).select_from(CollectionItem)
        )
    assert link_count == 2

    listed = await auth_client.get("/api/v1/collections")
    watchlist = next(c for c in listed.json() if c["id"] == watchlist_id)
    assert watchlist["item_count"] == 2

    page_one = await auth_client.get(
        f"/api/v1/collections/{watchlist_id}/items",
        params={"page": 1, "page_size": 1},
    )
    assert page_one.status_code == 200, page_one.text
    body = page_one.json()
    assert body["total"] == 2
    assert body["pages"] == 2
    assert len(body["items"]) == 1

    page_two = await auth_client.get(
        f"/api/v1/collections/{watchlist_id}/items",
        params={"page": 2, "page_size": 1},
    )
    assert page_two.status_code == 200
    assert {body["items"][0]["id"], page_two.json()["items"][0]["id"]} == {
        first.id,
        second.id,
    }

    removed = await auth_client.delete(
        f"/api/v1/collections/{watchlist_id}/items/{first.id}"
    )
    assert removed.status_code == 200
    assert removed.json()["message"] == "Item removed from collection"

    removed_again = await auth_client.delete(
        f"/api/v1/collections/{watchlist_id}/items/{first.id}"
    )
    assert removed_again.status_code == 404

    remaining = await auth_client.get(f"/api/v1/collections/{watchlist_id}/items")
    assert [item["id"] for item in remaining.json()["items"]] == [second.id]


async def test_item_note_custom_tags_and_detail_payload(
    auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(app_session, "NOTE-001")
    await app_session.commit()

    saved = await auth_client.put(
        f"/api/v1/items/{item.id}/note",
        json={"note": "私有观后感", "custom_tags": ["神作", "收藏", " 神作 "]},
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["item_id"] == item.id
    assert body["note"] == "私有观后感"
    assert body["custom_tags"] == ["神作", "收藏"]
    assert body["updated_at"] is not None

    watchlist_id = (await auth_client.get("/api/v1/collections")).json()[0]["id"]
    await auth_client.post(
        f"/api/v1/collections/{watchlist_id}/items", json={"item_id": item.id}
    )
    rated = await auth_client.post(
        f"/api/v1/ratings/{item.id}", json={"rate_value": 1, "strength": 2}
    )
    assert rated.status_code == 200

    detail = await auth_client.get(f"/api/v1/items/{item.id}")
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["note"] == "私有观后感"
    assert payload["custom_tags"] == ["神作", "收藏"]
    assert payload["collection_ids"] == [watchlist_id]
    assert payload["strength"] == 2
    assert payload["rate"]["strength"] == 2

    updated = await auth_client.put(
        f"/api/v1/items/{item.id}/note",
        json={"note": "已看，值得重温", "custom_tags": ["重温"]},
    )
    assert updated.status_code == 200
    assert updated.json()["note"] == "已看，值得重温"
    assert updated.json()["custom_tags"] == ["重温"]

    async with app_session.begin():
        notes = (await app_session.scalars(select(ItemNote))).all()
    assert len(notes) == 1
    assert notes[0].note == "已看，值得重温"

    missing = await auth_client.put(
        "/api/v1/items/999999/note", json={"note": "x", "custom_tags": []}
    )
    assert missing.status_code == 404
