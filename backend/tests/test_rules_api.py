"""Whitelist / blacklist rule CRUD tests."""

from __future__ import annotations

from httpx import AsyncClient


async def test_rule_crud_flow(auth_client: AsyncClient) -> None:
    created = await auth_client.post(
        "/api/v1/rules",
        json={"rule_type": "whitelist", "target_type": "star", "target_value": "Alice"},
    )
    assert created.status_code == 201, created.text
    rule = created.json()
    assert rule["enabled"] is True

    duplicate = await auth_client.post(
        "/api/v1/rules",
        json={"rule_type": "whitelist", "target_type": "star", "target_value": "Alice"},
    )
    assert duplicate.status_code == 409

    listing = await auth_client.get("/api/v1/rules")
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    patched = await auth_client.patch(
        f"/api/v1/rules/{rule['id']}",
        json={"enabled": False, "target_value": "Alice Cooper"},
    )
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    assert patched.json()["target_value"] == "Alice Cooper"

    filtered = await auth_client.get("/api/v1/rules", params={"enabled": False})
    assert len(filtered.json()) == 1
    filtered_out = await auth_client.get("/api/v1/rules", params={"enabled": True})
    assert filtered_out.json() == []

    deleted = await auth_client.delete(f"/api/v1/rules/{rule['id']}")
    assert deleted.status_code == 200

    missing = await auth_client.delete(f"/api/v1/rules/{rule['id']}")
    assert missing.status_code == 404

    patched_missing = await auth_client.patch("/api/v1/rules/999999", json={"enabled": True})
    assert patched_missing.status_code == 404


async def test_rule_validation(auth_client: AsyncClient) -> None:
    invalid_type = await auth_client.post(
        "/api/v1/rules",
        json={"rule_type": "maybe", "target_type": "star", "target_value": "Alice"},
    )
    assert invalid_type.status_code == 422

    invalid_target = await auth_client.post(
        "/api/v1/rules",
        json={"rule_type": "blacklist", "target_type": "unknown", "target_value": "x"},
    )
    assert invalid_target.status_code == 422

    empty_value = await auth_client.post(
        "/api/v1/rules",
        json={"rule_type": "blacklist", "target_type": "genre", "target_value": ""},
    )
    assert empty_value.status_code == 422


async def test_rules_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/rules")).status_code == 401
