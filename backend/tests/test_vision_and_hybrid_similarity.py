"""Local cover vision embeddings and hybrid similarity tests."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from app.ml.similarity import find_similar_items
from app.ml.vision import (
    VISUAL_VECTOR_DIM,
    extract_visual_vector,
    index_visual_embeddings,
)
from app.models import ItemEmbedding
from helpers import FakeTaskContext, create_item, wait_for_job
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import func, select


def _write_cover(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (96, 64), color=color)
    # Add a small contrasting stripe so gradient features are exercised.
    for x in range(48):
        image.putpixel((x, 10), (255 - color[0], 255 - color[1], 255 - color[2]))
    image.save(path, format="JPEG")


def test_extract_visual_vector_is_normalised_and_distinct(tmp_path: Path) -> None:
    red = tmp_path / "red.jpg"
    blue = tmp_path / "blue.jpg"
    _write_cover(red, (220, 30, 30))
    _write_cover(blue, (30, 30, 220))

    red_vector = extract_visual_vector(red)
    blue_vector = extract_visual_vector(blue)

    assert len(red_vector) == VISUAL_VECTOR_DIM
    assert 64 <= len(red_vector) <= 96
    assert np.linalg.norm(red_vector) == pytest.approx(1.0, abs=1e-4)
    assert np.linalg.norm(blue_vector) == pytest.approx(1.0, abs=1e-4)
    assert red_vector == extract_visual_vector(red)
    assert red_vector != blue_vector
    assert np.dot(red_vector, blue_vector) < 0.95


async def test_index_visual_embeddings_upserts_and_reports_progress(
    db_session, tmp_path: Path
) -> None:
    cover_dir = tmp_path / "covers"
    item_a = await create_item(db_session, "VIS-001")
    item_b = await create_item(db_session, "VIS-002")
    await create_item(db_session, "VIS-003")
    _write_cover(cover_dir / "VIS-001.jpg", (200, 40, 40))
    _write_cover(cover_dir / "VIS-002.jpg", (40, 40, 200))
    await db_session.commit()

    progress = FakeTaskContext()
    summary = await index_visual_embeddings(
        db_session, cover_dir, progress=progress
    )
    assert summary["indexed"] == 2
    assert summary["skipped"] == 1
    assert summary["processed"] == 2
    assert summary["failed"] == 0
    assert len(progress.updates) >= 1

    rows = list(
        (await db_session.scalars(select(ItemEmbedding))).all()
    )
    assert len(rows) == 2
    assert {row.item_id for row in rows} == {item_a.id, item_b.id}
    assert all(row.modality == "visual" for row in rows)
    assert all(row.provider == "local_hsv_hog" for row in rows)
    assert all(row.dim == VISUAL_VECTOR_DIM for row in rows)

    summary_again = await index_visual_embeddings(
        db_session, cover_dir, progress=None
    )
    assert summary_again["indexed"] == 0
    assert summary_again["updated"] == 2
    count = await db_session.scalar(
        select(func.count(ItemEmbedding.id)).where(
            ItemEmbedding.modality == "visual"
        )
    )
    assert count == 2


async def test_visual_index_endpoint_runs_background_job(
    auth_client: AsyncClient, app_session, data_dir: Path
) -> None:
    item = await create_item(app_session, "JOB-001")
    await app_session.commit()
    _write_cover(data_dir / "cache" / "covers" / f"{item.fanhao}.jpg", (20, 180, 80))

    response = await auth_client.post("/api/v1/ml/visual-index")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["job_type"] == "visual_index"

    job = await wait_for_job(body["job_id"], timeout=10.0)
    assert job.status == "completed", job.error
    rows = list((await app_session.scalars(select(ItemEmbedding))).all())
    assert len(rows) == 1
    assert rows[0].item_id == item.id


async def test_hybrid_similarity_modes_and_fallback(
    db_session, data_dir: Path
) -> None:
    cover_dir = data_dir / "cover-cache-test"

    target = await create_item(
        db_session,
        "AAA-001",
        tags={"star": ["Alice"]},
        series_prefix="AAA",
        release_date=None,
    )
    tag_twin = await create_item(
        db_session,
        "BBB-001",
        tags={"star": ["Alice"]},
        series_prefix="BBB",
        release_date=None,
    )
    visual_twin = await create_item(
        db_session,
        "CCC-001",
        tags={"star": ["Bob"]},
        series_prefix="CCC",
        release_date=None,
    )
    await db_session.commit()

    _write_cover(cover_dir / "AAA-001.jpg", (220, 30, 30))
    _write_cover(cover_dir / "BBB-001.jpg", (30, 30, 220))
    _write_cover(cover_dir / "CCC-001.jpg", (220, 30, 30))
    summary = await index_visual_embeddings(db_session, cover_dir)
    assert summary["processed"] == 3

    tags_results = await find_similar_items(
        db_session, target.id, limit=5, mode="tags"
    )
    visual_results = await find_similar_items(
        db_session, target.id, limit=5, mode="visual"
    )
    hybrid_results = await find_similar_items(
        db_session, target.id, limit=5, mode="hybrid"
    )

    assert tags_results[0][0].id == tag_twin.id
    assert visual_results[0][0].id == visual_twin.id
    assert visual_results[0][1] > 0.99
    assert hybrid_results[0][0].id == tag_twin.id
    hybrid_by_id = {item.id: score for item, score in hybrid_results}
    assert hybrid_by_id[tag_twin.id] > hybrid_by_id[visual_twin.id]

    # Without any visual embeddings hybrid must match tag similarity exactly.
    await db_session.execute(
        ItemEmbedding.__table__.delete().where(
            ItemEmbedding.modality == "visual"
        )
    )
    await db_session.commit()
    fallback_tags = await find_similar_items(
        db_session, target.id, limit=5, mode="tags"
    )
    fallback_hybrid = await find_similar_items(
        db_session, target.id, limit=5, mode="hybrid"
    )
    assert [(item.id, score) for item, score in fallback_hybrid] == [
        (item.id, score) for item, score in fallback_tags
    ]
    # Visual mode has nothing to compare against and returns empty.
    assert await find_similar_items(db_session, target.id, mode="visual") == []


async def test_similar_api_accepts_mode_and_rejects_invalid(
    auth_client: AsyncClient, app_session
) -> None:
    target = await create_item(app_session, "API-001", tags={"star": ["Alice"]})
    other = await create_item(app_session, "API-002", tags={"star": ["Alice"]})
    await app_session.commit()

    for mode in ("tags", "visual", "hybrid"):
        response = await auth_client.get(
            f"/api/v1/items/{target.id}/similar",
            params={"mode": mode, "limit": 5},
        )
        assert response.status_code == 200, response.text
        if mode == "visual":
            assert response.json()["items"] == []
        else:
            ids = [item["id"] for item in response.json()["items"]]
            assert other.id in ids

    bad = await auth_client.get(
        f"/api/v1/items/{target.id}/similar",
        params={"mode": "unknown"},
    )
    assert bad.status_code == 422
