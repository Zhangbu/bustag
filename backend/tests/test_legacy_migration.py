"""Legacy Peewee database migration tests (both historical schemas)."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest
from app.core.database import AsyncSessionLocal, build_engine
from app.core.security import verify_password
from app.legacy_migration import migrate_legacy_db
from app.models import AppSetting, Item, ItemRate, ItemTag, LocalItem, Tag, User
from sqlalchemy import func, select

LEGACY_PASSWORD = "legacy-secret"


def _create_legacy_db(path: Path, reference_style: str) -> Path:
    """Build a v0.3-style ``bus.db`` using either fanhao or integer references."""
    reference_type = "VARCHAR(255)" if reference_style == "fanhao" else "INTEGER"
    abc_ref = "ABC-001" if reference_style == "fanhao" else 1
    xyz_ref = "XYZ-002" if reference_style == "fanhao" else 2
    password_hash = hashlib.sha256(LEGACY_PASSWORD.encode()).hexdigest()

    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            f"""
            CREATE TABLE "item" (
                "id" INTEGER NOT NULL PRIMARY KEY,
                "title" VARCHAR(255) NOT NULL,
                "fanhao" VARCHAR(255) NOT NULL,
                "url" VARCHAR(255) NOT NULL,
                "release_date" DATE NOT NULL,
                "add_date" DATETIME NOT NULL,
                "meta_info" TEXT NOT NULL
            );
            CREATE UNIQUE INDEX "item_fanhao" ON "item" ("fanhao");
            CREATE UNIQUE INDEX "item_url" ON "item" ("url");

            CREATE TABLE "tag" (
                "id" INTEGER NOT NULL PRIMARY KEY,
                "type" VARCHAR(255) NOT NULL,
                "value" VARCHAR(255) NOT NULL,
                "url" VARCHAR(255) NOT NULL
            );
            CREATE UNIQUE INDEX "tag_type_value" ON "tag" ("type", "value");

            CREATE TABLE "item_tag" (
                "id" INTEGER NOT NULL PRIMARY KEY,
                "item_id" {reference_type} NOT NULL,
                "tag_id" INTEGER NOT NULL,
                FOREIGN KEY ("item_id") REFERENCES "item" ("fanhao"),
                FOREIGN KEY ("tag_id") REFERENCES "tag" ("id")
            );
            CREATE UNIQUE INDEX "item_tag_item_id_tag_id" ON "item_tag" ("item_id", "tag_id");

            CREATE TABLE "item_rate" (
                "id" INTEGER NOT NULL PRIMARY KEY,
                "rate_type" INTEGER NOT NULL,
                "rate_value" INTEGER NOT NULL,
                "item_id" {reference_type} NOT NULL,
                "rete_time" DATETIME NOT NULL,
                FOREIGN KEY ("item_id") REFERENCES "item" ("fanhao")
            );
            CREATE UNIQUE INDEX "item_rate_item_id" ON "item_rate" ("item_id");

            CREATE TABLE "local_item" (
                "id" INTEGER NOT NULL PRIMARY KEY,
                "item_id" {reference_type} NOT NULL,
                "path" VARCHAR(255),
                "size" INTEGER,
                "add_date" DATETIME NOT NULL,
                "last_view_date" DATETIME,
                "view_times" INTEGER NOT NULL,
                FOREIGN KEY ("item_id") REFERENCES "item" ("fanhao")
            );
            CREATE UNIQUE INDEX "local_item_item_id" ON "local_item" ("item_id");

            CREATE TABLE "user" (
                "id" INTEGER NOT NULL PRIMARY KEY,
                "username" VARCHAR(255) NOT NULL,
                "password_hash" VARCHAR(255) NOT NULL,
                "created_at" DATETIME NOT NULL
            );
            CREATE UNIQUE INDEX "user_username" ON "user" ("username");
            """
        )
        connection.executemany(
            'INSERT INTO "item" (id, title, fanhao, url, release_date, add_date, meta_info) '
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    1,
                    "Title One",
                    "ABC-001",
                    "/ABC-001",
                    "2024-01-02",
                    "2024-01-03 10:00:00.000000",
                    '{"cover_img_url": "https://img.test/abc.jpg", "length": "120"}',
                ),
                (
                    2,
                    "Title Two",
                    "XYZ-002",
                    "/XYZ-002",
                    "2023-05-06",
                    "2023-05-07 09:30:00.000000",
                    "",
                ),
            ],
        )
        connection.executemany(
            'INSERT INTO "tag" (id, "type", value, url) VALUES (?, ?, ?, ?)',
            [
                (1, "star", "Alice", "/star/alice"),
                (2, "genre", "Drama", "/genre/drama"),
                (3, "maker", "Maker", "/maker/maker"),
            ],
        )
        connection.executemany(
            'INSERT INTO "item_tag" (item_id, tag_id) VALUES (?, ?)',
            [(abc_ref, 1), (abc_ref, 2), (xyz_ref, 2)],
        )
        connection.executemany(
            'INSERT INTO "item_rate" (rate_type, rate_value, item_id, rete_time) VALUES (?, ?, ?, ?)',
            [
                (1, 1, abc_ref, "2024-02-01 12:00:00.000000"),
                (2, 1, xyz_ref, "2024-02-02 12:00:00.000000"),
            ],
        )
        connection.execute(
            'INSERT INTO "local_item" (item_id, path, size, add_date, last_view_date, view_times) '
            "VALUES (?, ?, ?, ?, ?, ?)",
            (abc_ref, "/media/ABC-001.mp4", 1000, "2024-01-04 00:00:00", "2024-01-05 00:00:00", 3),
        )
        connection.executemany(
            'INSERT INTO "user" (username, password_hash, created_at) VALUES (?, ?, ?)',
            [
                ("admin", password_hash, "2024-01-01 00:00:00.000000"),
                ("viewer", password_hash, "2024-01-01 00:00:00.000000"),
            ],
        )
        connection.commit()
    finally:
        connection.close()

    (path.parent / "config.ini").write_text(
        "[download]\n"
        "root_path = https://legacy.test\n"
        "count = 50\n"
        "interval = 3600\n"
        "\n"
        "[root]\n"
        "path = /media\n",
        encoding="utf-8",
    )
    return path


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("reference_style", ["fanhao", "id"])
async def test_migrate_legacy_db_lossless_and_idempotent(
    db_env: Path, tmp_path: Path, reference_style: str
) -> None:
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    legacy_db = _create_legacy_db(legacy_dir / "bus.db", reference_style)
    original_digest = _file_digest(legacy_db)

    result = await migrate_legacy_db(legacy_db, None)

    assert result.reference_style == reference_style
    assert {"item", "tag", "item_tag", "item_rate", "local_item", "user"} <= set(result.tables_detected)
    assert result.backup_path is not None
    assert Path(result.backup_path).exists()
    assert _file_digest(legacy_db) == original_digest, "legacy database must not be modified"

    assert (result.items_imported, result.items_skipped) == (2, 0)
    assert (result.tags_imported, result.tags_skipped) == (3, 0)
    assert (result.item_tags_imported, result.item_tags_skipped) == (3, 0)
    assert (result.rates_imported, result.rates_skipped) == (2, 0)
    assert (result.local_items_imported, result.local_items_skipped) == (1, 0)
    assert (result.users_imported, result.users_skipped) == (2, 0)
    assert (result.settings_imported, result.settings_skipped) == (4, 0)

    async with AsyncSessionLocal() as session:
        abc = await session.scalar(select(Item).where(Item.fanhao == "ABC-001"))
        xyz = await session.scalar(select(Item).where(Item.fanhao == "XYZ-002"))
        assert abc is not None and xyz is not None
        assert abc.title == "Title One"
        assert abc.cover_img_url == "https://img.test/abc.jpg"
        assert abc.length_minutes == 120
        assert abc.series_prefix == "ABC"
        assert abc.release_date.isoformat() == "2024-01-02"
        assert abc.meta_json is not None
        assert xyz.cover_img_url is None

        tags = (await session.scalars(select(Tag))).all()
        assert {(tag.type_, tag.value) for tag in tags} == {
            ("star", "Alice"),
            ("genre", "Drama"),
            ("maker", "Maker"),
        }
        assert await session.scalar(select(func.count()).select_from(ItemTag)) == 3

        rates = (await session.scalars(select(ItemRate).order_by(ItemRate.item_id))).all()
        assert len(rates) == 2
        assert {rate.rate_type for rate in rates} == {1, 2}
        assert all(rate.rate_value == 1 for rate in rates)
        assert all(rate.rated_at is not None for rate in rates)

        local = await session.scalar(select(LocalItem))
        assert local is not None
        assert local.path == "/media/ABC-001.mp4"
        assert local.size == 1000
        assert local.view_times == 3
        assert local.last_view_date is not None

        users = (await session.scalars(select(User))).all()
        assert {user.username for user in users} == {"admin", "viewer"}
        for user in users:
            assert user.password_hash == f"sha256${hashlib.sha256(LEGACY_PASSWORD.encode()).hexdigest()}"
            assert verify_password(LEGACY_PASSWORD, user.password_hash)

        settings = {
            setting.key: setting.value
            for setting in (await session.scalars(select(AppSetting))).all()
        }
        assert settings["download.root_path"] == "https://legacy.test"
        assert settings["download.count"] == "50"
        assert settings["download.interval"] == "3600"
        assert settings["root.path"] == "/media"

    # --- second run: idempotent -----------------------------------------
    second = await migrate_legacy_db(legacy_db, None)
    assert second.items_imported == 0
    assert second.items_skipped == 2
    assert second.tags_imported == 0
    assert second.tags_skipped == 3
    assert second.item_tags_imported == 0
    assert second.item_tags_skipped == 3
    assert second.rates_imported == 0
    assert second.rates_skipped == 2
    assert second.local_items_imported == 0
    assert second.local_items_skipped == 1
    assert second.users_imported == 0
    assert second.users_skipped == 2
    assert second.settings_imported == 0
    assert second.settings_skipped == 4

    async with AsyncSessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(Item)) == 2
        assert await session.scalar(select(func.count()).select_from(Tag)) == 3
        assert await session.scalar(select(func.count()).select_from(ItemTag)) == 3
        assert await session.scalar(select(func.count()).select_from(ItemRate)) == 2
        assert await session.scalar(select(func.count()).select_from(LocalItem)) == 1
        assert await session.scalar(select(func.count()).select_from(User)) == 2
        assert await session.scalar(select(func.count()).select_from(AppSetting)) == 4


async def test_migrate_to_explicit_url_target(tmp_path: Path) -> None:
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    legacy_db = _create_legacy_db(legacy_dir / "bus.db", "fanhao")

    target_url = f"sqlite+aiosqlite:///{(tmp_path / 'target.db').as_posix()}"
    result = await migrate_legacy_db(legacy_db, target_url)
    assert result.items_imported == 2

    engine = build_engine(target_url)
    try:
        import sqlalchemy as sa

        async with engine.connect() as connection:
            count = await connection.scalar(sa.text("SELECT COUNT(*) FROM items"))
            user_count = await connection.scalar(sa.text("SELECT COUNT(*) FROM users"))
        assert count == 2
        assert user_count == 2
    finally:
        await engine.dispose()


async def test_migrate_to_filesystem_path_target(tmp_path: Path) -> None:
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    legacy_db = _create_legacy_db(legacy_dir / "bus.db", "fanhao")
    target_path = tmp_path / "nested" / "target.db"

    result = await migrate_legacy_db(legacy_db, str(target_path))
    assert result.items_imported == 2
    assert target_path.exists()


async def test_missing_legacy_db_raises(db_env: Path, tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        await migrate_legacy_db(tmp_path / "does-not-exist.db", None)
