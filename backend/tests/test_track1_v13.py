"""v1.3 Track 1 tests: models, settings, media samples, FC2, tokens, rate limit, maintenance."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from app.core.database import AsyncSessionLocal
from app.core.rate_limit import LoginRateLimiter
from app.core.security import generate_api_token, hash_api_token
from app.crawler.image_cache import CoverCache
from app.models import (
    ApiToken,
    ItemInteraction,
    LoginAttempt,
    TaskJob,
    User,
)
from app.models.base import utcnow
from app.services.external_importer import (
    build_activity,
    normalize_fanhao,
    parse_platform_url,
)
from app.services.maintenance import (
    get_storage_stats,
    prune_image_cache,
    prune_old_tasks,
)
from app.services.settings import DEFAULT_SETTINGS, SENSITIVE_KEYS
from helpers import create_item
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


# ---------------------------------------------------------------------------
# Models, migration, settings
# ---------------------------------------------------------------------------
async def test_init_db_creates_new_tables_and_constraints(db_session) -> None:
    user = User(username="token-owner", password_hash="x", is_admin=False)
    item = await create_item(db_session, "TRK-001")
    db_session.add(user)
    await db_session.flush()
    item_id = item.id

    raw, prefix, digest = generate_api_token()
    db_session.add(
        ApiToken(
            user_id=user.id,
            name="userscript",
            token_prefix=prefix,
            token_hash=digest,
        )
    )
    db_session.add(
        LoginAttempt(ip="1.2.3.4", username="admin", success=False, user_agent="ua")
    )
    db_session.add(ItemInteraction(item_id=item.id, interaction_type="skip", count=1))
    await db_session.commit()

    token = await db_session.scalar(select(ApiToken).where(ApiToken.user_id == user.id))
    assert token is not None
    assert token.scopes == "external:write,read"
    assert token.last_used_at is None
    assert token.revoked_at is None
    assert token.token_hash != raw

    # Duplicate token hash is rejected.
    db_session.add(
        ApiToken(
            user_id=user.id,
            name="dup",
            token_prefix=prefix,
            token_hash=digest,
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Duplicate (item_id, interaction_type) is rejected.
    db_session.add(ItemInteraction(item_id=item_id, interaction_type="skip", count=2))
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # Deleting the item cascades its interactions.
    item = await db_session.get(type(item), item_id)
    await db_session.delete(item)
    await db_session.commit()
    remaining = await db_session.scalar(
        select(func.count()).select_from(ItemInteraction)
    )
    assert remaining == 0

    # Deleting the user cascades their API tokens.
    owner = await db_session.scalar(select(User).where(User.username == "token-owner"))
    await db_session.delete(owner)
    await db_session.commit()
    assert await db_session.scalar(select(func.count()).select_from(ApiToken)) == 0


async def test_init_db_has_all_v13_tables(db_env) -> None:
    db_path = db_env / "bus.db"
    connection = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
    finally:
        connection.close()
    assert {"api_tokens", "login_attempts", "item_interactions"} <= tables


def test_alembic_upgrade_head_on_fresh_database(tmp_path: Path) -> None:
    data_dir = tmp_path / "alembic-data"
    data_dir.mkdir()
    env = dict(os.environ)
    env["BUSTAG_DATA_DIR"] = str(data_dir)
    env.pop("BUSTAG_DATABASE_URL", None)
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    connection = sqlite3.connect(data_dir / "bus.db")
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    finally:
        connection.close()
    assert {"api_tokens", "login_attempts", "item_interactions"} <= tables
    assert revision is not None and revision[0] == "8f3a1c2d4e5b"


async def test_v13_settings_defaults_and_sensitive_masking(
    auth_client: AsyncClient,
) -> None:
    expected = {
        "maintenance.enabled": "true",
        "maintenance.cover_cache_max_mb": "2048",
        "maintenance.task_retention_days": "30",
        "maintenance.interval_hours": "24",
        "ml.use_visual_features": "true",
        "ml.use_external_tags": "true",
        "ml.use_skip_feedback": "true",
        "ml.skip_negative_threshold": "2",
        "ml.skip_negative_weight": "0.35",
        "ai.embedding_model": "",
        "ai.embedding_api_key": "",
    }
    for key, value in expected.items():
        assert DEFAULT_SETTINGS[key] == value
    assert "ai.embedding_api_key" in SENSITIVE_KEYS

    await auth_client.put(
        "/api/v1/settings", json={"ai.embedding_api_key": "emb-secret-key"}
    )
    masked = (await auth_client.get("/api/v1/settings")).json()
    assert masked["ai.embedding_api_key"] == "***"


# ---------------------------------------------------------------------------
# 2.1 sample image proxy
# ---------------------------------------------------------------------------
def _install_cache(app_env, cache_dir: Path, handler, calls: list[str]) -> CoverCache:
    async def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return await handler(request)

    cache = CoverCache(cache_dir=cache_dir, transport=httpx.MockTransport(wrapped))
    app_env.state.cover_cache = cache
    return cache


async def test_sample_proxy_miss_then_hit_and_relative_url(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    item = await create_item(app_session, "SAMP-001")
    item.sample_images_json = json.dumps(
        ["/pics/sample1.jpg", "https://img.test/sample2.jpg"]
    )
    await app_session.commit()
    await auth_client.put(
        "/api/v1/settings",
        json={"crawl.root_url": "https://www.javbus.com", "crawl.cookie": "existmag=all"},
    )

    calls: list[str] = []
    seen_headers: list[dict[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.headers.get("referer") != "https://www.javbus.com/":
            return httpx.Response(403, text="Forbidden")
        return httpx.Response(
            200, content=PNG_BYTES, headers={"content-type": "image/png"}
        )

    cache = _install_cache(app_env, data_dir / "covers", handler, calls)

    first = await auth_client.get("/api/v1/media/sample/SAMP-001/0")
    assert first.status_code == 200, first.text
    assert first.content == PNG_BYTES
    assert first.headers["content-type"].startswith("image/png")
    assert calls == ["https://www.javbus.com/pics/sample1.jpg"]
    assert seen_headers[0].get("cookie") == "existmag=all"
    assert cache.sample_path_for("SAMP-001", 0) == data_dir / "samples" / "SAMP-001_0.jpg"
    assert (data_dir / "samples" / "SAMP-001_0.jpg").read_bytes() == PNG_BYTES

    second = await auth_client.get("/api/v1/media/sample/samp-001/0")
    assert second.status_code == 200
    assert second.content == PNG_BYTES
    assert len(calls) == 1, "cached sample must not be re-fetched"

    third = await auth_client.get("/api/v1/media/sample/SAMP-001/1")
    assert third.status_code == 200
    assert calls[-1] == "https://img.test/sample2.jpg"


async def test_sample_proxy_errors(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    item = await create_item(app_session, "SAMP-002")
    item.sample_images_json = json.dumps(["https://img.test/boom.jpg"])
    await app_session.commit()

    async def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    _install_cache(app_env, data_dir / "covers", boom, [])

    assert (await auth_client.get("/api/v1/media/sample/NOPE-999/0")).status_code == 404
    assert (await auth_client.get("/api/v1/media/sample/SAMP-002/1")).status_code == 404
    assert (await auth_client.get("/api/v1/media/sample/SAMP-002/-1")).status_code == 404
    assert (await auth_client.get("/api/v1/media/sample/SAMP-002/0")).status_code == 502


async def test_sample_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/media/sample/ANY-001/0")).status_code == 401


def test_cover_cache_sample_path_safety(tmp_path: Path) -> None:
    cache = CoverCache(cache_dir=tmp_path / "covers")
    assert cache.sample_cache_dir == tmp_path / "samples"
    assert cache.sample_path_for("ABC-001", 2) == tmp_path / "samples" / "ABC-001_2.jpg"
    assert cache.sample_path_for("ABC-001", -1) is None
    assert cache.sample_path_for("../evil", 0) is None
    assert cache.get_cached_sample("ABC-001", 0) is None


# ---------------------------------------------------------------------------
# 2.2 three-segment / FC2 fanhao compatibility
# ---------------------------------------------------------------------------
def test_normalize_fanhao_variants() -> None:
    assert normalize_fanhao("fc2-4889513") == "FC2-PPV-4889513"
    assert normalize_fanhao("FC2PPV-4889513") == "FC2-PPV-4889513"
    assert normalize_fanhao("FC2_PPV_4889513") == "FC2-PPV-4889513"
    assert normalize_fanhao("fc2 ppv 4889513") == "FC2-PPV-4889513"
    assert normalize_fanhao(" FC2-PPV-4889513 ") == "FC2-PPV-4889513"
    assert normalize_fanhao("ssis-001") == "SSIS-001"
    assert normalize_fanhao("") is None
    assert normalize_fanhao(None) is None


def test_fc2_seven_digit_fanhao_not_truncated() -> None:
    parsed = parse_platform_url(
        "https://missav.com/dm13/fc2-ppv-4889513", "FC2-PPV-4889513 Title"
    )
    assert parsed is not None
    assert parsed.fanhao == "FC2-PPV-4889513"
    assert parsed.external_id == "FC2-PPV-4889513"

    short = parse_platform_url("https://missav.com/fc2-4889513", "FC2 4889513")
    assert short is not None
    assert short.fanhao == "FC2-PPV-4889513"

    compact = parse_platform_url(
        "https://example.com/video/fc2ppv-4889513", "fc2ppv-4889513 title"
    )
    assert compact is not None
    assert compact.fanhao == "FC2-PPV-4889513"

    underscore = build_activity(
        "https://example.com/video/abc",
        "FC2_PPV_4889513",
        fanhao="FC2_PPV_4889513",
    )
    assert underscore is not None
    assert underscore.fanhao == "FC2-PPV-4889513"


async def test_fc2_json_import_normalizes_and_matches(
    auth_client: AsyncClient, app_session
) -> None:
    await create_item(app_session, "FC2-PPV-4889513")
    await app_session.commit()
    response = await auth_client.post(
        "/api/v1/external/import/json",
        json=[
            {
                "platform": "missav",
                "url": "https://missav.com/dm13/fc2-4889513",
                "title": "FC2-4889513 sample",
                "fanhao": "FC2-4889513",
            }
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == 1
    assert body["matched_items"] == 1
    assert body["missing_fanhaos"] == []


# ---------------------------------------------------------------------------
# 2.3 personal API tokens & userscript
# ---------------------------------------------------------------------------
def test_generate_api_token_format() -> None:
    raw, prefix, digest = generate_api_token()
    assert raw.startswith("bst_")
    assert len(raw) > 20
    assert prefix == raw[:12]
    assert prefix.startswith("bst_")
    assert digest == hash_api_token(raw)
    assert len(digest) == 64
    assert raw not in digest


async def test_api_token_lifecycle_and_bearer_auth(
    auth_client: AsyncClient, app_session
) -> None:
    created = await auth_client.post(
        "/api/v1/auth/tokens", json={"name": "MissAV 油猴脚本"}
    )
    assert created.status_code == 201, created.text
    body = created.json()
    raw = body["token"]
    assert raw.startswith("bst_")
    assert body["token_prefix"] == raw[:12]
    assert body["name"] == "MissAV 油猴脚本"
    token_id = body["id"]

    # Only the hash is persisted.
    async with AsyncSessionLocal() as session:
        row = await session.get(ApiToken, token_id)
        assert row is not None
        assert row.token_hash == hash_api_token(raw)
        assert row.token_hash != raw
        assert row.last_used_at is None

    listed = await auth_client.get("/api/v1/auth/tokens")
    assert listed.status_code == 200
    items = listed.json()
    assert len(items) == 1
    assert "token" not in items[0]
    assert items[0]["token_prefix"] == raw[:12]

    # Bearer bst_ token authenticates and updates last_used_at.
    auth_client.cookies.clear()
    me = await auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {raw}"}
    )
    assert me.status_code == 200, me.text
    assert me.json()["username"] == "admin"

    async with AsyncSessionLocal() as session:
        row = await session.get(ApiToken, token_id)
        assert row is not None
        assert row.last_used_at is not None

    # Revoke (using a fresh login cookie since cookies were cleared).
    login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "test-admin-pass"},
    )
    assert login.status_code == 200
    revoked = await auth_client.delete(f"/api/v1/auth/tokens/{token_id}")
    assert revoked.status_code == 200

    auth_client.cookies.clear()
    rejected = await auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {raw}"}
    )
    assert rejected.status_code == 401

    # Revoked tokens disappear from the active list.
    login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "test-admin-pass"},
    )
    assert login.status_code == 200
    assert (await auth_client.get("/api/v1/auth/tokens")).json() == []
    assert (await auth_client.delete("/api/v1/auth/tokens/99999")).status_code == 404


async def test_api_token_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/auth/tokens")).status_code == 401
    assert (
        await client.post("/api/v1/auth/tokens", json={"name": "x"})
    ).status_code == 401
    assert (await client.get("/api/v1/auth/login-history")).status_code == 401


async def test_userscript_endpoint_returns_compliant_template(
    auth_client: AsyncClient,
) -> None:
    response = await auth_client.get("/api/v1/external/userscript?platform=missav")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["platform"] == "missav"
    script = body["script"]
    assert "GM_xmlhttpRequest" in script
    assert "localStorage" in script
    assert "/api/v1/external/import/json" in script
    assert body["origin_placeholder"] in script
    assert body["token_placeholder"] in script
    assert "Authorization" in script
    assert "missav.com" in script
    lowered = script.lower()
    for forbidden in ("recaptcha", "hcaptcha", "turnstile", "bypass", "setInterval"):
        assert forbidden not in lowered

    pornhub = await auth_client.get("/api/v1/external/userscript?platform=pornhub")
    assert pornhub.status_code == 200
    assert "pornhub.com" in pornhub.json()["script"]
    assert 'PLATFORM = "pornhub"' in pornhub.json()["script"]

    bad = await auth_client.get("/api/v1/external/userscript?platform=javbus")
    assert bad.status_code == 400


async def test_userscript_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/external/userscript")).status_code == 401


# ---------------------------------------------------------------------------
# 2.4 login rate limiting & audit log
# ---------------------------------------------------------------------------
def test_rate_limiter_window_and_reset() -> None:
    now = [1000.0]
    limiter = LoginRateLimiter(max_failures=3, window_seconds=60, clock=lambda: now[0])
    for _ in range(3):
        assert limiter.retry_after("1.1.1.1") == 0
        limiter.record_failure("1.1.1.1")
    assert limiter.retry_after("1.1.1.1") == 60
    assert limiter.retry_after("2.2.2.2") == 0

    now[0] = 1030.0
    assert limiter.retry_after("1.1.1.1") == 30
    now[0] = 1060.0
    assert limiter.retry_after("1.1.1.1") == 0

    limiter.record_failure("1.1.1.1")
    limiter.reset("1.1.1.1")
    assert limiter.retry_after("1.1.1.1") == 0


async def test_login_rate_limit_429_and_audit(
    app_env, client: AsyncClient
) -> None:
    headers = {"X-Forwarded-For": "203.0.113.9, 10.0.0.1", "User-Agent": "pytest-ua"}
    for _ in range(5):
        response = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong"},
            headers=headers,
        )
        assert response.status_code == 401

    blocked = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "test-admin-pass"},
        headers=headers,
    )
    assert blocked.status_code == 429
    retry_after = int(blocked.headers["Retry-After"])
    assert 1 <= retry_after <= 15 * 60

    async with AsyncSessionLocal() as session:
        attempts = (
            await session.scalars(
                select(LoginAttempt).order_by(LoginAttempt.id.asc())
            )
        ).all()
    assert len(attempts) == 6
    assert all(not attempt.success for attempt in attempts)
    assert {attempt.ip for attempt in attempts} == {"203.0.113.9"}
    assert attempts[0].user_agent == "pytest-ua"

    # Resetting the limiter lets a correct login through and logs success.
    app_env.state.login_rate_limiter.reset("203.0.113.9")
    ok = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "test-admin-pass"},
        headers=headers,
    )
    assert ok.status_code == 200
    history = await client.get("/api/v1/auth/login-history?limit=3")
    assert history.status_code == 200
    entries = history.json()
    assert len(entries) == 3
    assert entries[0]["success"] is True
    assert entries[0]["username"] == "admin"


async def test_successful_login_resets_failure_counter(
    app_env, client: AsyncClient
) -> None:
    headers = {"X-Forwarded-For": "198.51.100.7"}
    for _ in range(4):
        failed = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong"},
            headers=headers,
        )
        assert failed.status_code == 401
    ok = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "test-admin-pass"},
        headers=headers,
    )
    assert ok.status_code == 200

    for _ in range(4):
        failed = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong"},
            headers=headers,
        )
        assert failed.status_code == 401
    # Counter was reset, so a 5th failure is still 401 (not yet blocked).
    fifth = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "wrong"},
        headers=headers,
    )
    assert fifth.status_code == 401
    sixth = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "wrong"},
        headers=headers,
    )
    assert sixth.status_code == 429


# ---------------------------------------------------------------------------
# 2.5 maintenance & storage monitoring
# ---------------------------------------------------------------------------
def _write_sized(path: Path, size: int, mtime: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (mtime, mtime))


def test_prune_image_cache_lru(tmp_path: Path) -> None:
    covers = tmp_path / "covers"
    samples = tmp_path / "samples"
    for index, mtime in enumerate((1000, 2000, 3000, 4000)):
        _write_sized(covers / f"A-{index}.jpg", 100, mtime)
    _write_sized(samples / "A_0.jpg", 100, 500)

    noop = prune_image_cache([covers, samples], 10_000)
    assert noop["removed"] == 0
    assert noop["remaining_files"] == 5
    assert noop["remaining_bytes"] == 500

    result = prune_image_cache([covers, samples], 400)
    assert result["removed"] == 2
    assert result["removed_bytes"] == 200
    assert result["remaining_bytes"] == 300
    assert result["remaining_files"] == 3
    # Oldest file (samples/A_0.jpg, mtime 500) and covers/A-0.jpg were removed.
    assert not (samples / "A_0.jpg").exists()
    assert not (covers / "A-0.jpg").exists()
    assert (covers / "A-3.jpg").exists()


async def test_prune_old_tasks(db_session) -> None:
    now = utcnow()
    db_session.add_all(
        [
            TaskJob(
                job_type="crawl",
                status="completed",
                created_at=now - timedelta(days=60),
                finished_at=now - timedelta(days=59),
            ),
            TaskJob(
                job_type="crawl",
                status="failed",
                created_at=now - timedelta(days=45),
                finished_at=now - timedelta(days=44),
            ),
            TaskJob(
                job_type="crawl",
                status="pending",
                created_at=now - timedelta(days=90),
            ),
            TaskJob(
                job_type="train",
                status="completed",
                created_at=now - timedelta(days=1),
                finished_at=now - timedelta(days=1),
            ),
        ]
    )
    await db_session.commit()
    deleted = await prune_old_tasks(db_session, 30)
    assert deleted == 2
    remaining = (await db_session.scalars(select(TaskJob))).all()
    assert {job.status for job in remaining} == {"pending", "completed"}
    assert len(remaining) == 2


async def test_storage_and_maintenance_api(
    app_env, auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    await create_item(app_session, "STOR-001")
    app_session.add(
        TaskJob(
            job_type="crawl",
            status="completed",
            created_at=utcnow() - timedelta(days=60),
            finished_at=utcnow() - timedelta(days=59),
        )
    )
    await app_session.commit()

    _write_sized(data_dir / "cache" / "covers" / "STOR-001.jpg", 128, 1000)
    _write_sized(data_dir / "cache" / "samples" / "STOR-001_0.jpg", 64, 2000)

    storage = await auth_client.get("/api/v1/system/storage")
    assert storage.status_code == 200, storage.text
    body = storage.json()
    assert body["database_bytes"] > 0
    assert body["cover_cache_count"] == 1
    assert body["cover_cache_bytes"] == 128
    assert body["sample_cache_count"] == 1
    assert body["sample_cache_bytes"] == 64
    assert body["cache_total_bytes"] == 192
    assert body["task_count"] == 1

    # Lower the cache limit so maintenance prunes both cached files.
    await auth_client.put(
        "/api/v1/settings",
        json={"maintenance.cover_cache_max_mb": 1, "maintenance.task_retention_days": 30},
    )
    _write_sized(data_dir / "cache" / "covers" / "BIG.jpg", 1024 * 1024, 3000)

    result = await auth_client.post(
        "/api/v1/system/maintenance", json={"vacuum": False}
    )
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["pruned_images"]["removed"] >= 1
    assert payload["deleted_tasks"] == 1
    assert payload["optimized"] is True
    assert payload["storage"]["task_count"] == 0


async def test_maintenance_scheduler_job(app_env, auth_client: AsyncClient) -> None:
    scheduler = app_env.state.scheduler.scheduler
    job = scheduler.get_job("scheduled-maintenance")
    assert job is not None
    assert job.trigger.interval.total_seconds() == 24 * 3600

    await auth_client.put(
        "/api/v1/settings",
        json={"maintenance.enabled": False},
    )
    assert scheduler.get_job("scheduled-maintenance") is None

    await auth_client.put(
        "/api/v1/settings",
        json={"maintenance.enabled": True, "maintenance.interval_hours": 6},
    )
    job = scheduler.get_job("scheduled-maintenance")
    assert job is not None
    assert job.trigger.interval.total_seconds() == 6 * 3600


async def test_get_storage_stats_service(app_env, db_session, data_dir: Path) -> None:
    _write_sized(data_dir / "cache" / "covers" / "X.jpg", 10, 1000)
    stats = await get_storage_stats(db_session, data_dir)
    assert stats["cover_cache_count"] == 1
    assert stats["cover_cache_bytes"] == 10
    assert stats["sample_cache_count"] == 0
    assert stats["total_bytes"] >= 10
