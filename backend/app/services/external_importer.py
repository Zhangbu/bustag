"""External platform URL parsing and multi-format history import."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.crawler.base import FANHAO_PATTERN
from app.models import ExternalActivity, Item
from app.models.base import utcnow

SUPPORTED_PLATFORMS = ("missav", "pornhub", "javbus", "javdb")
ALL_PLATFORMS = (*SUPPORTED_PLATFORMS, "other")
ACTIVITY_TYPES = ("watch", "favorite", "playlist")

FANHAO_SEARCH_RE = re.compile(FANHAO_PATTERN, re.IGNORECASE)
FANHAO_TOKEN_RE = re.compile(
    rf"(?<![A-Za-z0-9])({FANHAO_PATTERN})(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_FC2_FULL_RE = re.compile(
    r"^FC2[\s_-]*(?:PPV)?[\s_-]*(\d{4,10})$", re.IGNORECASE
)
_FC2_EXTRACT_RE = re.compile(
    r"(?<![A-Za-z0-9])FC2[\s_-]*(?:PPV)?[\s_-]*(\d{4,10})(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def normalize_fanhao(value: str | None) -> str | None:
    """Normalize a fanhao string, including uncensored FC2 variants.

    ``fc2-4889513`` / ``FC2PPV-4889513`` / ``FC2_PPV_4889513`` all become
    ``FC2-PPV-4889513``. Other values are stripped and upper-cased.
    """
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    upper = text.upper()
    fc2_match = _FC2_FULL_RE.fullmatch(text)
    if fc2_match:
        return f"FC2-PPV-{fc2_match.group(1)}"
    return upper
_NON_CONTENT_SEGMENTS = frozenset(
    {
        "search",
        "login",
        "logout",
        "register",
        "signup",
        "signin",
        "account",
        "users",
        "user",
        "premium",
        "vip",
        "actresses",
        "actors",
        "genres",
        "makers",
        "series",
        "playlists",
        "playlist",
        "ranking",
        "rankings",
        "upcoming",
        "releases",
        "new",
        "videos",
        "tags",
        "my",
    }
)
_PORNHUB_TITLE_SUFFIX_RE = re.compile(
    r"\s*(?:[-|–—]\s*pornhub(?:\.com)?)\s*$", re.IGNORECASE
)
_MISSAV_TITLE_SUFFIX_RE = re.compile(
    r"\s*(?:[-|–—]\s*missav(?:\.\w+)?)\s*$", re.IGNORECASE
)

_PORNHUB_KEYWORDS: tuple[str, ...] = (
    "milf",
    "teen",
    "anal",
    "big tits",
    "big ass",
    "lesbian",
    "gay",
    "squirt",
    "creampie",
    "threesome",
    "gangbang",
    "blonde",
    "brunette",
    "redhead",
    "asian",
    "japanese",
    "chinese",
    "amateur",
    "hd",
    "4k",
    "pov",
    "bondage",
    "oral",
    "handjob",
    "blowjob",
    "titjob",
    "ebony",
    "latina",
    "massage",
    "stepmom",
    "stepsister",
    "compilation",
    "uncensored",
    "chinese-subtitle",
    "中文字幕",
    "无码",
    "無碼",
    "蕾丝",
    "制服",
    "巨乳",
    "人妻",
    "熟女",
    "口交",
    "自慰",
    "高潮",
    "内射",
    "亂倫",
    "乱伦",
    "调教",
    "按摩",
    "出轨",
    "野战",
    "丝袜",
)
_CHROME_EPOCH = datetime(1601, 1, 1)


@dataclass(slots=True)
class ParsedExternalActivity:
    """A normalized external activity before persistence."""

    url: str
    platform: str = "other"
    activity_type: str = "watch"
    external_id: str | None = None
    title: str = ""
    fanhao: str | None = None
    tags: list[str] = field(default_factory=list)
    watch_count: int = 1
    activity_at: datetime | None = None

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "platform": self.platform,
            "activity_type": self.activity_type,
            "external_id": self.external_id,
            "title": self.title,
            "fanhao": self.fanhao,
            "tags": list(self.tags),
            "watch_count": self.watch_count,
            "activity_at": self.activity_at,
        }


@dataclass
class ParseFileResult:
    activities: list[ParsedExternalActivity] = field(default_factory=list)
    skipped: int = 0
    format: str = ""


@dataclass
class ImportStats:
    imported: int = 0
    updated: int = 0
    skipped: int = 0
    matched_items: int = 0
    missing_fanhaos: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "imported": self.imported,
            "updated": self.updated,
            "skipped": self.skipped,
            "matched_items": self.matched_items,
            "missing_fanhaos": self.missing_fanhaos,
        }


def _truncate(value: str | None, length: int) -> str:
    return (value or "")[:length]


def _normalize_activity_type(value: str | None, default: str = "watch") -> str:
    normalized = str(value or "").strip().lower()
    return normalized if normalized in ACTIVITY_TYPES else default


def _normalize_platform(value: str | None) -> str | None:
    normalized = str(value or "").strip().lower()
    if not normalized:
        return None
    if normalized in ALL_PLATFORMS:
        return normalized
    if "missav" in normalized:
        return "missav"
    if "pornhub" in normalized:
        return "pornhub"
    if "javbus" in normalized:
        return "javbus"
    if "javdb" in normalized:
        return "javdb"
    return "other"


def _dedupe_tags(values: Any) -> list[str]:
    if isinstance(values, str):
        raw_values: list[Any] = re.split(r"[,;|\n]+", values)
    elif isinstance(values, (list, tuple, set)):
        raw_values = list(values)
    else:
        raw_values = []
    tags: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        tag = str(raw).strip()
        if not tag or tag in seen:
            continue
        seen.add(tag)
        tags.append(tag)
    return tags


def _extract_fanhao(*values: str | None) -> str | None:
    for value in values:
        if not value:
            continue
        candidate = unquote(value)
        fc2_match = _FC2_EXTRACT_RE.search(candidate)
        if fc2_match:
            return f"FC2-PPV-{fc2_match.group(1)}"
        match = FANHAO_SEARCH_RE.search(candidate)
        if match:
            return normalize_fanhao(match.group(0))
        match = FANHAO_TOKEN_RE.search(candidate)
        if match:
            return normalize_fanhao(match.group(1))
    return None


def _extract_fanhao_segment(path: str) -> str | None:
    decoded = unquote(path)
    for segment in decoded.split("/"):
        if not segment:
            continue
        fc2_match = _FC2_EXTRACT_RE.search(segment)
        if fc2_match:
            return f"FC2-PPV-{fc2_match.group(1)}"
        match = FANHAO_TOKEN_RE.search(segment)
        if match:
            return normalize_fanhao(match.group(1))
    fc2_match = _FC2_EXTRACT_RE.search(decoded)
    if fc2_match:
        return f"FC2-PPV-{fc2_match.group(1)}"
    match = FANHAO_SEARCH_RE.search(decoded)
    return normalize_fanhao(match.group(0)) if match else None


def _clean_title(title: str, suffix_re: re.Pattern[str]) -> str:
    return suffix_re.sub("", (title or "").strip()).strip()


def _extract_pornhub_tags(title: str, url: str) -> list[str]:
    haystack = f"{title} {unquote(url)}".lower()
    tags: list[str] = []
    seen: set[str] = set()
    for keyword in _PORNHUB_KEYWORDS:
        if keyword.lower() in haystack and keyword not in seen:
            seen.add(keyword)
            tags.append(keyword)
    return tags


def _parse_missav_url(url: str, title: str) -> ParsedExternalActivity | None:
    parsed = urlparse(url)
    path = unquote(parsed.path or "")
    segments = [segment for segment in path.split("/") if segment]
    if any(segment.lower() in _NON_CONTENT_SEGMENTS for segment in segments):
        return None

    fanhao = _extract_fanhao_segment(path)
    if fanhao is None:
        return None

    path_lower = path.lower()
    tags: list[str] = []
    if "chinese-subtitle" in path_lower or "chinese-subtitles" in path_lower:
        tags.append("chinese-subtitle")
    if "uncensored-leak" in path_lower:
        tags.append("uncensored-leak")
    if "uncensored" in path_lower and "uncensored-leak" not in tags:
        tags.append("uncensored")

    cleaned_title = _clean_title(title, _MISSAV_TITLE_SUFFIX_RE)
    return ParsedExternalActivity(
        url=url,
        platform="missav",
        activity_type="watch",
        external_id=fanhao,
        title=cleaned_title,
        fanhao=fanhao,
        tags=tags,
    )


def _parse_pornhub_url(url: str, title: str) -> ParsedExternalActivity | None:
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    viewkey = (query.get("viewkey") or [None])[0]
    path = unquote(parsed.path or "")
    path_lower = path.lower()
    segments = [segment for segment in path.split("/") if segment]

    external_id: str | None = None
    if viewkey:
        external_id = str(viewkey).strip()
    elif path_lower.startswith(("/video/", "/embed/")):
        if len(segments) >= 2:
            external_id = segments[-1].strip()
        else:
            return None
    else:
        return None

    cleaned_title = _clean_title(title, _PORNHUB_TITLE_SUFFIX_RE)
    tags = _extract_pornhub_tags(cleaned_title, url)
    fanhao = _extract_fanhao(cleaned_title, path)
    return ParsedExternalActivity(
        url=url,
        platform="pornhub",
        activity_type="watch",
        external_id=_truncate(external_id, 128) or None,
        title=cleaned_title,
        fanhao=fanhao,
        tags=tags,
    )


def _parse_supported_fanhao_url(
    platform: str, url: str, title: str
) -> ParsedExternalActivity | None:
    parsed = urlparse(url)
    path = unquote(parsed.path or "")
    segments = [segment for segment in path.split("/") if segment]
    if any(segment.lower() in _NON_CONTENT_SEGMENTS for segment in segments):
        return None
    fanhao = _extract_fanhao_segment(path)
    if fanhao is None:
        fanhao = _extract_fanhao(title)
    if fanhao is None:
        return None
    return ParsedExternalActivity(
        url=url,
        platform=platform,
        activity_type="watch",
        external_id=fanhao,
        title=title.strip(),
        fanhao=fanhao,
    )


def parse_platform_url(
    url: str,
    title: str = "",
    *,
    activity_type: str = "watch",
    only_supported_platforms: bool = True,
) -> ParsedExternalActivity | None:
    """Recognise *url* on supported platforms and extract its fanhao/viewkey.

    Returns ``None`` for listing / search / login pages and, when
    ``only_supported_platforms`` is true, for unrelated sites that carry no
    fanhao-like token. When ``only_supported_platforms`` is false unrelated
    sites are imported with ``platform="other"``.
    """
    raw_url = (url or "").strip()
    if not raw_url:
        return None
    title = (title or "").strip()
    url = raw_url

    parsed_url = urlparse(url)
    host = (parsed_url.netloc or "").lower()
    if not host and "://" not in url:
        host = urlparse(f"https://{url}").netloc.lower()

    result: ParsedExternalActivity | None = None
    if "missav" in host:
        result = _parse_missav_url(url, title)
    elif "pornhub" in host:
        result = _parse_pornhub_url(url, title)
    elif "javbus" in host:
        result = _parse_supported_fanhao_url("javbus", url, title)
    elif "javdb" in host:
        result = _parse_supported_fanhao_url("javdb", url, title)
    else:
        fanhao = _extract_fanhao(urlparse(url).path, title, url)
        if fanhao is not None:
            result = ParsedExternalActivity(
                url=url,
                platform="other",
                activity_type="watch",
                external_id=fanhao,
                title=title,
                fanhao=fanhao,
            )
        elif not only_supported_platforms:
            result = ParsedExternalActivity(
                url=url,
                platform="other",
                activity_type="watch",
                title=title,
            )
        else:
            return None

    if result is None:
        return None
    result.url = _truncate(url, 2048)
    result.title = _truncate(result.title or title, 512)
    result.activity_type = _normalize_activity_type(
        activity_type, result.activity_type
    )
    if result.fanhao:
        previous = result.fanhao
        normalized = normalize_fanhao(previous) or previous
        result.fanhao = _truncate(normalized, 64)
        if result.external_id and result.external_id.upper() == previous.upper():
            result.external_id = result.fanhao
    if result.external_id:
        result.external_id = _truncate(result.external_id, 128)
    result.tags = _dedupe_tags(result.tags)
    return result


def parse_timestamp(value: Any) -> datetime | None:
    """Convert epoch / Chrome / ISO timestamps to a naive UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if re.fullmatch(r"\d+(?:\.\d+)?", text):
            try:
                return parse_timestamp(float(text))
            except ValueError:
                return None
        normalized = text.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed
    if isinstance(value, (int, float)):
        numeric = float(value)
        if numeric <= 0:
            return None
        try:
            if numeric > 1e14:
                return _CHROME_EPOCH + timedelta(microseconds=numeric)
            if numeric > 1e13:
                return _CHROME_EPOCH + timedelta(milliseconds=numeric)
            if numeric > 1e11:
                return datetime.fromtimestamp(numeric / 1000, timezone.utc).replace(
                    tzinfo=None
                )
            return datetime.fromtimestamp(numeric, timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _clean_activity_at(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return parse_timestamp(value)
    if value is None:
        return None
    if isinstance(value, str):
        return parse_timestamp(value)
    return parse_timestamp(value)


def build_activity(
    url: str,
    title: str = "",
    *,
    platform: str | None = None,
    activity_type: str = "watch",
    watch_count: int | None = 1,
    activity_at: Any = None,
    tags: Any = None,
    external_id: str | None = None,
    fanhao: str | None = None,
    only_supported_platforms: bool = True,
) -> ParsedExternalActivity | None:
    """Parse a raw record and apply explicit metadata overrides."""
    raw_url = (url or "").strip()
    if not raw_url:
        return None
    clean_title = (title or "").strip()
    explicit_platform = _normalize_platform(platform)
    effective_type = _normalize_activity_type(activity_type)

    parsed = parse_platform_url(
        raw_url,
        clean_title,
        activity_type=effective_type,
        only_supported_platforms=only_supported_platforms,
    )
    if parsed is None:
        if (
            explicit_platform is not None
            and (explicit_platform in SUPPORTED_PLATFORMS or not only_supported_platforms)
        ):
            parsed = ParsedExternalActivity(
                url=raw_url,
                platform=explicit_platform,
                activity_type=effective_type,
                title=clean_title,
                fanhao=(fanhao or "").strip().upper() or _extract_fanhao(raw_url, clean_title),
            )
            if explicit_platform in SUPPORTED_PLATFORMS and parsed.fanhao:
                parsed.external_id = parsed.fanhao
        else:
            return None

    if explicit_platform in SUPPORTED_PLATFORMS:
        parsed.platform = explicit_platform
    parsed.activity_type = effective_type
    if clean_title and not parsed.title:
        parsed.title = clean_title
    parsed.title = _truncate(parsed.title, 512)
    if fanhao and str(fanhao).strip():
        parsed.fanhao = _truncate(
            normalize_fanhao(str(fanhao).strip()) or str(fanhao).strip().upper(), 64
        )
    if external_id and str(external_id).strip():
        parsed.external_id = _truncate(str(external_id).strip(), 128)
    parsed.watch_count = max(1, int(watch_count or 1))
    parsed.activity_at = _clean_activity_at(activity_at)
    merged_tags = _dedupe_tags([*parsed.tags, *_dedupe_tags(tags)])
    parsed.tags = merged_tags
    return parsed


def _parse_bookmarks_html(text: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(text, "html.parser")
    records: list[dict[str, Any]] = []
    for anchor in soup.find_all("a"):
        href = anchor.get("href")
        if not href:
            continue
        href = str(href).strip()
        if not href.lower().startswith(("http://", "https://")):
            continue
        title = anchor.get_text(" ", strip=True) or str(anchor.get("title") or "")
        add_date = anchor.get("add_date") or anchor.get("adddate")
        records.append(
            {
                "url": href,
                "title": title,
                "activity_type": "favorite",
                "activity_at": parse_timestamp(add_date) if add_date else None,
                "watch_count": 1,
            }
        )
    return records


def _parse_json_content(text: str) -> list[Mapping[str, Any]]:
    data = json.loads(text)
    if isinstance(data, dict):
        for key in ("items", "activities", "history", "records", "data"):
            value = data.get(key)
            if isinstance(value, list):
                data = value
                break
        else:
            data = [data]
    if not isinstance(data, list):
        raise ValueError("Unsupported JSON structure")
    return [item for item in data if isinstance(item, Mapping)]


def _parse_csv_content(text: str) -> list[Mapping[str, Any]]:
    normalized_text = text.lstrip("﻿")
    reader = csv.DictReader(io.StringIO(normalized_text))
    records: list[Mapping[str, Any]] = []
    for raw_row in reader:
        row: dict[str, Any] = {}
        for key, value in raw_row.items():
            if key is None:
                continue
            normalized_key = str(key).strip().lower().replace(" ", "_")
            row[normalized_key] = value
        if row:
            records.append(row)
    return records


def _chrome_time_to_datetime(value: Any) -> datetime | None:
    try:
        numeric = int(value)
    except (TypeError, ValueError):
        return None
    if numeric <= 0:
        return None
    try:
        return _CHROME_EPOCH + timedelta(microseconds=numeric)
    except (OverflowError, ValueError):
        return None


def _query_chrome_history_sqlite(path: Path) -> list[dict[str, Any]]:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT url, title, visit_count, last_visit_time FROM urls"
        ).fetchall()
    finally:
        connection.close()
    return [
        {
            "url": str(url or "").strip(),
            "title": str(title or "").strip(),
            "watch_count": int(visit_count or 1),
            "activity_at": _chrome_time_to_datetime(last_visit_time),
        }
        for url, title, visit_count, last_visit_time in rows
        if url
    ]


def parse_chrome_history_bytes(content: bytes) -> list[dict[str, Any]]:
    """Read a Chrome/Edge ``History`` SQLite file from bytes safely."""
    fd, temp_name = tempfile.mkstemp(prefix="bustag-history-", suffix=".db")
    os.close(fd)
    path = Path(temp_name)
    try:
        path.write_bytes(content)
        return _query_chrome_history_sqlite(path)
    finally:
        path.unlink(missing_ok=True)


def detect_external_format(content: bytes, filename: str = "") -> str:
    if content.startswith(b"SQLite format 3\x00"):
        return "sqlite"
    name = (filename or "").lower()
    if name.endswith((".html", ".htm")):
        return "html"
    if name.endswith(".json"):
        return "json"
    if name.endswith(".csv"):
        return "csv"

    prefix_bytes = content[:8192]
    stripped = prefix_bytes.lstrip(b"\xef\xbb\xbf \t\r\n")
    lowered = stripped[:2048].lower()
    if (
        lowered.startswith((b"<!doctype netscape", b"<html", b"<!doctype html", b"<dt>"))
        or b"<a " in lowered
        or b"<a href" in lowered
        or b"<dt>" in lowered
    ):
        return "html"
    if stripped[:1] in (b"[", b"{"):
        return "json"
    return "csv"


def _parse_raw_records(
    content: bytes,
    filename: str,
    file_format: str,
) -> list[Mapping[str, Any]]:
    if file_format == "sqlite":
        return parse_chrome_history_bytes(content)
    text = content.decode("utf-8-sig", errors="replace")
    if file_format == "html":
        return _parse_bookmarks_html(text)
    if file_format == "json":
        return _parse_json_content(text)
    if file_format == "csv":
        return _parse_csv_content(text)
    raise ValueError(f"Unsupported external history file format: {file_format}")


def _record_value(record: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record and record[key] not in (None, ""):
            return record[key]
    lower_map = {str(key).lower(): value for key, value in record.items()}
    for key in keys:
        value = lower_map.get(key.lower())
        if value not in (None, ""):
            return value
    return None


def parse_external_record(
    record: Mapping[str, Any],
    *,
    default_activity_type: str = "watch",
    only_supported_platforms: bool = True,
) -> ParsedExternalActivity | None:
    """Convert one JSON/CSV/bookmark/SQLite record into an activity."""
    url = str(_record_value(record, "url", "href", "link", "uri") or "").strip()
    if not url:
        return None
    title = str(_record_value(record, "title", "name", "text") or "").strip()
    platform = str(_record_value(record, "platform", "site", "source") or "").strip()
    raw_activity_type = _record_value(
        record, "activity_type", "activityType", "type"
    )
    activity_type = (
        str(raw_activity_type).strip().lower()
        if raw_activity_type not in (None, "")
        else default_activity_type
    )
    if activity_type not in ACTIVITY_TYPES:
        activity_type = default_activity_type
    raw_count = _record_value(
        record,
        "watch_count",
        "watchCount",
        "visit_count",
        "visitCount",
        "count",
        "visits",
    )
    try:
        watch_count = max(1, int(float(raw_count))) if raw_count not in (None, "") else 1
    except (TypeError, ValueError):
        watch_count = 1
    activity_at = _record_value(
        record,
        "activity_at",
        "activityAt",
        "last_visit_time",
        "lastVisitTime",
        "last_visit",
        "timestamp",
        "date",
        "added_at",
        "add_date",
    )
    raw_tags = _record_value(record, "tags", "keywords", "categories")
    if isinstance(raw_tags, str):
        stripped_tags = raw_tags.strip()
        if stripped_tags.startswith("["):
            try:
                parsed_tags = json.loads(stripped_tags)
                raw_tags = parsed_tags if isinstance(parsed_tags, list) else stripped_tags
            except (TypeError, ValueError):
                raw_tags = stripped_tags
    external_id = _record_value(
        record, "external_id", "externalId", "viewkey", "viewKey"
    )
    fanhao = _record_value(record, "fanhao", "fanhao_upper")

    return build_activity(
        url,
        title,
        platform=platform or None,
        activity_type=activity_type,
        watch_count=watch_count,
        activity_at=activity_at,
        tags=raw_tags,
        external_id=str(external_id).strip() if external_id not in (None, "") else None,
        fanhao=str(fanhao).strip() if fanhao not in (None, "") else None,
        only_supported_platforms=only_supported_platforms,
    )


def parse_external_file_detailed(
    content: bytes,
    filename: str = "",
    *,
    default_activity_type: str = "watch",
    only_supported_platforms: bool = True,
) -> ParseFileResult:
    """Detect the file format, parse records and collect skipped rows."""
    if not content or not content.strip():
        return ParseFileResult(activities=[], skipped=0, format="")
    file_format = detect_external_format(content, filename)
    raw_records = _parse_raw_records(content, filename, file_format)
    activities: list[ParsedExternalActivity] = []
    skipped = 0
    for record in raw_records:
        parsed = parse_external_record(
            record,
            default_activity_type=default_activity_type,
            only_supported_platforms=only_supported_platforms,
        )
        if parsed is None:
            skipped += 1
            continue
        activities.append(parsed)
    return ParseFileResult(
        activities=activities,
        skipped=skipped,
        format=file_format,
    )


def parse_external_file(
    content: bytes,
    filename: str = "",
    *,
    default_activity_type: str = "watch",
    only_supported_platforms: bool = True,
) -> list[ParsedExternalActivity]:
    """Parse an uploaded bookmark / JSON / CSV / Chrome History file."""
    return parse_external_file_detailed(
        content,
        filename,
        default_activity_type=default_activity_type,
        only_supported_platforms=only_supported_platforms,
    ).activities


def parse_tags_json(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(value) for value in parsed if isinstance(value, str) and value]


def normalize_external_tag(value: str | None) -> str | None:
    """Normalise an external platform label into a compact tag slug.

    Examples: ``"Chinese Subtitle"`` -> ``"chinese-subtitle"`` and
    ``"uncensored_leak"`` -> ``"uncensored-leak"``. Returns ``None`` when the
    value is empty after normalisation.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"[^0-9a-z\u4e00-\u9fff.-]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-.")
    return text or None


def _max_datetime(
    first: datetime | None, second: datetime | None
) -> datetime | None:
    if first is None:
        return second
    if second is None:
        return first
    return first if first >= second else second


def _merge_parsed_activity(
    base: ParsedExternalActivity, incoming: ParsedExternalActivity
) -> ParsedExternalActivity:
    return ParsedExternalActivity(
        url=base.url,
        platform=base.platform,
        activity_type=base.activity_type,
        external_id=incoming.external_id or base.external_id,
        title=incoming.title or base.title,
        fanhao=incoming.fanhao or base.fanhao,
        tags=_dedupe_tags([*base.tags, *incoming.tags]),
        watch_count=max(base.watch_count, incoming.watch_count),
        activity_at=_max_datetime(base.activity_at, incoming.activity_at),
    )


async def persist_activities(
    session: AsyncSession,
    activities: list[ParsedExternalActivity],
    *,
    skipped: int = 0,
) -> ImportStats:
    """Idempotently upsert parsed activities and match local items by fanhao."""
    pending: dict[tuple[str, str, str], ParsedExternalActivity] = {}
    for activity in activities:
        if not activity.url:
            continue
        platform = _normalize_platform(activity.platform) or "other"
        activity_type = _normalize_activity_type(activity.activity_type)
        normalized = ParsedExternalActivity(
            url=_truncate(activity.url, 2048),
            platform=platform,
            activity_type=activity_type,
            external_id=_truncate(activity.external_id, 128) or None,
            title=_truncate(activity.title, 512),
            fanhao=_truncate(normalize_fanhao(activity.fanhao) or activity.fanhao, 64)
            if activity.fanhao
            else None,
            tags=_dedupe_tags(activity.tags),
            watch_count=max(1, int(activity.watch_count or 1)),
            activity_at=activity.activity_at,
        )
        key = (normalized.platform, normalized.activity_type, normalized.url)
        existing_pending = pending.get(key)
        if existing_pending is None:
            pending[key] = normalized
        else:
            pending[key] = _merge_parsed_activity(existing_pending, normalized)

    if not pending:
        return ImportStats(skipped=skipped)

    urls = sorted({key[2] for key in pending})
    existing_by_key: dict[tuple[str, str, str], ExternalActivity] = {}
    for start in range(0, len(urls), 400):
        chunk = urls[start : start + 400]
        rows = (
            await session.scalars(
                select(ExternalActivity).where(ExternalActivity.url.in_(chunk))
            )
        ).all()
        for row in rows:
            existing_by_key[(row.platform, row.activity_type, row.url)] = row

    all_fanhaos: set[str] = set()
    for activity in pending.values():
        if activity.fanhao:
            all_fanhaos.add(activity.fanhao)
    for key in pending:
        existing = existing_by_key.get(key)
        if existing is not None and existing.fanhao:
            all_fanhaos.add(existing.fanhao.upper())

    matched_map: dict[str, int] = {}
    if all_fanhaos:
        item_rows = (
            await session.execute(
                select(Item.fanhao, Item.id).where(Item.fanhao.in_(sorted(all_fanhaos)))
            )
        ).all()
        matched_map = {str(fanhao).upper(): int(item_id) for fanhao, item_id in item_rows}

    stats = ImportStats(skipped=skipped)
    missing: set[str] = set()

    for key, activity in pending.items():
        existing = existing_by_key.get(key)
        if existing is None:
            matched_item_id = (
                matched_map.get(activity.fanhao) if activity.fanhao else None
            )
            row = ExternalActivity(
                platform=activity.platform,
                activity_type=activity.activity_type,
                external_id=activity.external_id,
                url=activity.url,
                title=activity.title,
                fanhao=activity.fanhao,
                matched_item_id=matched_item_id,
                tags_json=json.dumps(activity.tags, ensure_ascii=False),
                watch_count=activity.watch_count,
                activity_at=activity.activity_at,
                imported_at=utcnow(),
            )
            session.add(row)
            stats.imported += 1
            final_fanhao = row.fanhao
            final_matched = row.matched_item_id
        else:
            previous_fanhao = existing.fanhao
            existing.title = activity.title or existing.title
            existing.external_id = activity.external_id or existing.external_id
            existing.fanhao = activity.fanhao or existing.fanhao
            existing.watch_count = max(
                int(existing.watch_count or 1), activity.watch_count
            )
            existing.activity_at = _max_datetime(
                existing.activity_at, activity.activity_at
            )
            existing.tags_json = json.dumps(
                _dedupe_tags(
                    [*parse_tags_json(existing.tags_json), *activity.tags]
                ),
                ensure_ascii=False,
            )
            if existing.fanhao:
                matched_item_id = matched_map.get(existing.fanhao.upper())
                if matched_item_id is not None:
                    existing.matched_item_id = matched_item_id
                elif activity.fanhao and activity.fanhao != previous_fanhao:
                    existing.matched_item_id = None
            stats.updated += 1
            final_fanhao = existing.fanhao
            final_matched = (
                existing.matched_item_id
                if existing.matched_item_id is not None
                else matched_map.get(existing.fanhao.upper())
                if existing.fanhao
                else None
            )

        if final_matched is not None:
            stats.matched_items += 1
        elif final_fanhao:
            missing.add(final_fanhao)

    await session.commit()
    stats.missing_fanhaos = sorted(missing)
    return stats


__all__ = [
    "ACTIVITY_TYPES",
    "ALL_PLATFORMS",
    "FANHAO_SEARCH_RE",
    "ImportStats",
    "ParseFileResult",
    "ParsedExternalActivity",
    "SUPPORTED_PLATFORMS",
    "build_activity",
    "detect_external_format",
    "normalize_fanhao",
    "normalize_external_tag",
    "normalize_fanhao",
    "parse_chrome_history_bytes",
    "parse_external_file",
    "parse_external_file_detailed",
    "parse_external_record",
    "parse_platform_url",
    "parse_tags_json",
    "parse_timestamp",
    "persist_activities",
]
