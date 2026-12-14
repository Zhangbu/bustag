"""JavBus parser snapshot-style tests."""

from __future__ import annotations

from datetime import date

from app.crawler.javbus import JavBusAdapter

DETAIL_HTML = """
<html><body>
  <div class="container">
    <h3>SSIS-001 新人NO.1STYLE 三上悠亜</h3>
    <div class="row movie">
      <div class="col-md-9 screencap">
        <a class="bigImage" href="https://img.test/covers/ssis001.jpg">
          <img src="https://img.test/covers/ssis001_s.jpg">
        </a>
      </div>
      <div class="col-md-3 info">
        <p><span class="header">發售日期:</span> 2021-05-07</p>
        <p><span class="header">長度:</span> 120分鐘</p>
        <p><span class="header">導演:</span> <a href="/director/d1">監督 太郎</a></p>
        <p><span class="header">製作商:</span> <a href="/studio/s1">製作商一</a></p>
        <p><span class="header">發行商:</span> <a href="/label/l1">發行商一</a></p>
        <p><span class="header">系列:</span> <a href="/series/se1">系列一</a></p>
        <p><span class="header">類別:</span>
          <a href="/genre/g1">巨乳</a>, <a href="/genre/g2">高清</a>
        </p>
        <p><span class="header">演員:</span>
          <a href="/star/a1">三上悠亜</a>, <a href="/star/a2">共演者</a>
        </p>
      </div>
    </div>
  </div>
</body></html>
"""

LIST_HTML = """
<html><body>
  <div id="waterfall">
    <a class="movie-box" href="https://www.javbus.com/SSIS-001">
      <div class="photo-info"><span>SSIS-001 title one</span></div>
    </a>
    <a class="movie-box" href="/SSIS-001"><span>duplicate</span></a>
    <a class="movie-box" href="/T28-123"><span>T28-123 title two</span></a>
    <a class="movie-box" href="https://www.javbus.com/XYZ-456?from=list"><span>XYZ-456</span></a>
    <a href="/page/2">next page</a>
    <a href="/genre/g1">genre</a>
    <a href="/star/a1">star</a>
  </div>
</body></html>
"""


def test_parse_list_page_extracts_detail_urls_only() -> None:
    adapter = JavBusAdapter()
    urls = adapter.parse_list_page(LIST_HTML, "https://www.javbus.com/page/1")
    assert urls == [
        "https://www.javbus.com/SSIS-001",
        "https://www.javbus.com/T28-123",
        "https://www.javbus.com/XYZ-456?from=list",
    ]


def test_parse_detail_page_full_metadata() -> None:
    adapter = JavBusAdapter()
    item = adapter.parse_detail_page(DETAIL_HTML, "https://www.javbus.com/SSIS-001")

    assert item.fanhao == "SSIS-001"
    assert item.title == "新人NO.1STYLE 三上悠亜"
    assert item.series_prefix == "SSIS"
    assert item.release_date == date(2021, 5, 7)
    assert item.length_minutes == 120
    assert item.cover_img_url == "https://img.test/covers/ssis001.jpg"
    assert item.url == "https://www.javbus.com/SSIS-001"

    by_type: dict[str, list[str]] = {}
    for tag in item.tags:
        by_type.setdefault(tag.type, []).append(tag.value)
        assert tag.url is None or tag.url.startswith("https://www.javbus.com/")

    assert by_type["genre"] == ["巨乳", "高清"]
    assert by_type["star"] == ["三上悠亜", "共演者"]
    assert by_type["director"] == ["監督 太郎"]
    assert by_type["maker"] == ["製作商一"]
    assert by_type["publisher"] == ["發行商一"]
    assert by_type["series"] == ["系列一"]

    assert item.meta["cover_img_url"] == item.cover_img_url
    assert item.meta["length"] == 120


def test_parse_detail_page_falls_back_to_url_and_href_types() -> None:
    html = """
    <html><body><div class="container">
      <h3>An unusual heading without code</h3>
      <div class="info">
        <p><span class="header">Release Date:</span> 2020/02/03</p>
        <p><span class="header">Length:</span> 95 min</p>
        <p><a href="/genre/g9">Drama</a> <a href="/star/s9">Alice</a></p>
      </div>
    </div></body></html>
    """
    adapter = JavBusAdapter()
    item = adapter.parse_detail_page(html, "https://www.javbus.com/ABC-789")

    assert item.fanhao == "ABC-789"
    assert item.release_date == date(2020, 2, 3)
    assert item.length_minutes == 95
    assert {(tag.type, tag.value) for tag in item.tags} == {
        ("genre", "Drama"),
        ("star", "Alice"),
    }


def test_parse_detail_page_magnets_and_sample_images() -> None:
    html = """
    <html><body><div class="container">
      <h3>SSIS-002 Sample rich</h3>
      <div id="sample-waterfall">
        <a class="sample-box" href="https://img.test/samples/a.jpg">
          <img src="https://img.test/samples/a-thumb.jpg">
        </a>
        <a class="sample-box" href="/samples/b.jpg"><img src="/samples/b-thumb.jpg"></a>
        <a class="sample-box" href="https://img.test/samples/a.jpg">duplicate</a>
      </div>
      <table id="magnet-table">
        <tr>
          <td><a href="magnet:?xt=urn:btih:ABCDEF0123456789ABCDEF0123456789ABCDEF01">磁力鏈接</a></td>
          <td><span class="magnet-name">SSIS-002 高清中字</span></td>
          <td>5.25GB</td>
          <td><span class="btn">高清</span><span class="btn">中字</span></td>
          <td>2021-05-07</td>
        </tr>
        <tr>
          <td><a href="magnet:?xt=urn:btih:1111111111111111111111111111111111111111">磁力鏈接</a></td>
          <td><span class="magnet-name">SSIS-002 普通版</span></td>
          <td>800MB</td>
          <td>2021-05-08</td>
        </tr>
      </table>
    </div></body></html>
    """
    adapter = JavBusAdapter()
    item = adapter.parse_detail_page(html, "https://www.javbus.com/SSIS-002")

    assert item.sample_images == [
        "https://img.test/samples/a.jpg",
        "https://www.javbus.com/samples/b.jpg",
    ]
    assert len(item.magnets) == 2

    hd = item.magnets[0]
    assert hd.magnet_uri.startswith("magnet:?xt=urn:btih:ABCDEF")
    assert hd.info_hash == "abcdef0123456789abcdef0123456789abcdef01"
    assert hd.name == "SSIS-002 高清中字"
    assert hd.size_text == "5.25GB"
    assert hd.size_bytes == int(5.25 * 1024**3)
    assert hd.is_hd is True
    assert hd.has_subtitle is True
    assert hd.release_date == date(2021, 5, 7)

    plain = item.magnets[1]
    assert plain.info_hash == "1" * 40
    assert plain.size_text == "800MB"
    assert plain.size_bytes == 800 * 1024**2
    assert plain.is_hd is False
    assert plain.has_subtitle is False
    assert plain.release_date == date(2021, 5, 8)

    assert item.meta["magnets"] == 2
    assert item.meta["sample_images"] == 2


def test_build_urls() -> None:
    adapter = JavBusAdapter()
    assert adapter.build_list_url("https://www.javbus.com/", 3) == "https://www.javbus.com/page/3"
    assert adapter.build_item_url("https://www.javbus.com", "SSIS-001") == "https://www.javbus.com/SSIS-001"
