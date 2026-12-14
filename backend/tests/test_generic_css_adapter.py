"""Configurable CSS adapter tests."""

from __future__ import annotations

from datetime import date

from app.crawler.base import BaseSiteAdapter
from app.crawler.generic_css import GenericCSSAdapter, get_adapter
from app.crawler.javbus import JavBusAdapter

LIST_HTML = """
<html><body>
  <div class="results">
    <article class="movie">
      <a class="detail-link" href="/codes/GEN-001"><span>GEN-001</span></a>
    </article>
    <article class="movie">
      <a class="detail-link" href="https://alt.test/codes/GEN-002"><span>GEN-002</span></a>
    </article>
    <a href="/page/2">next</a>
  </div>
</body></html>
"""

DETAIL_HTML = """
<html><body>
  <h1 class="detail-title">GEN-003 Custom title</h1>
  <img class="poster" src="https://img.test/gen003.jpg">
  <ul class="meta">
    <li><strong>Release Date:</strong> 2022-06-07</li>
    <li><strong>Length:</strong> 90 min</li>
    <li><strong>Genre:</strong> <a href="/genre/drama">Drama</a></li>
    <li><strong>Actor:</strong> <a href="/star/alice">Alice</a></li>
  </ul>
  <div class="gallery">
    <a href="https://img.test/gen003-sample.jpg"><img src="https://img.test/thumb.jpg"></a>
  </div>
  <div class="magnets">
    <div class="magnet-row">
      <a class="magnet-link" href="magnet:?xt=urn:btih:2222222222222222222222222222222222222222">Magnet</a>
      <span class="name">GEN-003 1080p 中字</span>
      <span class="size">2.5GB</span>
      <span class="date">2022-06-07</span>
    </div>
  </div>
</body></html>
"""

CONFIG = {
    "list_item": "article.movie a.detail-link",
    "list_link_attr": "href",
    "list_url_template": "p/{page}",
    "item_url_template": "codes/{fanhao}",
    "heading": "h1.detail-title",
    "cover": "img.poster",
    "info": "ul.meta li",
    "info_header": "strong",
    "tag_link": "a[href]",
    "sample": "div.gallery a[href]",
    "magnet": "a.magnet-link[href^='magnet:']",
}


def test_parse_list_page_with_custom_selectors() -> None:
    adapter = GenericCSSAdapter(CONFIG)
    urls = adapter.parse_list_page(LIST_HTML, "https://alt.test/p/1")
    assert urls == [
        "https://alt.test/codes/GEN-001",
        "https://alt.test/codes/GEN-002",
    ]


def test_parse_detail_page_with_custom_selectors() -> None:
    adapter = GenericCSSAdapter(CONFIG)
    item = adapter.parse_detail_page(DETAIL_HTML, "https://alt.test/codes/GEN-003")

    assert item.fanhao == "GEN-003"
    assert item.title == "Custom title"
    assert item.cover_img_url == "https://img.test/gen003.jpg"
    assert item.release_date == date(2022, 6, 7)
    assert item.length_minutes == 90
    assert {(tag.type, tag.value) for tag in item.tags} == {
        ("genre", "Drama"),
        ("star", "Alice"),
    }
    assert item.sample_images == ["https://img.test/gen003-sample.jpg"]
    assert len(item.magnets) == 1
    magnet = item.magnets[0]
    assert magnet.name == "GEN-003 1080p 中字"
    assert magnet.size_bytes == int(2.5 * 1024**3)
    assert magnet.is_hd is True
    assert magnet.has_subtitle is True


def test_build_urls_use_templates() -> None:
    adapter = GenericCSSAdapter(CONFIG)
    assert adapter.build_list_url("https://alt.test/", 3) == "https://alt.test/p/3"
    assert adapter.build_item_url("https://alt.test", "GEN-001") == "https://alt.test/codes/GEN-001"


def test_nested_config_form_is_accepted() -> None:
    adapter = GenericCSSAdapter(
        {
            "list": {"item": "article.movie a.detail-link"},
            "urls": {"list": "p/{page}"},
            "detail": {"heading": "h1.detail-title"},
        }
    )
    assert adapter.parse_list_page(LIST_HTML, "https://alt.test/p/1")
    item = adapter.parse_detail_page(DETAIL_HTML, "https://alt.test/codes/GEN-003")
    assert item.fanhao == "GEN-003"


def test_adapter_registry() -> None:
    assert isinstance(get_adapter("javbus"), JavBusAdapter)
    generic = get_adapter("generic_css", config=CONFIG)
    assert isinstance(generic, GenericCSSAdapter)
    assert isinstance(generic, BaseSiteAdapter)
    assert get_adapter("JAVBUS").name == "javbus"
    try:
        get_adapter("missing")
    except ValueError as exc:
        assert "Unknown crawler adapter" in str(exc)
    else:  # pragma: no cover - defensive
        raise AssertionError("unknown adapter should raise")
