"""Crawler abstractions: site adapters and parsed data structures."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import quote, urljoin

FANHAO_PATTERN = r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*-\d{2,6}"


@dataclass(slots=True)
class CrawledTag:
    type: str
    value: str
    url: str | None = None


@dataclass(slots=True)
class CrawledMagnet:
    """A magnet link parsed from a detail page."""

    magnet_uri: str
    name: str
    info_hash: str | None = None
    size_text: str | None = None
    size_bytes: int | None = None
    is_hd: bool = False
    has_subtitle: bool = False
    release_date: date | None = None


@dataclass(slots=True)
class CrawledItem:
    fanhao: str
    title: str
    url: str
    cover_img_url: str | None = None
    release_date: date | None = None
    length_minutes: int | None = None
    series_prefix: str | None = None
    tags: list[CrawledTag] = field(default_factory=list)
    magnets: list[CrawledMagnet] = field(default_factory=list)
    sample_images: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


class BaseSiteAdapter(ABC):
    """Interface implemented by each supported adult-site layout."""

    name: str = "base"

    def build_list_url(self, root_url: str, page: int) -> str:
        """Build the URL of a listing page."""
        return urljoin(root_url.rstrip("/") + "/", f"page/{page}")

    def build_item_url(self, root_url: str, fanhao: str) -> str:
        """Build the detail URL for a fanhao."""
        return urljoin(root_url.rstrip("/") + "/", quote(fanhao))

    @abstractmethod
    def parse_list_page(self, html: str, base_url: str) -> list[str]:
        """Extract absolute detail-page URLs from a listing page."""

    @abstractmethod
    def parse_detail_page(self, html: str, url: str) -> CrawledItem:
        """Parse a detail page into a :class:`CrawledItem`."""


__all__ = [
    "BaseSiteAdapter",
    "CrawledItem",
    "CrawledMagnet",
    "CrawledTag",
    "FANHAO_PATTERN",
]
