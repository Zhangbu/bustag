"""Database hot-backup and ratings export tests."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path
from typing import Any

from app.models import RateType, RateValue
from httpx import AsyncClient
from tests.helpers import add_rate, create_item


async def _seed_ratings(session: Any) -> None:
    liked = await create_item(
        session,
        "BK-001",
        title="Backup Liked",
        tags={"star": ["Alice"], "genre": ["Drama"]},
    )
    await add_rate(
        session,
        liked,
        rate_type=int(RateType.USER_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.88,
    )
    recommended = await create_item(
        session,
        "BK-002",
        title="Backup Recommended",
        tags={"genre": ["Comedy"]},
    )
    await add_rate(
        session,
        recommended,
        rate_type=int(RateType.SYSTEM_RATE),
        rate_value=int(RateValue.LIKE),
        score=0.76,
    )
    await session.commit()


async def test_sqlite_backup_contains_real_data(
    auth_client: AsyncClient, app_session: Any, tmp_path: Path
) -> None:
    await _seed_ratings(app_session)

    response = await auth_client.get("/api/v1/backup/sqlite")
    assert response.status_code == 200, response.text
    assert "bustag-backup-" in response.headers["content-disposition"]
    assert response.content.startswith(b"SQLite format 3\x00")

    backup_path = tmp_path / "backup.db"
    backup_path.write_bytes(response.content)
    connection = sqlite3.connect(backup_path)
    try:
        count = connection.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        rate_count = connection.execute("SELECT COUNT(*) FROM item_rates").fetchone()[0]
        fanhaos = {
            row[0] for row in connection.execute("SELECT fanhao FROM items").fetchall()
        }
    finally:
        connection.close()

    assert count == 2
    assert rate_count == 2
    assert fanhaos == {"BK-001", "BK-002"}


async def test_ratings_export_csv(auth_client: AsyncClient, app_session: Any) -> None:
    await _seed_ratings(app_session)

    response = await auth_client.get("/api/v1/backup/ratings", params={"format": "csv"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    assert "bustag-ratings-" in response.headers["content-disposition"]

    text = response.text.lstrip("﻿")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert set(rows[0]) == {
        "fanhao",
        "title",
        "rate_type",
        "rate_value",
        "score",
        "rated_at",
        "tags",
    }
    assert {row["fanhao"] for row in rows} == {"BK-001", "BK-002"}
    liked = next(row for row in rows if row["fanhao"] == "BK-001")
    assert liked["rate_type"] == str(int(RateType.USER_RATE))
    assert "star:Alice" in liked["tags"]
    assert liked["rated_at"]


async def test_ratings_export_json(auth_client: AsyncClient, app_session: Any) -> None:
    await _seed_ratings(app_session)

    response = await auth_client.get("/api/v1/backup/ratings", params={"format": "json"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    payload = json.loads(response.text)
    assert len(payload) == 2
    assert payload[0]["fanhao"] in {"BK-001", "BK-002"}
    assert {item["fanhao"] for item in payload} == {"BK-001", "BK-002"}


async def test_backup_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/backup/sqlite")).status_code == 401
    assert (await client.get("/api/v1/backup/ratings")).status_code == 401
