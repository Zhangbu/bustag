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
    CrawledMagnet,
    CrawledTag,
)

_FANHAO_RE = re.compile(rf"^(?P<fanhao>{FANHAO_PATTERN})$")
_TITLE_RE = re.compile(rf"^\s*(?P<fanhao>{FANHAO_PATTERN})\s+(?P<title>.+?)\s*$")
_DATE_RE = re.compile(r"(\d{4})[-/](\d{2})[-/](\d{2})")
_LENGTH_RE = re.compile(r"(\d{1,4})\s*(?:分鐘|分钟|min(?:ute)?s?)", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(\d{1,4})")
_INFO_HASH_RE = re.compile(r"urn:btih:([A-Za-z0-9]{32,40})", re.IGNORECASE)
_SIZE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(B|KB|MB|GB|TB|KIB|MIB|GIB|TIB)\b",
    re.IGNORECASE,
)
_SUBTITLE_RE = re.compile(r"\b(?:sub(?:title)?s?|subtitled)\b", re.IGNORECASE)

_SIZE_FACTORS = {
    "b": 1,
    "kb": 1024,
    "kib": 1024,
    "mb": 1024**2,
    "mib": 1024**2,
    "gb": 1024**3,
    "gib": 1024**3,
    "tb": 1024**4,
    "tib": 1024**4,
}

_MAGNET_LINK_LABELS = frozenset(
    {
        "磁力鏈接",
        "磁力链接",
        "磁力",
        "magnet",
        "magnet link",
        "download",
        "下載",
        "下载",
    }
)
_HD_MARKERS = ("高清", "高畫質", "high definition", "1080p", "720p", "4k")
_SUBTITLE_MARKERS = ("字幕", "中字", "中文字幕", "簡體字幕", "繁体字幕", "繁體字幕")

SAMPLE_SELECTOR = "#sample-waterfall a.sample-box"
MAGNET_SELECTOR = "a[href^='magnet:']"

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


def parse_length_minutes(text: str) -> int | None:
    """Extract a duration in minutes from a label such as ``120分鐘``."""
    match = _LENGTH_RE.search(text)
    if match:
        return int(match.group(1))
    match = _NUMBER_RE.search(text)
    return int(match.group(1)) if match else None


def _parse_size(text: str) -> tuple[str | None, int | None]:
    """Extract a human readable size and its byte count from *text*."""
    match = _SIZE_RE.search(text)
    if not match:
        return None, None
    size_text = match.group(0).strip()
    factor = _SIZE_FACTORS.get(match.group(2).lower())
    if factor is None:
        return size_text, None
    return size_text, int(float(match.group(1)) * factor)


def _magnet_container(anchor: Tag) -> Tag:
    """Return the row wrapping a magnet anchor so sibling cells can be read."""
    for parent in anchor.parents:
        if not isinstance(parent, Tag):
            continue
        if parent.name == "tr":
            return parent
        classes = {str(value).lower() for value in (parent.get("class") or [])}
        if classes & {"row", "magnet", "magnet-item", "magnet-row"}:
            return parent
    parent = anchor.parent
    return parent if isinstance(parent, Tag) else anchor


def _extract_magnet_name(container: Tag, anchor: Tag, fallback: str) -> str:
    for selector in (
        ".magnet-name",
        "span.name",
        "a.name",
        ".name",
        ".title",
        "a.title",
    ):
        element = container.select_one(selector)
        if element is None:
            continue
        value = element.get_text(" ", strip=True)
        if value and value.lower() not in _MAGNET_LINK_LABELS:
            return value

    # A separate (non-magnet) anchor often carries the release name.
    best = ""
    for link in container.find_all("a", href=True):
        href = str(link.get("href") or "")
        value = link.get_text(" ", strip=True)
        if href.startswith("magnet:") or not value:
            continue
        if value.lower() in _MAGNET_LINK_LABELS:
            continue
        if len(value) > len(best):
            best = value
    if best:
        return best

    title = anchor.get("title")
    if title:
        return str(title).strip()

    cleaned = container.get_text(" ", strip=True)
    for label in _MAGNET_LINK_LABELS:
        cleaned = re.sub(re.escape(label), " ", cleaned, flags=re.IGNORECASE)
    cleaned = _SIZE_RE.sub(" ", cleaned)
    cleaned = _DATE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -|,")
    return cleaned or fallback


def _is_hd(text: str) -> bool:
    lowered = text.lower()
    return "hd" in lowered or any(marker in lowered for marker in _HD_MARKERS)


def _has_subtitle(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _SUBTITLE_MARKERS) or bool(
        _SUBTITLE_RE.search(lowered)
    )


def parse_sample_images(
    soup: BeautifulSoup,
    base_url: str,
    selector: str = SAMPLE_SELECTOR,
) -> list[str]:
    """Extract sample gallery image URLs, preserving page order."""
    images: list[str] = []
    seen: set[str] = set()

    for anchor in soup.select(selector):
        link = anchor.get("href")
        if not link:
            image = anchor.select_one("img[src]")
            link = image.get("src") if image is not None else None
        if not link:
            continue
        absolute = urljoin(base_url, str(link))
        if absolute not in seen:
            seen.add(absolute)
            images.append(absolute)

    # Some mirrors omit the ``sample-box`` class but keep the gallery images.
    if not images:
        for image in soup.select("#sample-waterfall img[src]"):
            link = image.get("src")
            if not link:
                continue
            absolute = urljoin(base_url, str(link))
            if absolute not in seen:
                seen.add(absolute)
                images.append(absolute)
    return images


def parse_magnets(
    soup: BeautifulSoup,
    base_url: str,
    fanhao: str,
    selector: str = MAGNET_SELECTOR,
) -> list[CrawledMagnet]:
    """Parse magnet rows embedded in a detail page.

    Supports both table (``<tr>``) and bootstrap-grid layouts and tolerates
    localized labels. Duplicate URIs are collapsed.
    """
    magnets: list[CrawledMagnet] = []
    seen: set[str] = set()

    for anchor in soup.select(selector):
        href = anchor.get("href")
        if not href:
            continue
        magnet_uri = str(href).strip()
        if not magnet_uri:
            continue

        match = _INFO_HASH_RE.search(magnet_uri)
        info_hash = match.group(1).lower() if match else None
        key = info_hash or magnet_uri
        if key in seen:
            continue
        seen.add(key)

        container = _magnet_container(anchor)
        text = container.get_text(" ", strip=True)
        size_text, size_bytes = _parse_size(text)
        magnets.append(
            CrawledMagnet(
                magnet_uri=magnet_uri,
                name=_extract_magnet_name(container, anchor, fanhao),
                info_hash=info_hash,
                size_text=size_text,
                size_bytes=size_bytes,
                is_hd=_is_hd(text),
                has_subtitle=_has_subtitle(text),
                release_date=_parse_date(text),
            )
        )

    return magnets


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
        magnets = parse_magnets(soup, url, fanhao)
        sample_images = parse_sample_images(soup, url)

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
            magnets=magnets,
            sample_images=sample_images,
            meta={
                "cover_img_url": cover,
                "length": length_minutes,
                "magnets": len(magnets),
                "sample_images": len(sample_images),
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
        return parse_length_minutes(text)


__all__ = [
    "MAGNET_SELECTOR",
    "SAMPLE_SELECTOR",
    "JavBusAdapter",
    "parse_length_minutes",
    "parse_magnets",
    "parse_sample_images",
]
