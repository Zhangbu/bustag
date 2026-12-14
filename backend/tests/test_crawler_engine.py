"""AsyncCrawlerEngine tests using httpx.MockTransport (no network)."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from typing import Any

import httpx
import pytest
from app.core.database import AsyncSessionLocal
from app.crawler.engine import AsyncCrawlerEngine, probe_connection
from app.crawler.javbus import JavBusAdapter
from app.models import Item, ItemMagnet, ItemTag, Tag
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


def rich_detail_html(fanhao: str, title: str = "A title") -> str:
    base = detail_html(fanhao, title)
    extras = f"""
      <div id="sample-waterfall">
        <a class="sample-box" href="https://img.test/{fanhao}-sample-1.jpg">
          <img src="https://img.test/{fanhao}-thumb-1.jpg">
        </a>
        <a class="sample-box" href="/samples/{fanhao}-2.jpg"></a>
      </div>
      <table id="magnet-table">
        <tr>
          <td><a href="magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01">磁力鏈接</a></td>
          <td><span class="magnet-name">{fanhao} 高清版</span></td>
          <td>5.25GB</td>
          <td><span class="btn">高清</span><span class="btn">中字</span></td>
          <td>2024-03-04</td>
        </tr>
      </table>
    """
    return base.replace("</div></body></html>", f"{extras}</div></body></html>")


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


async def test_probe_connection_reports_exception_type_for_empty_message() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("", request=request)

    result = await probe_connection(
        "https://unreachable.test", transport=httpx.MockTransport(handler)
    )
    assert result["ok"] is False
    assert result["error"] == "ConnectError"


async def test_probe_connection_detects_anti_bot_page() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            text="<html><title>Just a moment...</title><body>Cloudflare</body></html>",
            request=request,
        )

    result = await probe_connection("https://blocked.test", transport=httpx.MockTransport(handler))
    assert result["ok"] is False
    assert result["status_code"] == 403
    assert result["blocked"] is True


async def test_engine_raises_anti_bot_and_stops_without_mirror(db_env) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/page/"):
            return httpx.Response(
                403,
                text="<html><head><title>Attention Required! | Cloudflare</title></head></html>",
                request=request,
            )
        return httpx.Response(200, text=detail_html("FAN-001"), request=request)

    engine = AsyncCrawlerEngine(
        concurrency=1, retries=0, transport=httpx.MockTransport(handler)
    )
    async with engine:
        summary = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)

    assert summary.items_created == 0
    assert summary.pages_fetched == 0
    assert summary.errors == 1
    assert any("Blocked by anti-bot" in message for message in summary.error_messages)


async def test_engine_fails_over_to_mirror_on_anti_bot(db_env) -> None:
    main = "https://main.test"
    mirror = "https://mirror.test"
    requested_hosts: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requested_hosts.append(request.url.host)
        if request.url.host == "main.test":
            return httpx.Response(
                403,
                text="<html><title>Just a moment...</title></html>",
                request=request,
            )
        if request.url.path.startswith("/page/"):
            return httpx.Response(
                200,
                text=list_html(["MIR-001"]).replace(ROOT, mirror),
                request=request,
            )
        return httpx.Response(
            200,
            text=rich_detail_html(request.url.path.rsplit("/", 1)[-1]),
            request=request,
        )

    context = FakeTaskContext()
    engine = AsyncCrawlerEngine(
        concurrency=1,
        retries=0,
        mirror_urls=[mirror],
        transport=httpx.MockTransport(handler),
    )
    async with engine:
        summary = await engine.crawl(root_url=main, context=context, end_page=1, max_count=1)

    assert summary.items_created == 1
    assert summary.active_mirror == mirror
    assert summary.mirror_switches >= 1
    assert summary.blocked_mirrors == [main]
    assert "main.test" in requested_hosts and "mirror.test" in requested_hosts


async def test_engine_fails_over_on_network_error(db_env) -> None:
    main = "https://down.test"
    mirror = "https://up.test"

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "down.test":
            raise httpx.ConnectError("", request=request)
        if request.url.path.startswith("/page/"):
            return httpx.Response(
                200,
                text=list_html(["NET-002"]).replace(ROOT, mirror),
                request=request,
            )
        return httpx.Response(200, text=detail_html("NET-002"), request=request)

    engine = AsyncCrawlerEngine(
        concurrency=1,
        retries=0,
        mirror_urls=[mirror],
        transport=httpx.MockTransport(handler),
    )
    async with engine:
        summary = await engine.crawl(root_url=main, end_page=1, max_count=1)

    assert summary.items_created == 1
    assert summary.active_mirror == mirror
    assert summary.mirror_switches >= 1
    assert summary.blocked_mirrors == []


async def test_engine_merges_existmag_cookie_and_referer(db_env) -> None:
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        fanhao = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, text=detail_html(fanhao), request=request)

    engine = AsyncCrawlerEngine(
        concurrency=1,
        retries=0,
        cookie="session=abc; existmag=none",
        existmag_cookie=True,
        referer="https://ref.test/",
        transport=httpx.MockTransport(handler),
    )
    async with engine:
        summary = await engine.crawl(root_url=ROOT, fanhaos=["COOK-001"])

    assert summary.items_created == 1
    assert requests
    cookie = requests[0].headers["Cookie"]
    assert "session=abc" in cookie
    assert "existmag=all" in cookie
    assert "existmag=none" not in cookie
    assert requests[0].headers["Referer"] == "https://ref.test/"


async def test_engine_persists_magnets_and_sample_images_idempotently(db_env) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/page/"):
            return httpx.Response(
                200, text=list_html(["MAG-001"]), request=request
            )
        fanhao = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, text=rich_detail_html(fanhao), request=request)

    transport = httpx.MockTransport(handler)
    engine = AsyncCrawlerEngine(concurrency=1, retries=0, transport=transport)
    async with engine:
        first = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)
    assert first.items_created == 1
    assert first.magnets_created == 1

    engine = AsyncCrawlerEngine(concurrency=1, retries=0, transport=transport)
    async with engine:
        second = await engine.crawl(root_url=ROOT, end_page=1, max_count=1)
    assert second.items_created == 0
    assert second.magnets_created == 0

    async with AsyncSessionLocal() as session:
        item = await session.scalar(select(Item).where(Item.fanhao == "MAG-001"))
        assert item is not None
        samples = json.loads(item.sample_images_json or "[]")
        assert samples == [
            "https://img.test/MAG-001-sample-1.jpg",
            "https://site.test/samples/MAG-001-2.jpg",
        ]

        magnets = (await session.scalars(select(ItemMagnet))).all()
        assert len(magnets) == 1
        magnet = magnets[0]
        assert magnet.info_hash == "abcdef0123456789abcdef0123456789abcdef01"
        assert magnet.name == "MAG-001 高清版"
        assert magnet.size_text == "5.25GB"
        assert magnet.size_bytes == int(5.25 * 1024**3)
        assert magnet.is_hd is True
        assert magnet.has_subtitle is True
        assert magnet.release_date == date(2024, 3, 4)
