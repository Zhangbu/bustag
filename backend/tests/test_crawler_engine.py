"""AsyncCrawlerEngine tests using httpx.MockTransport (no network)."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import httpx
import pytest
from app.core.database import AsyncSessionLocal
from app.crawler.engine import AsyncCrawlerEngine
from app.crawler.javbus import JavBusAdapter
from app.models import Item, ItemTag, Tag
from helpers import FakeTaskContext, create_item
from sqlalchemy import func, select

ROOT = "https://site.test"


def detail_html(fanhao: str, title: str = "A title") -> str:
    return f"""
    <html><body><div class="container">
      <h3>{fanhao} {title}</h3>
      <div class="col-md-9 screencap">
        <a class="bigImage" href="https://img.test/{fanhao}.jpg"></a>
      </div>
      <div class="col-md-3 info">
        <p><span class="header">發售日期:</span> 2024-03-04</p>
        <p><span class="header">長度:</span> 120分鐘</p>
        <p><span class="header">類別:</span> <a href="/genre/g1">Drama</a></p>
        <p><span class="header">演員:</span> <a href="/star/s1">Alice</a></p>
      </div>
    </div></body></html>
    """


def list_html(fanhaos: list[str]) -> str:
    links = "".join(
        f'<a class="movie-box" href="{ROOT}/{fanhao}"><span>{fanhao}</span></a>'
        for fanhao in fanhaos
    )
    return f'<html><body><div id="waterfall">{links}</div></body></html>'


def make_transport(
    pages: dict[int, list[str]],
    *,
    detail_handler=None,
    on_request=None,
) -> httpx.MockTransport:
    async def handler(request: httpx.Request) -> httpx.Response:
        if on_request is not None:
            on_request(request)
        path = request.url.path
        if path.startswith("/page/"):
            page = int(path.rsplit("/", 1)[-1])
            if page not in pages:
                return httpx.Response(404, text="no page", request=request)
            return httpx.Response(200, text=list_html(pages[page]), request=request)
        fanhao = path.rstrip("/").rsplit("/", 1)[-1].upper()
        if detail_handler is not None:
            return await detail_handler(request, fanhao)
        return httpx.Response(200, text=detail_html(fanhao), request=request)

    return httpx.MockTransport(handler)


async def test_engine_concurrency_persistence_and_progress(db_env) -> None:
    fanhaos = [f"FAN-{index:03d}" for index in range(1, 7)]
    active = 0
    max_active = 0

    async def detail_handler(request: httpx.Request, fanhao: str) -> httpx.Response:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, text=detail_html(fanhao), request=request)

    transport = make_transport({1: fanhaos}, detail_handler=detail_handler)
    context = FakeTaskContext()
    engine = AsyncCrawlerEngine(concurrency=2, retries=0, transport=transport)

    async with engine:
        summary = await engine.crawl(root_url=ROOT, context=context, end_page=1, max_count=6)

    assert summary.items_created == 6
    assert summary.items_processed == 6
    assert summary.tags_created == 2
    assert summary.item_tags_created == 12
    assert summary.errors == 0
    assert summary.stopped_early is False
    assert max_active == 2, "semaphore should cap detail fetches at the configured concurrency"

    assert context.updates
    assert context.updates[-1]["progress"] == 6
    assert "Done" in context.updates[-1]["message"]

    async with AsyncSessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(Item)) == 6
        assert await session.scalar(select(func.count()).select_from(Tag)) == 2
        assert await session.scalar(select(func.count()).select_from(ItemTag)) == 12
        item = await session.scalar(select(Item).where(Item.fanhao == "FAN-001"))
        assert item is not None
        assert item.title == "A title"
        assert item.release_date == date(2024, 3, 4)
        assert item.length_minutes == 120
        assert item.series_prefix == "FAN"
        assert item.cover_img_url == "https://img.test/FAN-001.jpg"


async def test_engine_retries_5xx_and_network_errors(db_env) -> None:
    calls = 0

    async def flaky(request: httpx.Request, fanhao: str) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls <= 2:
            return httpx.Response(500, text="temporary", request=request)
        return httpx.Response(200, text=detail_html(fanhao), request=request)

    engine = AsyncCrawlerEngine(
        concurrency=1,
        retries=2,
        backoff=0.001,
        transport=make_transport({1: ["FAN-001"]}, detail_handler=flaky),
    )
    async with engine:
        summary = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)

    assert calls == 3
    assert summary.items_created == 1
    assert summary.errors == 0

    network_calls = 0

    async def network_flaky(request: httpx.Request, fanhao: str) -> httpx.Response:
        nonlocal network_calls
        network_calls += 1
        if network_calls <= 2:
            raise httpx.ConnectError("connection reset", request=request)
        return httpx.Response(200, text=detail_html(fanhao), request=request)

    engine = AsyncCrawlerEngine(
        concurrency=1,
        retries=2,
        backoff=0.001,
        transport=make_transport({1: ["NET-001"]}, detail_handler=network_flaky),
    )
    async with engine:
        summary = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)

    assert network_calls == 3
    assert summary.items_created == 1


async def test_engine_does_not_retry_404(db_env) -> None:
    calls = 0

    async def not_found(request: httpx.Request, fanhao: str) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404, text="missing", request=request)

    engine = AsyncCrawlerEngine(
        concurrency=1,
        retries=3,
        backoff=0.001,
        transport=make_transport({1: ["GONE-001"]}, detail_handler=not_found),
    )
    async with engine:
        summary = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)

    assert calls == 1
    assert summary.items_created == 0
    assert summary.errors == 1


async def test_engine_early_stop_on_consecutive_existing(db_env) -> None:
    async with AsyncSessionLocal() as session:
        await create_item(session, "EX-001")
        await create_item(session, "EX-002")
        await session.commit()

    requested_paths: list[str] = []
    transport = make_transport(
        {1: ["EX-001", "EX-002", "NEW-001"], 2: ["FAN-999"]},
        on_request=lambda request: requested_paths.append(request.url.path),
    )
    engine = AsyncCrawlerEngine(concurrency=1, retries=0, transport=transport)

    async with engine:
        summary = await engine.crawl(
            root_url=ROOT,
            start_page=1,
            max_count=100,
            stop_after_existing=2,
        )

    assert summary.stopped_early is True
    assert summary.pages_fetched == 1
    assert summary.items_existing == 2
    assert summary.items_created == 0
    assert "/page/2" not in requested_paths

    async with AsyncSessionLocal() as session:
        assert await session.scalar(select(Item).where(Item.fanhao == "NEW-001")) is None
        assert await session.scalar(select(func.count()).select_from(Item)) == 2


async def test_engine_deduplicates_listing_links(db_env) -> None:
    detail_calls = 0

    async def detail_handler(request: httpx.Request, fanhao: str) -> httpx.Response:
        nonlocal detail_calls
        detail_calls += 1
        return httpx.Response(200, text=detail_html(fanhao), request=request)

    html = (
        f'<html><body><div id="waterfall">'
        f'<a href="{ROOT}/DUP-001">one</a>'
        f'<a href="{ROOT}/DUP-001">again</a>'
        f'<a href="{ROOT}/DUP-002">two</a>'
        f"</div></body></html>"
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/page/1":
            return httpx.Response(200, text=html, request=request)
        return await detail_handler(request, request.url.path.rsplit("/", 1)[-1])

    engine = AsyncCrawlerEngine(concurrency=1, retries=0, transport=httpx.MockTransport(handler))
    async with engine:
        summary = await engine.crawl(root_url=ROOT, end_page=1, max_count=10)

    assert detail_calls == 2
    assert summary.items_found == 2
    assert summary.items_created == 2


async def test_engine_is_idempotent(db_env) -> None:
    transport = make_transport({1: ["IDEM-001", "IDEM-002"]})
    engine = AsyncCrawlerEngine(concurrency=1, retries=0, transport=transport)
    async with engine:
        first = await engine.crawl(root_url=ROOT, end_page=1, max_count=10)
    assert first.items_created == 2

    engine = AsyncCrawlerEngine(concurrency=1, retries=0, transport=transport)
    async with engine:
        second = await engine.crawl(root_url=ROOT, end_page=1, max_count=10)

    assert second.items_created == 0
    assert second.items_existing == 2
    assert second.tags_created == 0
    assert second.item_tags_created == 0

    async with AsyncSessionLocal() as session:
        assert await session.scalar(select(func.count()).select_from(Item)) == 2
        assert await session.scalar(select(func.count()).select_from(Tag)) == 2
        assert await session.scalar(select(func.count()).select_from(ItemTag)) == 4


async def test_engine_targeted_fanhao_crawl_deduplicates_and_uppercases(db_env) -> None:
    seen_urls: list[str] = []
    transport = make_transport(
        {},
        on_request=lambda request: seen_urls.append(request.url.path),
    )
    context = FakeTaskContext()
    engine = AsyncCrawlerEngine(concurrency=2, retries=0, transport=transport)

    async with engine:
        summary = await engine.crawl(
            root_url=ROOT,
            context=context,
            fanhaos=["fan-100", "FAN-100", "FAN-101"],
        )

    assert summary.items_created == 2
    assert sorted(seen_urls) == ["/FAN-100", "/FAN-101"]
    assert context.updates[-1]["progress"] == 2

    async with AsyncSessionLocal() as session:
        fanhaos = set((await session.scalars(select(Item.fanhao))).all())
        assert fanhaos == {"FAN-100", "FAN-101"}


async def test_engine_survives_parser_failure(db_env) -> None:
    class BrokenAdapter(JavBusAdapter):
        def parse_detail_page(self, html: str, url: str):
            raise ValueError("cannot parse")

    engine = AsyncCrawlerEngine(
        adapter=BrokenAdapter(),
        concurrency=1,
        retries=0,
        transport=make_transport({1: ["BROKEN-001"]}),
    )
    async with engine:
        summary: Any = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)

    assert summary.items_created == 0
    assert summary.errors == 1


@pytest.mark.parametrize("proxy", [None, "socks5://127.0.0.1:1080"])
def test_engine_client_configuration(proxy: str | None) -> None:
    # Constructing the engine must not open network connections; proxy is only
    # applied when the AsyncClient is created.
    engine = AsyncCrawlerEngine(proxy=proxy, delay_range=(0, 0))
    assert engine.proxy == proxy
    assert engine.delay_range == (0.0, 0.0)
