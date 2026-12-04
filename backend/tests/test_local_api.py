"""Local media API tests: list, import, scan, import-db, play."""

from __future__ import annotations

from pathlib import Path

from app.core.database import AsyncSessionLocal
from app.models import Item, ItemRate, LocalItem, RateType
from helpers import add_local, create_item, wait_for_job
from httpx import AsyncClient
from sqlalchemy import func, select
from test_legacy_migration import _create_legacy_db


async def _install_fake_crawl(app_env, received: list[dict]) -> None:
    async def fake_handler(context, payload):
        received.append(payload)
        return {"ok": True}

    app_env.state.task_manager.register_handler("crawl", fake_handler)


async def test_import_fanhaos_creates_placeholders_and_queues_crawl(
    app_env, auth_client: AsyncClient, app_session
) -> None:
    received: list[dict] = []
    await _install_fake_crawl(app_env, received)

    response = await auth_client.post(
        "/api/v1/local/import-fanhaos",
        json={
            "text": (
                "AAA-001,/media/AAA-001.mp4\n"
                "BBB-002\n"
                "this is not a fanhao\n"
                "# comment line\n"
            ),
            "tag_like": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == 2
    assert body["placeholders_created"] == 2
    assert body["local_items_created"] == 1
    assert body["liked"] == 2
    assert body["missing_fanhaos"] == ["AAA-001", "BBB-002"]
    assert body["invalid_lines"] == ["this is not a fanhao"]
    assert body["job_id"] is not None
    await wait_for_job(body["job_id"])
    assert received[0]["fanhaos"] == ["AAA-001", "BBB-002"]

    listing = await auth_client.get("/api/v1/local")
    assert listing.status_code == 200
    listing_body = listing.json()
    assert listing_body["total"] == 1
    assert listing_body["items"][0]["path"] == "/media/AAA-001.mp4"
    assert listing_body["items"][0]["item"]["fanhao"] == "AAA-001"

    async with app_session.begin():
        likes = await app_session.scalar(
            select(func.count())
            .select_from(ItemRate)
            .where(ItemRate.rate_type == int(RateType.USER_RATE))
        )
    assert likes == 2


async def test_scan_directory_imports_video_files(
    app_env, auth_client: AsyncClient, tmp_path: Path
) -> None:
    library = tmp_path / "library"
    library.mkdir()
    (library / "ABC-123.mp4").write_bytes(b"video")
    (library / "XYZ-999.MKV").write_bytes(b"video")
    (library / "readme.txt").write_text("not a video")
    nested = library / "nested"
    nested.mkdir()
    (nested / "[Group] DEF-456-C.ts").write_bytes(b"video")

    response = await auth_client.post("/api/v1/local/scan", json={"root_path": str(library)})
    assert response.status_code == 200, response.text
    job = await wait_for_job(response.json()["job_id"])
    assert job.status == "completed", job.error
    assert '"imported": 3' in job.result_json

    async with AsyncSessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(LocalItem)) == 3
        fanhaos = set((await session.scalars(select(Item.fanhao))).all())
    assert fanhaos == {"ABC-123", "XYZ-999", "DEF-456"}

    missing = await auth_client.post(
        "/api/v1/local/scan", json={"root_path": str(tmp_path / "nope")}
    )
    assert missing.status_code == 404


async def test_import_legacy_database_upload(
    app_env, auth_client: AsyncClient, tmp_path: Path, data_dir: Path
) -> None:
    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    legacy_db = _create_legacy_db(legacy_dir / "bus.db", "fanhao")

    response = await auth_client.post(
        "/api/v1/local/import-db",
        files={"file": ("bus.db", legacy_db.read_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    job = await wait_for_job(response.json()["job_id"], timeout=10)
    assert job.status == "completed", job.error
    assert '"items_imported": 2' in job.result_json

    async with AsyncSessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(Item)) == 2
        fanhaos = set((await session.scalars(select(Item.fanhao))).all())
    assert fanhaos == {"ABC-001", "XYZ-002"}
    assert list((data_dir / "uploads").glob("*.db")) == []


async def test_record_playback(auth_client: AsyncClient, app_session) -> None:
    item = await create_item(app_session, "PLAY-001")
    local = await add_local(app_session, item, "/media/PLAY-001.mp4", view_times=0)
    await app_session.commit()

    first = await auth_client.post(f"/api/v1/local/{local.id}/play")
    assert first.status_code == 200, first.text
    assert first.json()["view_times"] == 1
    assert first.json()["path"] == "/media/PLAY-001.mp4"
    assert first.json()["fanhao"] == "PLAY-001"

    second = await auth_client.post(f"/api/v1/local/{local.id}/play")
    assert second.status_code == 200
    assert second.json()["view_times"] == 2
    assert second.json()["last_view_date"] is not None

    missing = await auth_client.post("/api/v1/local/999999/play")
    assert missing.status_code == 404


async def test_local_list_and_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/local")).status_code == 401
