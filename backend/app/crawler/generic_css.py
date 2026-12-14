"""Configurable CSS-selector site adapter.

Many JavBus-like mirrors share the same information model but use different
class names. :class:`GenericCSSAdapter` lets an operator describe a site with
a small dictionary of CSS selectors instead of writing another parser.

Example::

    adapter = GenericCSSAdapter(
        {
            "list_item": "article.movie a[href]",
            "heading": "h1.detail-title",
            "info": ".meta li",
            "info_header": "strong",
            "tag_link": ".meta a[href]",
            "sample": ".gallery a[href]",
            "magnet": "a[href^='magnet:']",
        }
    )

Selectors may also be supplied in nested ``list`` / ``detail`` / ``urls``
mappings; both forms are merged over the defaults.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from app.crawler.base import (
    FANHAO_PATTERN,
    BaseSiteAdapter,
    CrawledItem,
    CrawledTag,
)
from app.crawler.javbus import (
    _TAG_TYPE_MAP,
    JavBusAdapter,
    _clean_header,
    _infer_type_from_href,
    _parse_date,
    parse_length_minutes,
    parse_magnets,
    parse_sample_images,
)

DEFAULT_GENERIC_CSS_CONFIG: dict[str, Any] = {
    "list_item": "a.movie-box[href]",
    "list_link_attr": "href",
    "list_url_template": "page/{page}",
    "item_url_template": "{fanhao}",
    "heading": "h3",
    "cover": "a.bigImage[href]",
    "info": "div.info p",
    "info_header": "span.header",
    "tag_link": "a[href]",
    "sample": "#sample-waterfall a.sample-box",
    "magnet": "a[href^='magnet:']",
    "fanhao_pattern": FANHAO_PATTERN,
}

# Nested-form key -> flat key.
_NESTED_KEYS: dict[str, dict[str, str]] = {
    "list": {
        "item": "list_item",
        "selector": "list_item",
        "link_attr": "list_link_attr",
        "url_template": "list_url_template",
    },
    "detail": {
        "heading": "heading",
        "title": "heading",
        "cover": "cover",
        "info": "info",
        "paragraph": "info",
        "header": "info_header",
        "tag_link": "tag_link",
        "sample": "sample",
        "samples": "sample",
        "magnet": "magnet",
        "magnets": "magnet",
    },
    "urls": {
        "list": "list_url_template",
        "item": "item_url_template",
    },
}


class GenericCSSAdapter(BaseSiteAdapter):
    """Parse a JavBus-like site described by a CSS selector configuration."""

    name = "generic_css"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = _normalize_config(config)

    # -- URL builders ------------------------------------------------------
    def build_list_url(self, root_url: str, page: int) -> str:
        template = str(self.config["list_url_template"])
        return urljoin(root_url.rstrip("/") + "/", template.format(page=page))

    def build_item_url(self, root_url: str, fanhao: str) -> str:
        template = str(self.config["item_url_template"])
        return urljoin(root_url.rstrip("/") + "/", template.format(fanhao=quote(fanhao)))

    # -- listing -----------------------------------------------------------
    def parse_list_page(self, html: str, base_url: str) -> list[str]:
        soup = BeautifulSoup(html, "lxml")
        selector = str(self.config["list_item"])
        link_attr = str(self.config["list_link_attr"])
        pattern = str(self.config["fanhao_pattern"])
        fanhao_re = re.compile(rf"^(?P<fanhao>{pattern})$")
        urls: list[str] = []
        seen: set[str] = set()
        for element in soup.select(selector):
            link = element.get(link_attr)
            if not link and element.name != "a":
                anchor = element.select_one("a[href]")
                link = anchor.get("href") if anchor is not None else None
            if not link:
                continue
            absolute = urljoin(base_url, str(link))
            path = unquote(urlparse(absolute).path).rstrip("/")
            last_segment = path.rsplit("/", 1)[-1]
            if not fanhao_re.fullmatch(last_segment):
                continue
            if absolute in seen:
                continue
            seen.add(absolute)
            urls.append(absolute)
        return urls

    # -- detail ------------------------------------------------------------
    def parse_detail_page(self, html: str, url: str) -> CrawledItem:
        soup = BeautifulSoup(html, "lxml")
        heading = soup.select_one(str(self.config["heading"]))
        heading_text = heading.get_text(" ", strip=True) if heading else ""

        fanhao, title = _split_heading(heading_text, url, str(self.config["fanhao_pattern"]))
        if not fanhao:
            raise ValueError(f"Could not determine fanhao from {url}")

        cover = self._parse_cover(soup, url)
        release_date, length_minutes, tags = self._parse_info(soup, url, heading_text)
        magnets = parse_magnets(soup, url, fanhao, str(self.config["magnet"]))
        sample_images = parse_sample_images(soup, url, str(self.config["sample"]))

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
        element = soup.select_one(str(self.config["cover"]))
        if element is None:
            return None
        link = element.get("href") or element.get("src")
        return urljoin(url, str(link)) if link else None

    def _parse_info(
        self,
        soup: BeautifulSoup,
        url: str,
        heading_text: str,
    ) -> tuple[date | None, int | None, list[CrawledTag]]:
        tag_type_map = dict(_TAG_TYPE_MAP)
        tag_type_map.update(
            {
                str(key).strip().lower(): str(value)
                for key, value in (self.config.get("tag_type_map") or {}).items()
            }
        )

        paragraphs = list(soup.select(str(self.config["info"])))
        if not paragraphs:
            paragraphs = soup.find_all("p")

        release_date = None
        length_minutes = None
        tags: list[CrawledTag] = []
        seen_tags: set[tuple[str, str]] = set()

        for paragraph in paragraphs:
            if not isinstance(paragraph, Tag):
                continue
            text = paragraph.get_text(" ", strip=True)
            header_element = paragraph.select_one(str(self.config["info_header"]))
            header = (
                _clean_header(header_element.get_text(" ", strip=True))
                if header_element is not None
                else ""
            )
            tag_type = tag_type_map.get(header)

            if release_date is None and (
                "日期" in header or "date" in header or "發售" in text or "发行" in text
            ):
                release_date = _parse_date(text)
            if release_date is None and not tag_type and text:
                if "日期" in text or "date" in text.lower():
                    release_date = _parse_date(text)

            if length_minutes is None and (
                "長度" in header or "长度" in header or "length" in header
            ):
                length_minutes = parse_length_minutes(text)
            if length_minutes is None and not tag_type and (
                "長度" in text or "长度" in text or "length" in text.lower()
            ):
                length_minutes = parse_length_minutes(text)

            for link in paragraph.select(str(self.config["tag_link"])):
                href = link.get("href")
                value = link.get_text(" ", strip=True)
                if not href or not value:
                    continue
                resolved_type = tag_type or _infer_type_from_href(str(href))
                if resolved_type is None:
                    continue
                key = (resolved_type, value)
                if key in seen_tags:
                    continue
                seen_tags.add(key)
                tags.append(
                    CrawledTag(type=resolved_type, value=value, url=urljoin(url, str(href)))
                )

        if release_date is None:
            release_date = _parse_date(heading_text)
        return release_date, length_minutes, tags


def _normalize_config(config: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULT_GENERIC_CSS_CONFIG)
    if not config:
        return merged

    flat: dict[str, Any] = {}
    for key, value in config.items():
        if key in _NESTED_KEYS and isinstance(value, dict):
            for nested_key, nested_value in value.items():
                target = _NESTED_KEYS[key].get(str(nested_key))
                if target is not None:
                    flat[target] = nested_value
        elif key in merged or key == "tag_type_map":
            flat[key] = value
    merged.update(flat)
    return merged


def _split_heading(
    heading_text: str,
    url: str,
    pattern: str,
) -> tuple[str, str]:
    fanhao = ""
    title = heading_text

    # A heading of the form "SSIS-001 Some title" is the common layout.
    loose = re.search(pattern, heading_text)
    if loose:
        fanhao = loose.group(0)
        remainder = heading_text[loose.end() :].strip(" -:：")
        if remainder:
            title = remainder
    else:
        last_segment = unquote(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1])
        if re.fullmatch(pattern, last_segment):
            fanhao = last_segment
        else:
            loose = re.search(pattern, url)
            if loose:
                fanhao = loose.group(0)
        if not title:
            title = fanhao or heading_text

    return fanhao.strip().upper(), title.strip()


_ADAPTERS: dict[str, type[BaseSiteAdapter]] = {
    "javbus": JavBusAdapter,
    "generic_css": GenericCSSAdapter,
}


def get_adapter(name: str, **kwargs: Any) -> BaseSiteAdapter:
    """Instantiate a registered adapter by name.

    ``generic_css`` accepts a ``config`` keyword; ``javbus`` accepts none.
    """
    key = (name or "javbus").strip().lower()
    adapter_cls = _ADAPTERS.get(key)
    if adapter_cls is None:
        raise ValueError(
            f"Unknown crawler adapter {name!r}; available: {', '.join(sorted(_ADAPTERS))}"
        )
    if key == "generic_css":
        return adapter_cls(config=kwargs.pop("config", None))
    return adapter_cls(**kwargs)


__all__ = [
    "DEFAULT_GENERIC_CSS_CONFIG",
    "GenericCSSAdapter",
    "get_adapter",
]
