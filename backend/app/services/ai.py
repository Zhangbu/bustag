"""AI taste reports, natural-language search parsing and LLM helpers.

All LLM calls target an OpenAI-compatible ``/chat/completions`` endpoint. Every
feature degrades gracefully to deterministic local logic whenever the model is
not configured or a request fails, so the application never depends on an
external service being reachable.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import (
    AIReport,
    Collection,
    CollectionItem,
    ExternalActivity,
    Item,
    ItemNote,
    ItemRate,
    ItemTag,
    RateType,
    RateValue,
    Subscription,
    Tag,
)
from app.models.base import utcnow
from app.services.external_importer import parse_tags_json
from app.services.settings import as_float

logger = get_logger("services.ai")

PROVIDER_LLM = "llm"
PROVIDER_LOCAL = "local_fallback"
DEFAULT_TIMEOUT = 45.0
REPORT_TYPES = ("taste_profile",)
RATE_STATUS_VALUES = {"unrated", "liked", "disliked", "rated", "recommended"}

_FILTER_KEYS = (
    "q",
    "tag_type",
    "tag_value",
    "date_from",
    "date_to",
    "min_length",
    "max_length",
    "min_score",
    "rate_status",
)

_TAG_TYPE_ALIASES = {
    "演员": "star",
    "女优": "star",
    "star": "star",
    "actress": "star",
    "题材": "genre",
    "类型": "genre",
    "标签": "genre",
    "genre": "genre",
    "tag": "genre",
    "厂商": "maker",
    "片商": "maker",
    "制片": "maker",
    "maker": "maker",
    "studio": "maker",
    "导演": "director",
    "director": "director",
    "发行商": "publisher",
    "publisher": "publisher",
    "系列": "series",
    "series": "series",
}


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _configured(settings: Mapping[str, str]) -> bool:
    return bool((settings.get("ai.api_base") or "").strip()) and bool(
        (settings.get("ai.model") or "").strip()
    )


def chat_completions_url(api_base: str) -> str:
    """Build the OpenAI-compatible chat completions URL from a base URL."""
    base = (api_base or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


async def call_chat_completion(
    settings: Mapping[str, str],
    messages: list[dict[str, str]],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    response_format: dict[str, Any] | None = None,
    temperature: float = 0.6,
    max_tokens: int | None = None,
) -> tuple[str, str]:
    """Call an OpenAI-compatible chat completion endpoint.

    Returns ``(content, model_name)`` and raises on transport/HTTP errors.
    """
    api_base = (settings.get("ai.api_base") or "").strip()
    model = (settings.get("ai.model") or "").strip()
    api_key = (settings.get("ai.api_key") or "").strip()
    if not api_base or not model:
        raise ValueError("ai.api_base and ai.model must be configured")

    timeout = as_float(settings.get("ai.timeout_seconds"), DEFAULT_TIMEOUT)
    if timeout <= 0:
        timeout = DEFAULT_TIMEOUT

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if response_format is not None:
        payload["response_format"] = response_format
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
        response = await client.post(
            chat_completions_url(api_base),
            json=payload,
            headers=headers,
        )
        response.raise_for_status()
        data = response.json()

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Unexpected chat completion response format") from exc
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Empty chat completion content")
    response_model = str(data.get("model") or model)
    return content.strip(), response_model


# ---------------------------------------------------------------------------
# Taste profile aggregation
# ---------------------------------------------------------------------------


async def _top_liked_tags(
    session: AsyncSession,
    limit: int = 10,
) -> dict[str, list[dict[str, Any]]]:
    rows = (
        await session.execute(
            select(
                Tag.type_.label("tag_type"),
                Tag.value.label("value"),
                func.count(ItemTag.id).label("count"),
            )
            .join(ItemTag, ItemTag.tag_id == Tag.id)
            .join(ItemRate, ItemRate.item_id == ItemTag.item_id)
            .where(
                ItemRate.rate_type == int(RateType.USER_RATE),
                ItemRate.rate_value == int(RateValue.LIKE),
            )
            .group_by(Tag.type_, Tag.value)
            .order_by(func.count(ItemTag.id).desc(), Tag.value.asc())
        )
    ).all()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        bucket = grouped.setdefault(row.tag_type, [])
        if len(bucket) < limit:
            bucket.append({"value": row.value, "count": int(row.count)})
    return grouped


async def _top_liked_series(
    session: AsyncSession,
    limit: int = 10,
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(
                Item.series_prefix.label("value"),
                func.count(Item.id).label("count"),
            )
            .join(ItemRate, ItemRate.item_id == Item.id)
            .where(
                ItemRate.rate_type == int(RateType.USER_RATE),
                ItemRate.rate_value == int(RateValue.LIKE),
                Item.series_prefix.is_not(None),
                Item.series_prefix != "",
            )
            .group_by(Item.series_prefix)
            .order_by(func.count(Item.id).desc(), Item.series_prefix.asc())
            .limit(limit)
        )
    ).all()
    return [{"value": row.value, "count": int(row.count)} for row in rows]


async def _collect_external_summary(session: AsyncSession) -> dict[str, Any]:
    rows = list((await session.scalars(select(ExternalActivity))).all())
    platforms: dict[str, dict[str, int]] = {}
    keywords: dict[str, int] = {}
    series: dict[str, int] = {}
    hourly = [0] * 24
    total_watches = 0
    total_favorites = 0
    matched = 0
    missing: set[str] = set()

    for row in rows:
        watch_count = max(1, int(row.watch_count or 1))
        weight = watch_count if row.activity_type == "watch" else 1
        entry = platforms.setdefault(
            row.platform, {"total": 0, "watches": 0, "favorites": 0}
        )
        entry["total"] += 1
        if row.activity_type == "watch":
            total_watches += watch_count
            entry["watches"] += watch_count
        elif row.activity_type == "favorite":
            total_favorites += 1
            entry["favorites"] += 1
        if row.matched_item_id is not None:
            matched += 1
        elif row.fanhao:
            missing.add(row.fanhao.strip().upper())
        if row.activity_at is not None:
            hourly[row.activity_at.hour] += weight
        for tag in parse_tags_json(row.tags_json):
            keyword = tag.strip()
            if keyword:
                keywords[keyword] = keywords.get(keyword, 0) + 1
        if row.fanhao:
            prefix = row.fanhao.split("-", 1)[0].strip().upper()
            if prefix:
                series[prefix] = series.get(prefix, 0) + weight

    return {
        "total_activities": len(rows),
        "total_watches": total_watches,
        "total_favorites": total_favorites,
        "matched_count": matched,
        "missing_fanhao_count": len(missing),
        "by_platform": [
            {"platform": platform, **values}
            for platform, values in sorted(
                platforms.items(), key=lambda item: (-item[1]["total"], item[0])
            )
        ],
        "top_keywords": [
            {"keyword": keyword, "count": count}
            for keyword, count in sorted(
                keywords.items(), key=lambda item: (-item[1], item[0])
            )[:15]
        ],
        "top_series": [
            {"series_prefix": prefix, "count": count}
            for prefix, count in sorted(
                series.items(), key=lambda item: (-item[1], item[0])
            )[:10]
        ],
        "hourly_distribution": hourly,
    }


async def collect_taste_context(session: AsyncSession) -> dict[str, Any]:
    """Aggregate on-site ratings, collections, subscriptions and external data."""
    total_items = int(await session.scalar(select(func.count(Item.id))) or 0)

    rate_rows = (
        await session.execute(
            select(
                ItemRate.rate_type,
                ItemRate.rate_value,
                ItemRate.strength,
                func.count(ItemRate.id),
            ).group_by(ItemRate.rate_type, ItemRate.rate_value, ItemRate.strength)
        )
    ).all()
    rated_items = liked = disliked = strong_likes = strong_dislikes = 0
    for rate_type, rate_value, strength, count in rate_rows:
        count = int(count)
        if rate_type != int(RateType.USER_RATE):
            continue
        rated_items += count
        if rate_value == int(RateValue.LIKE):
            liked += count
            if int(strength or 1) >= 2:
                strong_likes += count
        else:
            disliked += count
            if int(strength or 1) >= 2:
                strong_dislikes += count

    masterpiece_rows = (
        await session.execute(
            select(Item.fanhao, Item.title, Item.series_prefix, ItemRate.strength)
            .join(ItemRate, ItemRate.item_id == Item.id)
            .where(
                ItemRate.rate_type == int(RateType.USER_RATE),
                ItemRate.rate_value == int(RateValue.LIKE),
                ItemRate.strength >= 2,
            )
            .order_by(ItemRate.rated_at.desc(), Item.id.desc())
            .limit(12)
        )
    ).all()
    masterpieces = [
        {
            "fanhao": row.fanhao,
            "title": row.title,
            "series_prefix": row.series_prefix,
            "strength": int(row.strength or 2),
        }
        for row in masterpiece_rows
    ]

    top_tags = await _top_liked_tags(session, limit=10)
    top_series = await _top_liked_series(session, limit=10)

    collection_rows = (
        await session.execute(
            select(Collection, func.count(CollectionItem.id))
            .outerjoin(
                CollectionItem, CollectionItem.collection_id == Collection.id
            )
            .group_by(Collection.id)
            .order_by(Collection.is_system.desc(), Collection.id.asc())
        )
    ).all()
    collections = [
        {
            "name": collection.name,
            "description": collection.description,
            "is_system": bool(collection.is_system),
            "item_count": int(count or 0),
        }
        for collection, count in collection_rows
    ]

    subscriptions = [
        {
            "target_type": sub.target_type,
            "target_value": sub.target_value,
            "enabled": bool(sub.enabled),
            "notify": bool(sub.notify),
        }
        for sub in (
            await session.scalars(
                select(Subscription).order_by(Subscription.id.asc())
            )
        ).all()
    ]

    note_rows = list((await session.scalars(select(ItemNote))).all())
    custom_tag_counts: dict[str, int] = {}
    for note in note_rows:
        for tag in parse_tags_json(note.custom_tags_json):
            value = tag.strip()
            if value:
                custom_tag_counts[value] = custom_tag_counts.get(value, 0) + 1
    top_custom_tags = [
        {"value": value, "count": count}
        for value, count in sorted(
            custom_tag_counts.items(), key=lambda item: (-item[1], item[0])
        )[:10]
    ]

    external = await _collect_external_summary(session)

    return {
        "generated_at": utcnow().isoformat(),
        "library": {
            "total_items": total_items,
            "rated_items": rated_items,
            "liked": liked,
            "disliked": disliked,
            "strong_likes": strong_likes,
            "strong_dislikes": strong_dislikes,
        },
        "top_stars": top_tags.get("star", []),
        "top_genres": top_tags.get("genre", []),
        "top_makers": top_tags.get("maker", []),
        "top_directors": top_tags.get("director", []),
        "top_series": top_series,
        "masterpieces": masterpieces,
        "collections": collections,
        "subscriptions": subscriptions,
        "notes": {
            "items_with_notes": len(note_rows),
            "top_custom_tags": top_custom_tags,
        },
        "external": external,
    }


def _format_top(
    entries: list[dict[str, Any]], key: str = "value", limit: int = 8
) -> str:
    if not entries:
        return "暂无数据"
    return "、".join(
        f"{entry.get(key)}（{entry.get('count', 0)}）" for entry in entries[:limit]
    )


def build_local_taste_markdown(context: dict[str, Any]) -> str:
    """Create a deterministic structured Markdown report without an LLM."""
    library = context.get("library", {})
    external = context.get("external", {})
    lines: list[str] = [
        "# 我的口味画像报告",
        "",
        f"> 生成时间：{context.get('generated_at', '')} · 本地统计降级模式",
        "",
        "## 总览",
        "",
        f"- 作品库总数：{library.get('total_items', 0)} 部",
        f"- 已打标作品：{library.get('rated_items', 0)} 部（喜欢 {library.get('liked', 0)} / 不喜欢 {library.get('disliked', 0)}）",
        f"- 神作/强推：{library.get('strong_likes', 0)} 部；强烈排斥：{library.get('strong_dislikes', 0)} 部",
        "",
        "## 站内偏好 Top",
        "",
        f"- 演员：{_format_top(context.get('top_stars', []))}",
        f"- 题材：{_format_top(context.get('top_genres', []))}",
        f"- 厂商：{_format_top(context.get('top_makers', []))}",
        f"- 系列：{_format_top(context.get('top_series', []))}",
        "",
    ]

    masterpieces = context.get("masterpieces", [])
    lines.append("## 神作 / 强推清单")
    lines.append("")
    if masterpieces:
        for entry in masterpieces[:10]:
            lines.append(
                f"- **{entry.get('fanhao')}** · {entry.get('title')}（力量值 {entry.get('strength', 2)}）"
            )
    else:
        lines.append("暂无 strength=2 的神作标记。")
    lines.append("")

    collections = context.get("collections", [])
    lines.append("## 收藏夹")
    lines.append("")
    if collections:
        for entry in collections:
            system = "（系统）" if entry.get("is_system") else ""
            lines.append(
                f"- {entry.get('name')}{system}：{entry.get('item_count', 0)} 部"
            )
    else:
        lines.append("暂无收藏夹数据。")
    lines.append("")

    subscriptions = context.get("subscriptions", [])
    lines.append("## 关注订阅")
    lines.append("")
    if subscriptions:
        for entry in subscriptions:
            status = "启用" if entry.get("enabled") else "停用"
            lines.append(
                f"- {entry.get('target_type')} · {entry.get('target_value')}（{status}）"
            )
    else:
        lines.append("暂无订阅关注。")
    lines.append("")

    lines.append("## 跨平台观看与收藏")
    lines.append("")
    lines.append(
        f"- 外部记录总数：{external.get('total_activities', 0)} 条；"
        f"观看 {external.get('total_watches', 0)} 次；收藏 {external.get('total_favorites', 0)} 条"
    )
    lines.append(
        f"- 已匹配站内作品：{external.get('matched_count', 0)} 条；"
        f"缺失番号：{external.get('missing_fanhao_count', 0)} 个"
    )
    platforms = external.get("by_platform", [])
    if platforms:
        platform_text = "、".join(
            f"{entry.get('platform')}（{entry.get('total', 0)}）"
            for entry in platforms
        )
        lines.append(f"- 平台分布：{platform_text}")
    keywords = external.get("top_keywords", [])
    if keywords:
        lines.append(
            "- 高频关键词："
            + "、".join(
                f"{entry.get('keyword')}（{entry.get('count', 0)}）"
                for entry in keywords[:10]
            )
        )
    external_series = external.get("top_series", [])
    if external_series:
        lines.append(
            "- 外部高频系列："
            + "、".join(
                f"{entry.get('series_prefix')}（{entry.get('count', 0)}）"
                for entry in external_series[:8]
            )
        )
    lines.append("")

    notes = context.get("notes", {})
    lines.append("## 私有备注与标签")
    lines.append("")
    lines.append(f"- 已记录私有备注的作品：{notes.get('items_with_notes', 0)} 部")
    custom_tags = notes.get("top_custom_tags", [])
    if custom_tags:
        lines.append(f"- 常用私有标签：{_format_top(custom_tags)}")
    lines.append("")
    lines.append("## 洞察建议")
    lines.append("")
    top_genres = context.get("top_genres", [])
    if top_genres:
        lines.append(
            f"- 你明显偏好「{top_genres[0].get('value')}」类题材，可围绕同题材扩展探索。"
        )
    if context.get("top_stars"):
        lines.append(
            f"- 「{context['top_stars'][0].get('value')}」是你的高频偏好演员，建议保持关注订阅。"
        )
    if external.get("total_activities", 0) > 0:
        lines.append(
            "- 跨平台历史已纳入分析；可将外部收藏批量转化为站内喜欢评分以提升推荐效果。"
        )
    if not top_genres and not context.get("top_stars"):
        lines.append("- 继续完成站内打标，报告将随数据积累而更加精准。")
    return "\n".join(lines).strip() + "\n"


REPORT_SYSTEM_PROMPT = (
    "你是一个专业的个人内容偏好分析师。请基于给定的结构化观影与收藏数据，"
    "用中文撰写一份深度、条理清晰的 Markdown 口味画像报告。报告需包含："
    "总体画像、核心偏好（演员/题材/厂商/系列）、神作与强推、跨平台观看与收藏洞察、"
    "潜在盲区与探索建议。只输出 Markdown，不要输出代码块围栏。"
)


async def generate_taste_report(
    session: AsyncSession,
    settings: Mapping[str, str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    force_local: bool = False,
) -> AIReport:
    """Generate and persist a taste profile report (LLM or local fallback)."""
    context = await collect_taste_context(session)
    title = f"口味画像报告 · {utcnow().strftime('%Y-%m-%d %H:%M')}"

    content: str | None = None
    provider = PROVIDER_LOCAL
    model_name: str | None = None

    if not force_local and _configured(settings):
        model = (settings.get("ai.model") or "").strip()
        context_text = json.dumps(
            context, ensure_ascii=False, default=_json_default
        )
        if len(context_text) > 12000:
            context_text = context_text[:12000] + "…"
        messages = [
            {"role": "system", "content": REPORT_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"以下是我的结构化妆容数据，请生成口味画像报告：\n{context_text}",
            },
        ]
        try:
            generated, response_model = await call_chat_completion(
                settings,
                messages,
                transport=transport,
                temperature=0.7,
            )
            if generated.strip():
                content = generated.strip()
                provider = PROVIDER_LLM
                model_name = response_model or model
        except Exception as exc:  # noqa: BLE001 - graceful local fallback
            logger.warning("AI taste report failed; using local fallback: %s", exc)

    if content is None:
        content = build_local_taste_markdown(context)
        provider = PROVIDER_LOCAL
        model_name = None

    report = AIReport(
        report_type="taste_profile",
        provider=provider,
        model_name=model_name,
        title=title,
        content_markdown=content,
        context_summary_json=json.dumps(
            context, ensure_ascii=False, default=_json_default
        ),
        created_at=utcnow(),
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)
    return report


# ---------------------------------------------------------------------------
# Natural-language search
# ---------------------------------------------------------------------------


def _clean_query_remainder(text: str) -> str:
    cleaned = re.sub(r"[，,。.、;；!！?？:：\"'“”‘’()（）\[\]【】]+", " ", text)
    stop_phrases = (
        "请帮我找",
        "帮我找",
        "找一些",
        "有哪些推荐",
        "有哪些",
        "有什么",
        "高分推荐",
        "高评分",
        "高分",
        "好评",
        "推荐",
        "神作",
        "作品",
        "影片",
        "视频",
        "电影",
        "想看的",
        "想看",
        "片长",
        "时长",
        "分钟",
        "以上",
        "以下",
        "之后",
        "以后",
        "之前",
        "以前",
        "recommended",
        "recommendations",
        "recommendation",
        "movies",
        "movie",
        "videos",
        "video",
        "with",
        "and",
    )
    for phrase in stop_phrases:
        cleaned = re.sub(re.escape(phrase), " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" 的之")
    return cleaned


def parse_nl_query_rules(query: str) -> dict[str, Any]:
    """Deterministically parse Chinese/English natural-language filters."""
    filters: dict[str, Any] = dict.fromkeys(_FILTER_KEYS)
    text = (query or "").strip()
    if not text:
        return filters

    def consume(pattern: str, handler: Any, flags: int = re.IGNORECASE) -> None:
        nonlocal text
        match = re.search(pattern, text, flags)
        if not match:
            return
        handler(match)
        start, end = match.span()
        text = f"{text[:start]} {text[end:]}"

    # ---- explicit date range (yyyy-mm-dd ~ yyyy-mm-dd)
    def handle_date_range(match: re.Match[str]) -> None:
        try:
            filters["date_from"] = date(
                int(match.group(1)), int(match.group(2)), int(match.group(3))
            ).isoformat()
            filters["date_to"] = date(
                int(match.group(4)), int(match.group(5)), int(match.group(6))
            ).isoformat()
        except ValueError:
            pass

    consume(
        r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\s*(?:到|至|~|–|to)\s*(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})",
        handle_date_range,
    )

    # ---- year range: 2020-2024 / 2020年到2024年 / between 2020 and 2024
    def handle_year_range(match: re.Match[str]) -> None:
        filters["date_from"] = date(int(match.group(1)), 1, 1).isoformat()
        filters["date_to"] = date(int(match.group(2)), 12, 31).isoformat()

    consume(
        r"(?:between\s+)?(20\d{2})\s*年?\s*(?:到|至|~|–|-|to)\s*(20\d{2})\s*年?",
        handle_year_range,
    )

    # ---- year with modifier
    def handle_year_from(match: re.Match[str]) -> None:
        year = int(match.groupdict().get("y1") or match.groupdict().get("y2"))
        filters["date_from"] = date(year, 1, 1).isoformat()

    def handle_year_to(match: re.Match[str]) -> None:
        year = int(match.groupdict().get("y1") or match.groupdict().get("y2"))
        filters["date_to"] = date(year, 12, 31).isoformat()

    consume(
        r"(?P<y1>20\d{2})\s*年?\s*(?:之后|以后|起|以来|开始|及以后|后)",
        handle_year_from,
    )
    consume(
        r"(?:after|since|from)\s+(?P<y2>20\d{2})",
        handle_year_from,
    )
    consume(
        r"(?P<y1>20\d{2})\s*年?\s*(?:之前|以前|前|及以前)",
        handle_year_to,
    )
    consume(
        r"(?:before|until)\s+(?P<y2>20\d{2})",
        handle_year_to,
    )

    # ---- single year / full date
    def handle_full_date(match: re.Match[str]) -> None:
        try:
            value = date(
                int(match.group(1)), int(match.group(2)), int(match.group(3))
            ).isoformat()
        except ValueError:
            return
        filters["date_from"] = value

    consume(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", handle_full_date)

    def handle_year(match: re.Match[str]) -> None:
        year = int(match.group(1))
        filters["date_from"] = date(year, 1, 1).isoformat()
        filters["date_to"] = date(year, 12, 31).isoformat()

    consume(r"(20\d{2})\s*年(?![\d])", handle_year)

    # ---- length limits
    def min_length_match(match: re.Match[str]) -> None:
        filters["min_length"] = int(match.group(1))

    def max_length_match(match: re.Match[str]) -> None:
        filters["max_length"] = int(match.group(1))

    consume(
        r"(?:片长|时长|长度|分钟数)?\s*(?:至少|不少于|超过|大于|高于|>=|≥|over|longer than|more than|at least)\s*(\d{2,3})\s*(?:分钟|min(?:ute)?s?)?",
        min_length_match,
    )
    consume(
        r"(\d{2,3})\s*(?:分钟|min(?:ute)?s?)\s*(?:以上|及以上|或以上|起|\+)",
        min_length_match,
    )
    consume(
        r"(?:不超过|最多|少于|小于|低于|<=|≤|under|less than|shorter than|at most)\s*(\d{2,3})\s*(?:分钟|min(?:ute)?s?)?",
        max_length_match,
    )
    consume(
        r"(\d{2,3})\s*(?:分钟|min(?:ute)?s?)\s*(?:以下|以内|及以下)",
        max_length_match,
    )

    # ---- score thresholds
    def score_from_value(raw: str) -> float:
        value = float(raw)
        if value > 10.0:
            value = value / 100.0
        elif value > 1.0:
            value = value / 10.0
        return round(min(1.0, max(0.0, value)), 4)

    def handle_percent(match: re.Match[str]) -> None:
        filters["min_score"] = score_from_value(match.group(1))

    def handle_score(match: re.Match[str]) -> None:
        filters["min_score"] = score_from_value(match.group(1))

    consume(r"(\d{1,3})\s*%\s*(?:以上|及以上)?", handle_percent)
    consume(
        r"(?:评分|分数|得分|匹配度|推荐度|score)\s*(?:在|>=|≥|大于|高于|超过|above|over|at least)?\s*(\d+(?:\.\d+)?)\s*分?\s*(?:以上|及以上)?",
        handle_score,
    )
    consume(
        r"(\d+(?:\.\d+)?)\s*分\s*(?:以上|及以上)",
        handle_score,
    )

    # ---- rating status
    lower = text.lower()
    rate_status: str | None = None
    status_words: list[str] = []
    if re.search(r"未评分|未打标|没有评分|unrated", lower):
        rate_status = "unrated"
        status_words.extend(["未评分", "未打标", "没有评分", "unrated"])
    elif re.search(r"不喜欢|讨厌|disliked|dislike", lower):
        rate_status = "disliked"
        status_words.extend(["不喜欢", "讨厌", "disliked", "dislike"])
    elif re.search(r"已喜欢|喜欢|liked|\blike\b", lower):
        rate_status = "liked"
        status_words.extend(["已喜欢", "喜欢", "liked", "like"])
    elif re.search(r"推荐|recommended|recommend", lower):
        rate_status = "recommended"
        status_words.extend(["系统推荐", "推荐", "recommended", "recommend"])
    elif re.search(r"已评分|已打标|\brated\b", lower):
        rate_status = "rated"
        status_words.extend(["已评分", "已打标", "rated"])
    if rate_status is not None:
        filters["rate_status"] = rate_status
        for word in status_words:
            text = re.sub(re.escape(word), " ", text, flags=re.IGNORECASE)

    # "high score" keyword default when no explicit numeric threshold.
    if filters["min_score"] is None and re.search(
        r"高分|高评分|好评|高评价|highly\s+rated|high\s+score",
        text,
        flags=re.IGNORECASE,
    ):
        filters["min_score"] = 0.8
        text = re.sub(
            r"高分推荐|高评分|高分|好评|高评价|highly\s+rated|high\s+score",
            " ",
            text,
            flags=re.IGNORECASE,
        )

    # ---- explicit tag filter: 演员:xxx / 系列 SSIS / genre=xxx
    tag_match = re.search(
        r"(演员|女优|题材|类型|标签|厂商|片商|制片|导演|发行商|系列|actress|star|genre|tag|maker|studio|director|publisher|series)"
        r"\s*[:：=]?\s*([A-Za-z0-9一-鿿][\w一-鿿.\-]{0,63})",
        text,
        flags=re.IGNORECASE,
    )
    if tag_match:
        alias = tag_match.group(1).lower()
        tag_type = _TAG_TYPE_ALIASES.get(alias) or _TAG_TYPE_ALIASES.get(
            tag_match.group(1)
        )
        value = tag_match.group(2).strip()
        # Trim trailing generic words accidentally captured.
        value = re.sub(
            r"(?:高分|推荐|神作|作品|影片|以上|以下|之后|以前|的)+$", "", value
        )
        if tag_type and value:
            filters["tag_type"] = tag_type
            filters["tag_value"] = value
        start, end = tag_match.span()
        text = f"{text[:start]} {text[end:]}"

    # ---- remaining text as keyword query
    remainder = _clean_query_remainder(text)
    if remainder:
        # Keep only plausible content tokens; strip standalone numbers.
        tokens = [token for token in remainder.split() if token]
        joined = " ".join(tokens).strip()
        if joined and not joined.isdigit():
            filters["q"] = joined[:200]
    return filters


def _normalize_filters(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Coerce LLM-provided filter JSON into the canonical field set."""
    if isinstance(raw.get("filters"), Mapping):
        raw = raw["filters"]  # type: ignore[assignment]
    filters: dict[str, Any] = dict.fromkeys(_FILTER_KEYS)

    q = raw.get("q")
    if isinstance(q, str) and q.strip():
        filters["q"] = q.strip()[:200]

    tag_type = raw.get("tag_type")
    if isinstance(tag_type, str) and tag_type.strip():
        normalized = _TAG_TYPE_ALIASES.get(tag_type.strip().lower())
        if normalized:
            filters["tag_type"] = normalized
    tag_value = raw.get("tag_value")
    if isinstance(tag_value, str) and tag_value.strip():
        filters["tag_value"] = tag_value.strip()[:255]
    if filters["tag_value"] and not filters["tag_type"]:
        filters["tag_type"] = None

    for date_key in ("date_from", "date_to"):
        value = raw.get(date_key)
        if isinstance(value, str) and value.strip():
            try:
                filters[date_key] = date.fromisoformat(value.strip()[:10]).isoformat()
            except ValueError:
                pass
        elif isinstance(value, date):
            filters[date_key] = value.isoformat()

    for int_key in ("min_length", "max_length"):
        value = raw.get(int_key)
        if value is not None and value != "":
            try:
                parsed = int(float(value))
            except (TypeError, ValueError):
                continue
            if parsed > 0:
                filters[int_key] = parsed

    min_score = raw.get("min_score")
    if min_score is not None and min_score != "":
        try:
            score = float(min_score)
        except (TypeError, ValueError):
            score = None
        if score is not None:
            if score > 10.0:
                score = score / 100.0
            elif score > 1.0:
                score = score / 10.0
            filters["min_score"] = round(min(1.0, max(0.0, score)), 4)

    rate_status = raw.get("rate_status")
    if isinstance(rate_status, str) and rate_status.strip().lower() in RATE_STATUS_VALUES:
        filters["rate_status"] = rate_status.strip().lower()

    return filters


NL_SEARCH_SYSTEM_PROMPT = (
    "You convert a user's natural-language media search query into a strict JSON object. "
    "Return ONLY JSON with these keys: q (string|null), tag_type (string|null: one of star, genre, maker, "
    "director, publisher, series), tag_value (string|null), date_from (YYYY-MM-DD|null), "
    "date_to (YYYY-MM-DD|null), min_length (integer|null), max_length (integer|null), "
    "min_score (number 0-1|null), rate_status (one of unrated, liked, disliked, rated, recommended|null). "
    "Use null for anything not specified. Interpret Chinese and English queries. "
    "Map 演员/女优 to star, 题材/类型 to genre, 厂商/片商 to maker, 系列 to series. "
    "高分/高分推荐 implies min_score around 0.8; 推荐 implies rate_status=recommended."
)


def _strip_json_fence(content: str) -> str:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


async def parse_nl_search_with_llm(
    query: str,
    settings: Mapping[str, str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": NL_SEARCH_SYSTEM_PROMPT},
        {"role": "user", "content": query},
    ]
    content, _model = await call_chat_completion(
        settings,
        messages,
        transport=transport,
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    parsed = json.loads(_strip_json_fence(content))
    if not isinstance(parsed, Mapping):
        raise ValueError("LLM filter output is not a JSON object")
    return _normalize_filters(parsed)


async def resolve_tag_hint(
    session: AsyncSession, filters: dict[str, Any]
) -> dict[str, Any]:
    """Resolve a bare keyword matching a known tag value into a tag filter."""
    if filters.get("tag_value") or not filters.get("q"):
        return filters
    keyword = str(filters["q"]).strip()
    if not keyword:
        return filters
    tag = await session.scalar(
        select(Tag).where(func.lower(Tag.value) == keyword.lower()).limit(1)
    )
    if tag is None:
        pattern = f"%{keyword}%"
        tag = await session.scalar(
            select(Tag)
            .where(Tag.value.ilike(pattern))
            .order_by(func.length(Tag.value).asc())
            .limit(1)
        )
    if tag is not None:
        filters["tag_type"] = tag.type_
        filters["tag_value"] = tag.value
        filters["q"] = None
    return filters


async def test_ai_connection(
    settings: Mapping[str, str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Probe the configured OpenAI-compatible endpoint with a tiny request."""
    api_base = (settings.get("ai.api_base") or "").strip()
    model = (settings.get("ai.model") or "").strip()
    configured = bool(api_base and model)
    result: dict[str, Any] = {
        "ok": False,
        "configured": configured,
        "provider": PROVIDER_LLM,
        "model": model or None,
        "model_name": model or None,
        "api_base": api_base or None,
        "status_code": None,
        "latency_ms": None,
        "error": None,
        "message": None,
    }
    if not configured:
        result["error"] = "AI API base 与 Model 尚未配置"
        result["message"] = result["error"]
        return result

    timeout = as_float(settings.get("ai.timeout_seconds"), DEFAULT_TIMEOUT)
    if timeout <= 0:
        timeout = DEFAULT_TIMEOUT
    api_key = (settings.get("ai.api_key") or "").strip()
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
        "stream": False,
    }
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(transport=transport, timeout=timeout) as client:
            response = await client.post(
                chat_completions_url(api_base),
                json=payload,
                headers=headers,
            )
        result["status_code"] = response.status_code
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["ok"] = response.is_success
        if response.is_success:
            result["message"] = "AI 接口连接成功"
            try:
                data = response.json()
                if isinstance(data, Mapping) and data.get("model"):
                    result["model"] = str(data["model"])
                    result["model_name"] = str(data["model"])
            except ValueError:
                pass
        else:
            result["error"] = f"HTTP {response.status_code}"
            result["message"] = result["error"]
    except Exception as exc:  # noqa: BLE001 - report connectivity failures
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["error"] = str(exc)[:500] or exc.__class__.__name__
        result["message"] = result["error"]
    return result


__all__ = [
    "PROVIDER_LLM",
    "PROVIDER_LOCAL",
    "build_local_taste_markdown",
    "call_chat_completion",
    "chat_completions_url",
    "collect_taste_context",
    "generate_taste_report",
    "parse_nl_query_rules",
    "parse_nl_search_with_llm",
    "resolve_tag_hint",
    "test_ai_connection",
]
