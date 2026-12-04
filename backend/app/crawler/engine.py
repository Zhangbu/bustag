"""Async crawler engine: concurrency, retries, persistence and early stop."""

from __future__ import annotations

import asyncio
import json
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.database import AsyncSessionLocal
from app.core.logging import get_logger
from app.crawler.base import BaseSiteAdapter, CrawledItem
from app.crawler.javbus import JavBusAdapter
from app.models import Item, ItemTag, Tag
from app.services.settings import DEFAULT_USER_AGENT

logger = get_logger("crawler.engine")

SessionFactory = Callable[[], AsyncSession]


class RetryableHTTPError(Exception):
    """Raised for HTTP 429/5xx responses that should be retried."""

    def __init__(self, status_code: int, url: str) -> None:
        super().__init__(f"Retryable HTTP {status_code} for {url}")
        self.status_code = status_code
        self.url = url


@dataclass
class CrawlSummary:
    pages_fetched: int = 0
    items_found: int = 0
    items_processed: int = 0
    items_created: int = 0
    items_updated: int = 0
    items_existing: int = 0
    tags_created: int = 0
    item_tags_created: int = 0
    errors: int = 0
    stopped_early: bool = False
    error_messages: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, (httpx.TransportError, httpx.TimeoutException, RetryableHTTPError))


class AsyncCrawlerEngine:
    """Crawls a site through a :class:`BaseSiteAdapter`.

    The engine is an async context manager; it creates its own
    ``httpx.AsyncClient`` unless a transport/client is injected.
    """

    def __init__(
        self,
        adapter: BaseSiteAdapter | None = None,
        *,
        concurrency: int = 4,
        delay_range: tuple[float, float] = (0.0, 0.0),
        timeout: float = 30.0,
        retries: int = 3,
        backoff: float = 0.5,
        proxy: str | None = None,
        user_agent: str | None = None,
        cookie: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        client: httpx.AsyncClient | None = None,
        session_factory: SessionFactory | None = None,
    ) -> None:
        self.adapter = adapter or JavBusAdapter()
        self.concurrency = max(1, int(concurrency))
        low, high = delay_range
        self.delay_range = (max(0.0, float(low)), max(0.0, float(high)))
        if self.delay_range[0] > self.delay_range[1]:
            self.delay_range = (self.delay_range[1], self.delay_range[0])
        self.timeout = timeout
        self.retries = max(0, int(retries))
        self.backoff = max(0.0, float(backoff))
        self.proxy = proxy or None
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self.cookie = cookie or None
        self._transport = transport
        self._client = client
        self._owns_client = False
        self._session_factory = session_factory or AsyncSessionLocal
        self._semaphore = asyncio.Semaphore(self.concurrency)

    # -- lifecycle ---------------------------------------------------------
    async def __aenter__(self) -> AsyncCrawlerEngine:
        if self._client is None:
            headers = {
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            }
            if self.cookie:
                headers["Cookie"] = self.cookie
            kwargs: dict[str, Any] = {
                "headers": headers,
                "timeout": self.timeout,
                "follow_redirects": True,
            }
            if self._transport is not None:
                kwargs["transport"] = self._transport
            if self.proxy:
                kwargs["proxy"] = self.proxy
            self._client = httpx.AsyncClient(**kwargs)
            self._owns_client = True
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
        self._client = None
        self._owns_client = False

    # -- HTTP --------------------------------------------------------------
    async def _fetch(self, url: str) -> str:
        if self._client is None:
            raise RuntimeError("Crawler engine must be used as an async context manager")

        if self.delay_range[1] > 0:
            await asyncio.sleep(random.uniform(*self.delay_range))

        retrying = AsyncRetrying(
            stop=stop_after_attempt(self.retries + 1),
            wait=wait_exponential(multiplier=self.backoff, min=self.backoff, max=8.0),
            retry=retry_if_exception_type(
                (httpx.TransportError, httpx.TimeoutException, RetryableHTTPError)
            ),
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                response = await self._client.get(url)
                if response.status_code == 429 or response.status_code >= 500:
                    raise RetryableHTTPError(response.status_code, url)
                response.raise_for_status()
                return response.text
        raise RuntimeError("unreachable")  # pragma: no cover

    async def _fetch_many(self, urls: Sequence[str]) -> list[str | BaseException]:
        async def fetch_one(url: str) -> str | BaseException:
            async with self._semaphore:
                try:
                    return await self._fetch(url)
                except Exception as exc:  # noqa: BLE001 - collected per item
                    return exc

        return list(await asyncio.gather(*(fetch_one(url) for url in urls)))

    # -- public crawl API --------------------------------------------------
    async def crawl(
        self,
        *,
        root_url: str,
        context: Any | None = None,
        start_page: int = 1,
        end_page: int | None = None,
        max_count: int | None = 100,
        stop_after_existing: int = 0,
        fanhaos: Sequence[str] | None = None,
        session_factory: SessionFactory | None = None,
    ) -> CrawlSummary:
        if self._client is None:
            async with self:
                return await self.crawl(
                    root_url=root_url,
                    context=context,
                    start_page=start_page,
                    end_page=end_page,
                    max_count=max_count,
                    stop_after_existing=stop_after_existing,
                    fanhaos=fanhaos,
                    session_factory=session_factory,
                )

        factory = session_factory or self._session_factory
        summary = CrawlSummary()
        limit = max_count if max_count is not None and max_count > 0 else None

        if fanhaos is not None:
            await self._crawl_fanhaos(root_url, fanhaos, summary, context, factory)
        else:
            await self._crawl_pages(
                root_url,
                start_page=start_page,
                end_page=end_page,
                limit=limit,
                stop_after_existing=max(0, int(stop_after_existing or 0)),
                summary=summary,
                context=context,
                factory=factory,
            )

        await self._report(
            context,
            summary,
            limit or summary.items_processed,
            f"Done: {summary.items_created} new, {summary.items_updated} updated, "
            f"{summary.items_existing} existing",
        )
        return summary

    async def _crawl_fanhaos(
        self,
        root_url: str,
        fanhaos: Sequence[str],
        summary: CrawlSummary,
        context: Any | None,
        factory: SessionFactory,
    ) -> None:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in fanhaos:
            fanhao = str(raw).strip().upper()
            if not fanhao or fanhao in seen:
                continue
            seen.add(fanhao)
            normalized.append(fanhao)

        summary.items_found = len(normalized)
        urls = [self.adapter.build_item_url(root_url, fanhao) for fanhao in normalized]
        await self._report(context, summary, len(urls), f"Fetching {len(urls)} fanhaos")

        for start in range(0, len(urls), max(self.concurrency, 1)):
            chunk = urls[start : start + max(self.concurrency, 1)]
            await self._process_chunk(chunk, summary, context, factory, len(urls), stop_after_existing=0)

    async def _crawl_pages(
        self,
        root_url: str,
        *,
        start_page: int,
        end_page: int | None,
        limit: int | None,
        stop_after_existing: int,
        summary: CrawlSummary,
        context: Any | None,
        factory: SessionFactory,
    ) -> None:
        page = max(1, int(start_page))
        max_pages = end_page if end_page is not None else page + 499
        seen: set[str] = set()
        # Consecutive already-stored items, kept across pages.
        consecutive_existing = 0

        while page <= max(1, int(max_pages)):
            list_url = self.adapter.build_list_url(root_url, page)
            try:
                html = await self._fetch(list_url)
            except Exception as exc:  # noqa: BLE001
                summary.errors += 1
                summary.error_messages.append(f"{list_url}: {exc}")
                break

            summary.pages_fetched += 1
            links = self.adapter.parse_list_page(html, list_url)
            new_links = [link for link in links if link not in seen]
            for link in new_links:
                seen.add(link)
            summary.items_found += len(new_links)

            if not new_links:
                break

            await self._report(
                context,
                summary,
                limit or summary.items_found,
                f"Page {page}: {len(new_links)} items",
            )

            stop = False
            chunk_size = max(self.concurrency * 2, 2)
            for start in range(0, len(new_links), chunk_size):
                chunk = new_links[start : start + chunk_size]
                stop = await self._process_chunk(
                    chunk,
                    summary,
                    context,
                    factory,
                    limit or summary.items_found,
                    stop_after_existing=stop_after_existing,
                    consecutive_existing=consecutive_existing,
                    limit=limit,
                )
                # Recompute the streak from the last processed item; the chunk
                # helper returns early only when the whole run must stop.
                consecutive_existing = self._consecutive_streak
                if stop:
                    break

            if stop or summary.stopped_early:
                break

            page += 1

    async def _process_chunk(
        self,
        urls: Sequence[str],
        summary: CrawlSummary,
        context: Any | None,
        factory: SessionFactory,
        total_hint: int,
        *,
        stop_after_existing: int,
        consecutive_existing: int = 0,
        limit: int | None = None,
    ) -> bool:
        results = await self._fetch_many(urls)
        self._consecutive_streak = consecutive_existing

        for url, result in zip(urls, results, strict=True):
            if limit is not None and summary.items_created >= limit:
                return True
            if isinstance(result, BaseException):
                summary.errors += 1
                summary.error_messages.append(f"{url}: {result}")
                continue

            try:
                crawled = self.adapter.parse_detail_page(result, url)
                status = await self._save_item(crawled, summary, factory)
            except Exception as exc:  # noqa: BLE001 - one bad page must not kill the job
                summary.errors += 1
                summary.error_messages.append(f"{url}: {exc}")
                logger.warning("Failed to process %s: %s", url, exc)
                continue

            summary.items_processed += 1
            if status == "created":
                summary.items_created += 1
                self._consecutive_streak = 0
            elif status == "updated":
                summary.items_updated += 1
                self._consecutive_streak += 1
            else:
                summary.items_existing += 1
                self._consecutive_streak += 1

            await self._report(
                context,
                summary,
                total_hint,
                f"Processed {crawled.fanhao} ({status})",
            )

            if stop_after_existing and self._consecutive_streak >= stop_after_existing:
                summary.stopped_early = True
                return True

        return False

    _consecutive_streak: int = 0

    async def _report(self, context: Any | None, summary: CrawlSummary, total: int, message: str) -> None:
        if context is None:
            return
        try:
            await context.update(
                progress=summary.items_processed,
                total=max(0, int(total)),
                message=message,
                result=summary.as_dict(),
            )
        except Exception:  # pragma: no cover - progress must never break crawling
            logger.debug("Failed to report crawl progress", exc_info=True)

    # -- persistence -------------------------------------------------------
    async def _save_item(
        self,
        crawled: CrawledItem,
        summary: CrawlSummary,
        factory: SessionFactory,
    ) -> str:
        async with factory() as session:
            item = await session.scalar(select(Item).where(Item.fanhao == crawled.fanhao))
            if item is None:
                url = await self._safe_url(session, crawled.url, None, crawled.fanhao)
                item = Item(
                    fanhao=crawled.fanhao,
                    title=crawled.title,
                    url=url,
                    release_date=crawled.release_date,
                    length_minutes=crawled.length_minutes,
                    series_prefix=crawled.series_prefix,
                    cover_img_url=crawled.cover_img_url,
                    source_site=self.adapter.name,
                    meta_json=json.dumps(crawled.meta, ensure_ascii=False),
                )
                session.add(item)
                await session.flush()
                status = "created"
            else:
                needs_update = (
                    item.source_site == "local"
                    or item.title == item.fanhao
                    or not item.cover_img_url
                    or item.release_date is None
                )
                if needs_update:
                    await self._apply_fields(session, item, crawled)
                    status = "updated"
                else:
                    status = "existing"

            tags_created, links_created = await self._sync_tags(session, item, crawled)
            await session.commit()

            summary.tags_created += tags_created
            summary.item_tags_created += links_created
            return status

    async def _apply_fields(self, session: AsyncSession, item: Item, crawled: CrawledItem) -> None:
        item.url = await self._safe_url(session, crawled.url, item.id, crawled.fanhao)
        item.title = crawled.title
        item.source_site = self.adapter.name
        if crawled.release_date is not None:
            item.release_date = crawled.release_date
        if crawled.length_minutes is not None:
            item.length_minutes = crawled.length_minutes
        if crawled.series_prefix:
            item.series_prefix = crawled.series_prefix
        if crawled.cover_img_url:
            item.cover_img_url = crawled.cover_img_url
        item.meta_json = json.dumps(crawled.meta, ensure_ascii=False)

    @staticmethod
    async def _safe_url(
        session: AsyncSession,
        url: str,
        item_id: int | None,
        fanhao: str,
    ) -> str:
        conditions = [Item.url == url]
        if item_id is not None:
            conditions.append(Item.id != item_id)
        owner = await session.scalar(select(Item.id).where(and_(*conditions)))
        if owner is None:
            return url
        return f"javbus://{fanhao}"

    async def _sync_tags(
        self,
        session: AsyncSession,
        item: Item,
        crawled: CrawledItem,
    ) -> tuple[int, int]:
        if not crawled.tags:
            return 0, 0

        keys = {(tag.type, tag.value) for tag in crawled.tags}
        conditions = [and_(Tag.type_ == tag_type, Tag.value == value) for tag_type, value in keys]
        existing = {
            (tag.type_, tag.value): tag
            for tag in (await session.scalars(select(Tag).where(or_(*conditions)))).all()
        }

        tags_created = 0
        tag_by_key: dict[tuple[str, str], Tag] = dict(existing)
        for crawled_tag in crawled.tags:
            key = (crawled_tag.type, crawled_tag.value)
            tag = tag_by_key.get(key)
            if tag is None:
                tag = Tag(type_=crawled_tag.type, value=crawled_tag.value, url=crawled_tag.url)
                session.add(tag)
                await session.flush()
                tag_by_key[key] = tag
                tags_created += 1
            elif tag.url is None and crawled_tag.url:
                tag.url = crawled_tag.url

        linked_tag_ids = set(
            (
                await session.scalars(
                    select(ItemTag.tag_id).where(ItemTag.item_id == item.id)
                )
            ).all()
        )
        links_created = 0
        for tag in tag_by_key.values():
            if tag.id in linked_tag_ids:
                continue
            session.add(ItemTag(item_id=item.id, tag_id=tag.id))
            linked_tag_ids.add(tag.id)
            links_created += 1
        return tags_created, links_created


async def probe_connection(
    url: str,
    *,
    proxy: str | None = None,
    timeout: float = 10.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Measure connectivity to *url*, optionally through *proxy*."""
    if not url:
        return {"ok": False, "status_code": None, "latency_ms": None, "error": "No URL configured"}

    start = time.perf_counter()
    kwargs: dict[str, Any] = {"timeout": timeout, "follow_redirects": True}
    if proxy:
        kwargs["proxy"] = proxy
    if transport is not None:
        kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**kwargs) as client:
            response = await client.get(url)
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return {
            "ok": response.status_code < 400,
            "status_code": response.status_code,
            "latency_ms": elapsed,
            "url": url,
            "proxy_used": bool(proxy),
        }
    except Exception as exc:  # noqa: BLE001 - reported to the caller
        elapsed = round((time.perf_counter() - start) * 1000, 2)
        return {
            "ok": False,
            "status_code": None,
            "latency_ms": elapsed,
            "url": url,
            "proxy_used": bool(proxy),
            "error": str(exc),
        }


__all__ = ["AsyncCrawlerEngine", "CrawlSummary", "RetryableHTTPError", "probe_connection"]
