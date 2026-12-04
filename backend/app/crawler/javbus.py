"""JavBus site adapter.

The v0.3 parser relied on fragile positional selectors
(``tags[1]``, ``tags[2]``) and a loose route regex. This adapter uses
label-based extraction, tolerates both traditional and simplified Chinese
headers, and validates fanhao boundaries with an explicit pattern.
"""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from app.crawler.base import (
    FANHAO_PATTERN,
    BaseSiteAdapter,
    CrawledItem,
    CrawledTag,
)

_FANHAO_RE = re.compile(rf"^(?P<fanhao>{FANHAO_PATTERN})$")
_TITLE_RE = re.compile(rf"^\s*(?P<fanhao>{FANHAO_PATTERN})\s+(?P<title>.+?)\s*$")
_DATE_RE = re.compile(r"(\d{4})[-/](\d{2})[-/](\d{2})")
_LENGTH_RE = re.compile(r"(\d{1,4})\s*(?:分鐘|分钟|min(?:ute)?s?)", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(\d{1,4})")

_TAG_TYPE_MAP = {
    "類別": "genre",
    "类别": "genre",
    "genre": "genre",
    "類型": "genre",
    "类型": "genre",
    "演員": "star",
    "演员": "star",
    "actor": "star",
    "actors": "star",
    "star": "star",
    "導演": "director",
    "导演": "director",
    "director": "director",
    "製作商": "maker",
    "制作商": "maker",
    "maker": "maker",
    "studio": "maker",
    "發行商": "publisher",
    "发行商": "publisher",
    "label": "publisher",
    "publisher": "publisher",
    "系列": "series",
    "series": "series",
}

# Fallback inference from a tag's href when no header label is present.
_HREF_TYPE_MAP = (
    ("/genre/", "genre"),
    ("/star/", "star"),
    ("/director/", "director"),
    ("/studio/", "maker"),
    ("/maker/", "maker"),
    ("/label/", "publisher"),
    ("/publisher/", "publisher"),
    ("/series/", "series"),
)


def _clean_header(text: str) -> str:
    return text.strip().strip(":：").strip().lower()


def _infer_type_from_href(href: str) -> str | None:
    lowered = href.lower()
    for marker, tag_type in _HREF_TYPE_MAP:
        if marker in lowered:
            return tag_type
    return None


def _parse_date(text: str) -> date | None:
    match = _DATE_RE.search(text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


class JavBusAdapter(BaseSiteAdapter):
    name = "javbus"

    def build_list_url(self, root_url: str, page: int) -> str:
        return urljoin(root_url.rstrip("/") + "/", f"page/{page}")

    def build_item_url(self, root_url: str, fanhao: str) -> str:
        return urljoin(root_url.rstrip("/") + "/", fanhao.strip())

    # -- listing -----------------------------------------------------------
    def parse_list_page(self, html: str, base_url: str) -> list[str]:
        soup = BeautifulSoup(html, "lxml")
        urls: list[str] = []
        seen: set[str] = set()

        for anchor in soup.select("a[href]"):
            href = anchor.get("href")
            if not href:
                continue
            absolute = urljoin(base_url, href)
            path = unquote(urlparse(absolute).path).rstrip("/")
            last_segment = path.rsplit("/", 1)[-1]
            if not _FANHAO_RE.fullmatch(last_segment):
                continue
            if absolute in seen:
                continue
            seen.add(absolute)
            urls.append(absolute)
        return urls

    # -- detail ------------------------------------------------------------
    def parse_detail_page(self, html: str, url: str) -> CrawledItem:
        soup = BeautifulSoup(html, "lxml")

        heading = soup.select_one("h3") or soup.select_one(".container h3")
        heading_text = heading.get_text(" ", strip=True) if heading else ""

        fanhao = ""
        title = heading_text
        title_match = _TITLE_RE.match(heading_text)
        if title_match:
            fanhao = title_match.group("fanhao")
            title = title_match.group("title")
        else:
            # Derive the fanhao from the URL path when the heading is unusual.
            last_segment = unquote(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1])
            if _FANHAO_RE.fullmatch(last_segment):
                fanhao = last_segment
            else:
                loose = re.search(FANHAO_PATTERN, heading_text) or re.search(FANHAO_PATTERN, url)
                if loose:
                    fanhao = loose.group(0)
            if not title:
                title = fanhao or heading_text

        fanhao = fanhao.strip().upper()
        title = title.strip()
        if not fanhao:
            raise ValueError(f"Could not determine fanhao from {url}")

        cover = self._parse_cover(soup, url)
        release_date, length_minutes, tags = self._parse_info(soup, url, heading_text)

        series_prefix = fanhao.split("-", 1)[0] if "-" in fanhao else fanhao
        return CrawledItem(
            fanhao=fanhao,
            title=title or fanhao,
            url=url,
            cover_img_url=cover,
            release_date=release_date,
            length_minutes=length_minutes,
            series_prefix=series_prefix,
            tags=tags,
            meta={
                "cover_img_url": cover,
                "length": length_minutes,
            },
        )

    def _parse_cover(self, soup: BeautifulSoup, url: str) -> str | None:
        for selector in (
            "div.screencap a[href]",
            "a.bigImage[href]",
            "div.screencap img[src]",
            "img.cover[src]",
        ):
            element = soup.select_one(selector)
            if element is None:
                continue
            link = element.get("href") or element.get("src")
            if link:
                return urljoin(url, link)
        return None

    def _parse_info(
        self,
        soup: BeautifulSoup,
        url: str,
        heading_text: str,
    ) -> tuple[date | None, int | None, list[CrawledTag]]:
        release_date: date | None = None
        length_minutes: int | None = None
        tags: list[CrawledTag] = []
        seen_tags: set[tuple[str, str]] = set()

        info_blocks = soup.select("div.col-md-3.info")
        if not info_blocks:
            info_blocks = soup.select("div.info")

        all_paragraphs: list[Tag] = []
        for block in info_blocks:
            all_paragraphs.extend(block.find_all("p", recursive=True))
        if not all_paragraphs:
            all_paragraphs = soup.find_all("p")

        # Accumulate links per paragraph so a header applies to every link in it.
        for paragraph in all_paragraphs:
            text = paragraph.get_text(" ", strip=True)
            header_element = paragraph.select_one("span.header")
            header = _clean_header(header_element.get_text(" ", strip=True)) if header_element else ""
            tag_type = _TAG_TYPE_MAP.get(header)

            if release_date is None and ("日期" in header or "date" in header or "發售" in text or "发行" in text):
                release_date = _parse_date(text)
            if release_date is None and not tag_type and text:
                # Fallback: a paragraph carrying a date label we did not map.
                if "日期" in text or "date" in text.lower():
                    release_date = _parse_date(text)

            if length_minutes is None and (
                "長度" in header or "长度" in header or "length" in header
            ):
                length_minutes = self._parse_length(text)
            if length_minutes is None and not tag_type and ("長度" in text or "长度" in text or "length" in text.lower()):
                length_minutes = self._parse_length(text)

            for link in paragraph.find_all("a", href=True):
                href = link.get("href") or ""
                value = link.get_text(" ", strip=True)
                if not href or not value:
                    continue
                resolved_type = tag_type or _infer_type_from_href(href)
                if resolved_type is None:
                    continue
                key = (resolved_type, value)
                if key in seen_tags:
                    continue
                seen_tags.add(key)
                tags.append(
                    CrawledTag(
                        type=resolved_type,
                        value=value,
                        url=urljoin(url, href),
                    )
                )

        if release_date is None:
            release_date = _parse_date(heading_text)

        return release_date, length_minutes, tags

    @staticmethod
    def _parse_length(text: str) -> int | None:
        match = _LENGTH_RE.search(text)
        if match:
            return int(match.group(1))
        match = _NUMBER_RE.search(text)
        return int(match.group(1)) if match else None


__all__ = ["JavBusAdapter"]
