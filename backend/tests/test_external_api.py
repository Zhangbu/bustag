"""External platform parser, import, analytics, sync and conversion tests."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

import httpx
import pytest
from app.crawler.anti_bot import BlockedByAntiBotError
from app.models import ExternalActivity, ItemRate, RateType, RateValue
from app.services.external_importer import parse_platform_url
from app.services.external_sync import sync_platform_page
from helpers import create_item, wait_for_job
from httpx import AsyncClient
from sqlalchemy import func, select


def test_parse_platform_urls_and_filtering() -> None:
    missav = parse_platform_url("https://missav.com/dm13/ssis-001", "SSIS-001 Title")
    assert missav is not None
    assert missav.platform == "missav"
    assert missav.fanhao == "SSIS-001"
    assert missav.external_id == "SSIS-001"
    assert missav["platform"] == "missav"

    localized = parse_platform_url("https://missav.ws/cn/abw-123", "ABW-123")
    assert localized is not None
    assert localized.fanhao == "ABW-123"

    leak = parse_platform_url(
        "https://missav.ai/ssis-001-uncensored-leak", "SSIS-001"
    )
    assert leak is not None
    assert leak.fanhao == "SSIS-001"
    assert "uncensored-leak" in leak.tags

    subtitle = parse_platform_url(
        "https://missav.com/ssis-001-chinese-subtitle", "SSIS-001"
    )
    assert subtitle is not None
    assert "chinese-subtitle" in subtitle.tags

    for non_work in (
        "https://missav.com/",
        "https://missav.com/search?q=SSIS-001",
        "https://missav.com/login",
    ):
        assert parse_platform_url(non_work) is None

    pornhub = parse_platform_url(
        "https://www.pornhub.com/view_video.php?viewkey=ph64abc123",
        "Hot MILF Massage Video - Pornhub.com",
    )
    assert pornhub is not None
    assert pornhub.platform == "pornhub"
    assert pornhub.external_id == "ph64abc123"
    assert pornhub.title == "Hot MILF Massage Video"
    assert {"milf", "massage"} <= set(pornhub.tags)

    path_video = parse_platform_url(
        "https://cn.pornhub.com/video/some-clip", "Asian HD Clip | Pornhub"
    )
    assert path_video is not None
    assert path_video.external_id == "some-clip"
    assert "hd" in path_video.tags
    assert parse_platform_url("https://www.pornhub.com/pornstar/foo") is None

    javbus = parse_platform_url(
        "https://www.javbus.com/SSIS-001", "SSIS-001 JavBus"
    )
    assert javbus is not None
    assert javbus.platform == "javbus"
    assert javbus.fanhao == "SSIS-001"

    javdb = parse_platform_url("https://javdb.com/v/ABW-123", "ABW-123")
    assert javdb is not None
    assert javdb.platform == "javdb"
    assert javdb.fanhao == "ABW-123"

    assert parse_platform_url("https://github.com/foo/bar", "GitHub") is None
    generic = parse_platform_url("https://example.com/video/SSIS-002")
    assert generic is not None
    assert generic.platform == "other"
    assert generic.fanhao == "SSIS-002"
    unrelated = parse_platform_url(
        "https://github.com/foo/bar",
        "GitHub",
        only_supported_platforms=False,
    )
    assert unrelated is not None
    assert unrelated.platform == "other"
    assert unrelated.fanhao is None


async def test_import_bookmarks_html_and_idempotent_update(
    auth_client: AsyncClient, app_session
) -> None:
    await create_item(app_session, "SSIS-001")
    await app_session.commit()

    html = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
    <DL><p>
      <DT><A HREF="https://missav.com/dm13/ssis-001" ADD_DATE="1700000000">SSIS-001 Title</A>
      <DT><A HREF="https://www.pornhub.com/view_video.php?viewkey=ph123" ADD_DATE="1700000001">Hot MILF Video - Pornhub.com</A>
      <DT><A HREF="https://www.javbus.com/JUQ-999" ADD_DATE="1700000002">Unmatched</A>
      <DT><A HREF="https://github.com/foo/bar" ADD_DATE="1700000003">GitHub</A>
    </DL><p>"""

    first = await auth_client.post(
        "/api/v1/external/import/file",
        files={"file": ("bookmarks.html", html.encode(), "text/html")},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["imported"] == 3
    assert body["updated"] == 0
    assert body["skipped"] == 1
    assert body["matched_items"] == 1
    assert body["missing_fanhaos"] == ["JUQ-999"]

    second = await auth_client.post(
        "/api/v1/external/import/file",
        files={"file": ("bookmarks.html", html.encode(), "text/html")},
    )
    assert second.status_code == 200, second.text
    assert second.json()["imported"] == 0
    assert second.json()["updated"] == 3
    assert second.json()["matched_items"] == 1
    assert second.json()["missing_fanhaos"] == ["JUQ-999"]

    async with app_session.begin():
        count = await app_session.scalar(
            select(func.count()).select_from(ExternalActivity)
        )
    assert count == 3

    listed = await auth_client.get(
        "/api/v1/external/activities",
        params={"platform": "missav", "activity_type": "favorite"},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    activity = listed.json()["items"][0]
    assert activity["fanhao"] == "SSIS-001"
    assert activity["matched_item_id"] is not None
    assert activity["matched"] is True
    assert activity["tags"] == []

    pornhub_rows = await auth_client.get(
        "/api/v1/external/activities", params={"platform": "pornhub"}
    )
    assert pornhub_rows.json()["items"][0]["title"] == "Hot MILF Video"
    assert "milf" in pornhub_rows.json()["items"][0]["tags"]


async def test_import_json_and_csv_formats(
    auth_client: AsyncClient, app_session
) -> None:
    await create_item(app_session, "ABW-123")
    await create_item(app_session, "SSIS-777")
    await app_session.commit()

    records = {
        "items": [
            {
                "url": "https://missav.com/cn/abw-123",
                "title": "ABW-123 First",
                "activity_type": "favorite",
                "visitCount": 2,
                "lastVisitTime": 1700000000000,
                "tags": ["tag-a"],
            },
            {
                "url": "https://missav.com/cn/abw-123",
                "title": "ABW-123 Second",
                "activity_type": "favorite",
                "visitCount": 5,
                "lastVisitTime": "2024-02-03T04:05:06Z",
                "tags": ["tag-b"],
            },
            {"url": "https://github.com/foo/bar", "title": "irrelevant"},
        ]
    }
    json_resp = await auth_client.post("/api/v1/external/import/json", json=records)
    assert json_resp.status_code == 200, json_resp.text
    json_body = json_resp.json()
    assert json_body["imported"] == 1
    assert json_body["skipped"] == 1
    assert json_body["matched_items"] == 1

    async with app_session.begin():
        row = await app_session.scalar(
            select(ExternalActivity).where(ExternalActivity.fanhao == "ABW-123")
        )
    assert row is not None
    assert row.platform == "missav"
    assert row.activity_type == "favorite"
    assert row.watch_count == 5
    assert row.title == "ABW-123 Second"
    assert row.activity_at == datetime(2024, 2, 3, 4, 5, 6)
    assert set(json.loads(row.tags_json)) == {"tag-a", "tag-b"}

    csv_text = (
        "url,title,platform,activity_type,watch_count,activity_at,tags\n"
        "https://missav.com/dm13/ssis-777,SSIS-777 CSV,missav,watch,3,"
        "2024-05-01T10:00:00Z,\"hd,中文字幕\"\n"
        "https://example.com/nothing,Irrelevant,,watch,1,,\n"
    )
    csv_resp = await auth_client.post(
        "/api/v1/external/import/file",
        files={"file": ("history.csv", csv_text.encode(), "text/csv")},
    )
    assert csv_resp.status_code == 200, csv_resp.text
    csv_body = csv_resp.json()
    assert csv_body["imported"] == 1
    assert csv_body["skipped"] == 1
    assert csv_body["matched_items"] == 1
    assert csv_body["missing_fanhaos"] == []

    async with app_session.begin():
        csv_row = await app_session.scalar(
            select(ExternalActivity).where(ExternalActivity.fanhao == "SSIS-777")
        )
    assert csv_row is not None
    assert csv_row.watch_count == 3
    assert csv_row.activity_at == datetime(2024, 5, 1, 10, 0, 0)
    assert {"hd", "中文字幕"} <= set(json.loads(csv_row.tags_json))


async def test_import_chrome_history_sqlite(
    auth_client: AsyncClient, app_session, tmp_path
) -> None:
    await create_item(app_session, "ABC-123")
    await app_session.commit()

    chrome_epoch = datetime(1601, 1, 1)
    visit_time = datetime(2024, 6, 1, 12, 0, 0)
    micros = int((visit_time - chrome_epoch).total_seconds() * 1_000_000)

    db_path = tmp_path / "History"
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "CREATE TABLE urls (id INTEGER PRIMARY KEY, url TEXT, title TEXT, "
            "visit_count INTEGER, last_visit_time INTEGER)"
        )
        connection.executemany(
            "INSERT INTO urls (url, title, visit_count, last_visit_time) "
            "VALUES (?, ?, ?, ?)",
            [
                (
                    "https://missav.com/dm13/abc-123",
                    "ABC-123 Chrome",
                    5,
                    micros,
                ),
                (
                    "https://www.javbus.com/XYZ-456",
                    "XYZ-456 Chrome",
                    2,
                    micros - 3_600_000_000,
                ),
                (
                    "https://www.google.com/search?q=foo",
                    "Google",
                    1,
                    micros,
                ),
            ],
        )
        connection.commit()
    finally:
        connection.close()

    response = await auth_client.post(
        "/api/v1/external/import/file",
        files={"file": ("History", db_path.read_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == 2
    assert body["skipped"] == 1
    assert body["matched_items"] == 1
    assert body["missing_fanhaos"] == ["XYZ-456"]

    async with app_session.begin():
        rows = (await app_session.scalars(select(ExternalActivity))).all()
    by_fanhao = {row.fanhao: row for row in rows if row.fanhao}
    assert by_fanhao["ABC-123"].watch_count == 5
    assert by_fanhao["ABC-123"].activity_type == "watch"
    assert by_fanhao["ABC-123"].activity_at == visit_time
    assert by_fanhao["XYZ-456"].matched_item_id is None


async def test_external_analytics(
    auth_client: AsyncClient, app_session
) -> None:
    await create_item(app_session, "SSIS-001")
    await app_session.commit()

    records = [
        {
            "url": "https://missav.com/dm13/ssis-001",
            "title": "SSIS-001",
            "activity_type": "watch",
            "visitCount": 3,
            "lastVisitTime": "2024-06-01T10:30:00Z",
            "tags": ["milf", "hd"],
        },
        {
            "url": "https://missav.com/ssis-001-chinese-subtitle",
            "title": "SSIS-001 Sub",
            "activity_type": "favorite",
            "lastVisitTime": "2024-06-01T10:45:00Z",
            "tags": ["hd", "中文字幕"],
        },
        {
            "url": "https://www.pornhub.com/view_video.php?viewkey=ph1",
            "title": "Hot MILF HD - Pornhub.com",
            "activity_type": "favorite",
            "lastVisitTime": "2024-06-01T22:15:00Z",
        },
        {
            "url": "https://www.javbus.com/ZZZ-999",
            "title": "ZZZ-999",
            "activity_type": "watch",
            "lastVisitTime": "2024-06-01T15:00:00Z",
        },
    ]
    imported = await auth_client.post("/api/v1/external/import/json", json=records)
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 4

    response = await auth_client.get("/api/v1/external/analytics")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_activities"] == 4
    assert body["total_watches"] == 4
    assert body["total_favorites"] == 2
    assert body["matched_count"] == 2
    assert body["missing_fanhao_count"] == 1

    platforms = {item["platform"]: item for item in body["by_platform"]}
    assert platforms["missav"] == {
        "platform": "missav",
        "total": 2,
        "watches": 3,
        "favorites": 1,
    }
    assert platforms["pornhub"]["total"] == 1
    assert platforms["pornhub"]["favorites"] == 1
    assert platforms["javbus"]["watches"] == 1

    hourly = body["hourly_distribution"]
    assert len(hourly) == 24
    assert hourly[10] == 4
    assert hourly[15] == 1
    assert hourly[22] == 1
    assert sum(hourly) == 6

    keywords = {item["keyword"]: item["count"] for item in body["top_keywords"]}
    assert keywords["hd"] == 3
    assert keywords["milf"] == 2

    series = {item["series_prefix"]: item["count"] for item in body["top_series"]}
    assert series["SSIS"] == 4
    assert series["ZZZ"] == 1

    recent = {item["platform"]: item for item in body["recent_platforms"]}
    assert set(recent) == {"missav", "pornhub", "javbus"}
    assert recent["missav"]["last_activity_at"] is not None


async def test_convert_ratings_preview_apply_and_preserve_existing(
    auth_client: AsyncClient, app_session
) -> None:
    item_a = await create_item(app_session, "SSIS-001")
    item_b = await create_item(app_session, "SSIS-002")
    item_c = await create_item(app_session, "SSIS-003")
    app_session.add_all(
        [
            ItemRate(
                item_id=item_b.id,
                rate_type=int(RateType.USER_RATE),
                rate_value=int(RateValue.DISLIKE),
                strength=1,
            ),
            ItemRate(
                item_id=item_c.id,
                rate_type=int(RateType.SYSTEM_RATE),
                rate_value=int(RateValue.LIKE),
                strength=1,
                score=0.8,
            ),
        ]
    )
    await app_session.commit()

    records = [
        {
            "url": "https://missav.com/dm13/ssis-001",
            "title": "SSIS-001",
            "activity_type": "favorite",
        },
        {
            "url": "https://missav.com/dm13/ssis-002",
            "title": "SSIS-002",
            "activity_type": "favorite",
        },
        {
            "url": "https://missav.com/dm13/ssis-002",
            "title": "SSIS-002 watch",
            "activity_type": "watch",
            "visitCount": 5,
        },
        {
            "url": "https://missav.com/dm13/ssis-003",
            "title": "SSIS-003",
            "activity_type": "favorite",
        },
    ]
    imported = await auth_client.post("/api/v1/external/import/json", json=records)
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 4

    preview = await auth_client.post(
        "/api/v1/external/convert-ratings", json={"dry_run": True}
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["dry_run"] is True
    assert preview_body["converted"] == 0
    assert preview_body["skipped_existing"] == 1
    assert preview_body["candidate_count"] == 2
    assert preview_body["count"] == 2
    candidates = {item["fanhao"]: item for item in preview_body["candidates"]}
    assert set(candidates) == {"SSIS-001", "SSIS-003"}
    assert candidates["SSIS-001"]["strength"] == 2

    async with app_session.begin():
        rate_a = await app_session.scalar(
            select(ItemRate).where(ItemRate.item_id == item_a.id)
        )
    assert rate_a is None

    applied = await auth_client.post(
        "/api/v1/external/convert-ratings",
        params={"dry_run": "false"},
    )
    assert applied.status_code == 200, applied.text
    applied_body = applied.json()
    assert applied_body["dry_run"] is False
    assert applied_body["converted"] == 2
    assert applied_body["converted_count"] == 2
    assert applied_body["skipped_existing"] == 1

    async with app_session.begin():
        rates = {
            rate.item_id: rate
            for rate in (await app_session.scalars(select(ItemRate))).all()
        }
    assert rates[item_a.id].rate_type == int(RateType.USER_RATE)
    assert rates[item_a.id].rate_value == int(RateValue.LIKE)
    assert rates[item_a.id].strength == 2
    assert rates[item_c.id].rate_type == int(RateType.USER_RATE)
    assert rates[item_c.id].strength == 2
    assert rates[item_b.id].rate_value == int(RateValue.DISLIKE)
    assert rates[item_b.id].strength == 1

    overwrite = await auth_client.post(
        "/api/v1/external/convert-ratings",
        json={
            "dry_run": False,
            "include_watches": True,
            "min_watch_count": 5,
            "overwrite_existing": True,
        },
    )
    assert overwrite.status_code == 200, overwrite.text
    assert overwrite.json()["converted"] == 3

    async with app_session.begin():
        refreshed_b = await app_session.scalar(
            select(ItemRate)
            .where(ItemRate.item_id == item_b.id)
            .execution_options(populate_existing=True)
        )
    assert refreshed_b is not None
    assert refreshed_b.rate_value == int(RateValue.LIKE)
    assert refreshed_b.strength == 2


async def test_external_sync_success_and_antibot_abort(
    app_env, auth_client: AsyncClient, app_session
) -> None:
    item = await create_item(app_session, "ABC-123")
    await app_session.commit()

    seen_headers: list[str] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("cookie", ""))
        html = (
            '<html><body><a href="/dm13/abc-123">ABC-123 Favorited</a>'
            '<a href="/login">Login</a></body></html>'
        )
        return httpx.Response(200, text=html, request=request)

    app_env.state.http_transport = httpx.MockTransport(ok_handler)
    synced = await auth_client.post(
        "/api/v1/external/sync",
        json={
            "platform": "missav",
            "url": "https://missav.com/favorites",
            "cookie": "session=abc",
            "activity_type": "favorite",
        },
    )
    assert synced.status_code == 200, synced.text
    body = synced.json()
    assert body["parsed"] == 1
    assert body["imported"] == 1
    assert body["matched_items"] == 1
    assert seen_headers == ["session=abc"]

    async with app_session.begin():
        row = await app_session.scalar(select(ExternalActivity))
    assert row is not None
    assert row.platform == "missav"
    assert row.activity_type == "favorite"
    assert row.matched_item_id == item.id

    def blocked_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            text="<html><title>Just a moment...</title>cf-challenge</html>",
            request=request,
        )

    blocked_transport = httpx.MockTransport(blocked_handler)
    with pytest.raises(BlockedByAntiBotError):
        await sync_platform_page(
            "missav",
            "https://missav.com/favorites",
            "session=abc",
            transport=blocked_transport,
        )

    app_env.state.http_transport = blocked_transport
    blocked = await auth_client.post(
        "/api/v1/external/sync",
        json={
            "platform": "missav",
            "url": "https://missav.com/favorites",
            "cookie": "session=abc",
        },
    )
    assert blocked.status_code in (403, 502)
    assert "导出" in blocked.json()["detail"]
    async with app_session.begin():
        count = await app_session.scalar(
            select(func.count()).select_from(ExternalActivity)
        )
    assert count == 1


async def test_crawl_missing_list_filter_and_delete(
    app_env, auth_client: AsyncClient, app_session
) -> None:
    await create_item(app_session, "SSIS-001")
    await app_session.commit()

    records = [
        {
            "url": "https://missav.com/dm13/ssis-001",
            "title": "SSIS-001",
            "activity_type": "watch",
        },
        {
            "url": "https://www.javbus.com/JUQ-999",
            "title": "JUQ-999",
            "activity_type": "watch",
        },
        {
            "url": "https://missav.com/dm13/zzz-001",
            "title": "ZZZ-001",
            "activity_type": "watch",
        },
    ]
    imported = await auth_client.post("/api/v1/external/import/json", json=records)
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported"] == 3
    assert imported.json()["missing_fanhaos"] == ["JUQ-999", "ZZZ-001"]

    filtered = await auth_client.get(
        "/api/v1/external/activities", params={"matched": "false"}
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 2
    searched = await auth_client.get(
        "/api/v1/external/activities", params={"q": "JUQ"}
    )
    assert searched.status_code == 200
    assert searched.json()["total"] == 1
    assert searched.json()["items"][0]["fanhao"] == "JUQ-999"

    received: list[dict] = []

    async def fake_crawl(context, payload):
        received.append(payload)
        await context.update(progress=1, total=1, message="fake crawl done")
        return {"ok": True}

    app_env.state.task_manager.register_handler("crawl", fake_crawl)
    missing_resp = await auth_client.post("/api/v1/external/crawl-missing")
    assert missing_resp.status_code == 200, missing_resp.text
    missing_body = missing_resp.json()
    assert missing_body["fanhaos"] == ["JUQ-999", "ZZZ-001"]
    assert missing_body["count"] == 2
    assert missing_body["fanhao_count"] == 2
    assert missing_body["job_id"] is not None
    job = await wait_for_job(missing_body["job_id"])
    assert job.status == "completed"
    assert received == [
        {
            "root_url": "https://www.javbus.com",
            "fanhaos": ["JUQ-999", "ZZZ-001"],
        }
    ]

    activities = (
        await auth_client.get("/api/v1/external/activities")
    ).json()["items"]
    target = next(item for item in activities if item["platform"] == "javbus")
    deleted = await auth_client.delete(
        f"/api/v1/external/activities/{target['id']}"
    )
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "External activity deleted"
    missing_delete = await auth_client.delete(
        f"/api/v1/external/activities/{target['id']}"
    )
    assert missing_delete.status_code == 404

    cleared = await auth_client.delete(
        "/api/v1/external/activities", params={"platform": "missav"}
    )
    assert cleared.status_code == 200
    assert cleared.json()["deleted"] == 2
    remaining = await auth_client.get("/api/v1/external/activities")
    assert remaining.json()["total"] == 0
