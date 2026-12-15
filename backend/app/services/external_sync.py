"""Optional user-authorised Cookie sync for external platforms.

This module intentionally never attempts to bypass anti-bot challenges: any
Cloudflare / CAPTCHA / 403 response aborts immediately via
:func:`app.crawler.anti_bot.ensure_not_blocked`.
"""

from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.crawler import anti_bot
from app.crawler.anti_bot import BlockedByAntiBotError
from app.services.external_importer import (
    ParsedExternalActivity,
    parse_platform_url,
)
from app.services.settings import DEFAULT_USER_AGENT

DEFAULT_TIMEOUT = 30.0


def parse_platform_page_html(
    platform: str,
    page_url: str,
    html: str,
    *,
    activity_type: str = "watch",
) -> list[ParsedExternalActivity]:
    """Extract supported item links and titles from a listing/favorite page."""
    soup = BeautifulSoup(html, "html.parser")
    results: list[ParsedExternalActivity] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href") or "").strip()
        if not href or href.lower().startswith(("javascript:", "mailto:", "#")):
            continue
        resolved = urljoin(page_url, href)
        title = (
            anchor.get_text(" ", strip=True)
            or str(anchor.get("title") or "").strip()
            or str(anchor.get("aria-label") or "").strip()
        )
        parsed = parse_platform_url(
            resolved,
            title,
            activity_type=activity_type,
            only_supported_platforms=True,
        )
        if parsed is None:
            continue
        normalized_platform = str(platform or "").strip().lower()
        if normalized_platform in ("missav", "pornhub", "javbus", "javdb"):
            parsed.platform = normalized_platform
        key = (parsed.platform, parsed.activity_type, parsed.url)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        results.append(parsed)
    return results


async def sync_platform_page(
    platform: str,
    url: str,
    cookie: str,
    proxy: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    activity_type: str = "watch",
    timeout: float = DEFAULT_TIMEOUT,
) -> list[ParsedExternalActivity]:
    """Fetch an authorised page with the user's cookie and parse item links.

    Raises :class:`BlockedByAntiBotError` when the upstream returns a
    Cloudflare / CAPTCHA / 403 challenge page.
    """
    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if (cookie or "").strip():
        headers["Cookie"] = cookie.strip()

    client_kwargs: dict[str, object] = {
        "headers": headers,
        "timeout": timeout,
        "follow_redirects": True,
    }
    if transport is not None:
        client_kwargs["transport"] = transport
    if proxy:
        client_kwargs["proxy"] = proxy

    async with httpx.AsyncClient(**client_kwargs) as client:  # type: ignore[arg-type]
        response = await client.get(url)

    # Always check the challenge markers before parsing or trusting the body.
    anti_bot.ensure_not_blocked(response.status_code, response.text, url=url)
    response.raise_for_status()

    return parse_platform_page_html(
        platform,
        str(response.url or url),
        response.text,
        activity_type=activity_type,
    )


__all__ = [
    "BlockedByAntiBotError",
    "parse_platform_page_html",
    "sync_platform_page",
]
