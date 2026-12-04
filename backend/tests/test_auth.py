"""Authentication flow tests: login, cookie, Bearer, change-password, logout."""

from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.core.security import verify_password
from httpx import AsyncClient

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


async def test_login_sets_httponly_cookie(client: AsyncClient, data_dir: Path) -> None:
    response = await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["username"] == "admin"
    assert body["user"]["is_admin"] is True
    assert body["expires_in"] > 0

    settings = get_settings()
    cookie = response.cookies.get(settings.cookie_name)
    assert cookie
    set_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    # The JWT secret is persisted for the next process start.
    assert (data_dir / ".secret_key").exists()


async def test_login_wrong_password(client: AsyncClient) -> None:
    response = await client.post(LOGIN, json={"username": "admin", "password": "nope"})
    assert response.status_code == 401
    assert get_settings().cookie_name not in response.cookies


async def test_login_unknown_user(client: AsyncClient) -> None:
    response = await client.post(LOGIN, json={"username": "ghost", "password": "whatever"})
    assert response.status_code == 401


async def test_me_with_cookie(client: AsyncClient) -> None:
    login = await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})
    assert login.status_code == 200

    response = await client.get(ME)
    assert response.status_code == 200
    assert response.json()["username"] == "admin"


async def test_me_with_bearer_token(client: AsyncClient) -> None:
    login = await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})
    token = login.json()["access_token"]

    client.cookies.clear()
    response = await client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["username"] == "admin"


async def test_me_rejects_garbage_token(client: AsyncClient) -> None:
    response = await client.get(ME, headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401


async def test_change_password_flow(client: AsyncClient) -> None:
    await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})

    wrong = await client.post(
        "/api/v1/auth/change-password",
        json={"old_password": "bad", "new_password": "new-secret-1"},
    )
    assert wrong.status_code == 400

    changed = await client.post(
        "/api/v1/auth/change-password",
        json={"old_password": "test-admin-pass", "new_password": "new-secret-1"},
    )
    assert changed.status_code == 200

    await client.post("/api/v1/auth/logout")
    old_login = await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})
    assert old_login.status_code == 401

    new_login = await client.post(LOGIN, json={"username": "admin", "password": "new-secret-1"})
    assert new_login.status_code == 200

    # Stored hash is Argon2 after the change.
    from app.core.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select

    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.username == "admin"))
    assert user is not None
    assert user.password_hash.startswith("$argon2")
    assert verify_password("new-secret-1", user.password_hash)


async def test_weak_new_password_rejected(client: AsyncClient) -> None:
    await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})
    response = await client.post(
        "/api/v1/auth/change-password",
        json={"old_password": "test-admin-pass", "new_password": "123"},
    )
    assert response.status_code == 422


async def test_logout_clears_cookie(client: AsyncClient) -> None:
    await client.post(LOGIN, json={"username": "admin", "password": "test-admin-pass"})
    assert (await client.get(ME)).status_code == 200

    response = await client.post("/api/v1/auth/logout")
    assert response.status_code == 200
    assert response.json()["message"] == "Logged out"

    assert (await client.get(ME)).status_code == 401


async def test_legacy_sha256_password_upgraded_on_login(client: AsyncClient) -> None:
    """A migrated SHA-256 hash can log in once and is re-hashed to Argon2."""
    import hashlib

    from app.core.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select

    raw_hash = hashlib.sha256(b"legacy-secret").hexdigest()
    async with AsyncSessionLocal() as session:
        session.add(User(username="legacy", password_hash=f"sha256${raw_hash}", is_admin=False))
        await session.commit()

    response = await client.post(LOGIN, json={"username": "legacy", "password": "legacy-secret"})
    assert response.status_code == 200

    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.username == "legacy"))
    assert user is not None
    assert user.password_hash.startswith("$argon2")
    assert verify_password("legacy-secret", user.password_hash)
