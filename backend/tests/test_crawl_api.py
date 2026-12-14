"""Crawl trigger and proxy test API tests (no real network)."""

from __future__ import annotations

import httpx
from helpers import wait_for_job
from httpx import AsyncClient


async def _install_fake_crawl(app_env, received: list[dict]) -> None:
    async def fake_handler(context, payload):
        received.append(payload)
        await context.update(progress=1, total=1, message="fake crawl done")
        return {"ok": True}

    app_env.state.task_manager.register_handler("crawl", fake_handler)


async def test_run_crawl_queues_job_with_settings(
    app_env, auth_client: AsyncClient
) -> None:
    received: list[dict] = []
    await _install_fake_crawl(app_env, received)

    response = await auth_client.post(
        "/api/v1/crawl/run",
        json={
            "start_page": 2,
            "end_page": 3,
            "max_count": 5,
            "stop_after_existing": 2,
        },
    )
    assert response.status_code == 200, response.text
    job_id = response.json()["job_id"]
    assert response.json()["status"] == "pending"

    job = await wait_for_job(job_id)
    assert job.status == "completed"
    assert received == [
        {
            "root_url": "https://www.javbus.com",
            "start_page": 2,
            "end_page": 3,
            "max_count": 5,
            "stop_after_existing": 2,
        }
    ]


async def test_run_crawl_uses_configured_defaults(
    app_env, auth_client: AsyncClient
) -> None:
    received: list[dict] = []
    await _install_fake_crawl(app_env, received)
    await auth_client.put(
        "/api/v1/settings",
        json={"crawl.count": 42, "crawl.stop_after_existing": 7, "crawl.root_url": "https://x.test"},
    )

    response = await auth_client.post("/api/v1/crawl/run", json={})
    assert response.status_code == 200
    await wait_for_job(response.json()["job_id"])

    payload = received[0]
    assert payload["root_url"] == "https://x.test"
    assert payload["max_count"] == 42
    assert payload["stop_after_existing"] == 7
    assert payload["start_page"] == 1
    assert payload["end_page"] is None


async def test_run_crawl_validates_page_range(
    app_env, auth_client: AsyncClient
) -> None:
    received: list[dict] = []
    await _install_fake_crawl(app_env, received)
    response = await auth_client.post(
        "/api/v1/crawl/run", json={"start_page": 5, "end_page": 2}
    )
    assert response.status_code == 422


async def test_fanhao_crawl_normalizes_and_deduplicates(
    app_env, auth_client: AsyncClient
) -> None:
    received: list[dict] = []
    await _install_fake_crawl(app_env, received)

    response = await auth_client.post(
        "/api/v1/crawl/fanhaos",
        json={"fanhaos": ["abc-001", "ABC-001", " def-002 "]},
    )
    assert response.status_code == 200, response.text
    await wait_for_job(response.json()["job_id"])

    assert received[0]["fanhaos"] == ["ABC-001", "DEF-002"]
    assert received[0]["root_url"] == "https://www.javbus.com"

    empty = await auth_client.post("/api/v1/crawl/fanhaos", json={"fanhaos": []})
    assert empty.status_code == 422


async def test_test_mirrors_probes_all_domains_concurrently(
    app_env, auth_client: AsyncClient
) -> None:
    await auth_client.put(
        "/api/v1/settings",
        json={
            "crawl.root_url": "https://main.test",
            "crawl.mirror_urls": "https://mirror-ok.test,\nhttps://mirror-bad.test",
        },
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "mirror-bad.test":
            return httpx.Response(
                403,
                text="<html><title>Just a moment...</title></html>",
                request=request,
            )
        if request.url.host == "mirror-down.test":
            raise httpx.ConnectError("", request=request)
        return httpx.Response(200, text="<html>ok</html>", request=request)

    app_env.state.http_transport = httpx.MockTransport(handler)

    response = await auth_client.post("/api/v1/crawl/test-mirrors")
    assert response.status_code == 200, response.text
    mirrors = response.json()["mirrors"]
    assert [entry["url"] for entry in mirrors] == [
        "https://main.test",
        "https://mirror-ok.test",
        "https://mirror-bad.test",
    ]
    assert mirrors[0]["ok"] is True
    assert mirrors[0]["blocked"] is False
    assert mirrors[1]["ok"] is True
    assert mirrors[2]["ok"] is False
    assert mirrors[2]["status_code"] == 403
    assert mirrors[2]["blocked"] is True
    assert all(entry["latency_ms"] is not None for entry in mirrors)


async def test_proxy_connectivity_test(app_env, auth_client: AsyncClient) -> None:
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(204, request=request)

    app_env.state.http_transport = httpx.MockTransport(handler)

    response = await auth_client.post(
        "/api/v1/crawl/test-proxy", json={"url": "https://probe.test"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["status_code"] == 204
    assert body["latency_ms"] is not None
    assert body["proxy_used"] is False
    assert calls == ["https://probe.test"]


async def test_crawl_endpoints_require_auth(client: AsyncClient) -> None:
    assert (await client.post("/api/v1/crawl/run", json={})).status_code == 401
    assert (
        await client.post("/api/v1/crawl/fanhaos", json={"fanhaos": ["A-001"]})
    ).status_code == 401
    assert (await client.post("/api/v1/crawl/test-proxy", json={})).status_code == 401
    assert (await client.post("/api/v1/crawl/test-mirrors")).status_code == 401
