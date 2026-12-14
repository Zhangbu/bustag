"""Push-notification transports used by the crawl pipeline and test endpoint.

Four independent transports are supported: a generic JSON webhook, Telegram's
Bot API, Bark and the WeCom group-bot webhook.  A failure in one transport must
never prevent the others from being attempted, therefore every channel is
handled in its own ``try`` block and reported separately.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.models import Item, ItemRate, RateType, RateValue

logger = get_logger("services.notifications")

KNOWN_CHANNELS = ("webhook", "telegram", "bark", "wecom")
DEFAULT_TIMEOUT = 10.0


def parse_channels(value: str | None) -> list[str]:
    """Split and normalize the comma/space separated channel setting."""
    channels: list[str] = []
    seen: set[str] = set()
    for raw in re.split(r"[,\s;]+", value or ""):
        channel = raw.strip().lower()
        if not channel or channel in seen:
            continue
        seen.add(channel)
        channels.append(channel)
    return channels


def resolve_channels(settings: Mapping[str, str]) -> list[str]:
    """Return the channels to notify.

    When ``notify.channels`` is empty, every transport with enough
    configuration is enabled automatically.
    """
    explicit = parse_channels(settings.get("notify.channels"))
    if explicit:
        return [channel for channel in explicit if channel in KNOWN_CHANNELS]

    channels: list[str] = []
    if (settings.get("notify.webhook_url") or "").strip():
        channels.append("webhook")
    if (settings.get("notify.telegram_token") or "").strip() and (
        settings.get("notify.telegram_chat_id") or ""
    ).strip():
        channels.append("telegram")
    if (settings.get("notify.bark_url") or "").strip():
        channels.append("bark")
    if (settings.get("notify.wecom_url") or "").strip():
        channels.append("wecom")
    return channels


def _build_request(
    channel: str,
    settings: Mapping[str, str],
    title: str,
    body: str,
    payload: Mapping[str, Any] | None,
) -> tuple[str, dict[str, Any]]:
    """Return ``(url, json_body)`` for a channel or raise ``ValueError``."""
    if channel == "webhook":
        url = (settings.get("notify.webhook_url") or "").strip()
        if not url:
            raise ValueError("notify.webhook_url is not configured")
        data: dict[str, Any] = {"title": title, "body": body}
        if payload:
            data["payload"] = dict(payload)
        return url, data

    if channel == "telegram":
        token = (settings.get("notify.telegram_token") or "").strip()
        chat_id = (settings.get("notify.telegram_chat_id") or "").strip()
        if not token or not chat_id:
            raise ValueError("Telegram token/chat id is not configured")
        text = f"{title}\n\n{body}" if body else title
        if payload:
            text += "\n\n" + "\n".join(f"{key}: {value}" for key, value in payload.items())
        return (
            f"https://api.telegram.org/bot{token}/sendMessage",
            {
                "chat_id": chat_id,
                "text": text[:4096],
                "disable_web_page_preview": True,
            },
        )

    if channel == "bark":
        url = (settings.get("notify.bark_url") or "").strip()
        if not url:
            raise ValueError("notify.bark_url is not configured")
        data = {"title": title, "body": body, "group": "Bustag"}
        if payload:
            data["payload"] = dict(payload)
        return url, data

    if channel == "wecom":
        url = (settings.get("notify.wecom_url") or "").strip()
        if not url:
            raise ValueError("notify.wecom_url is not configured")
        content = f"**{title}**\n{body}"
        if payload:
            content += "\n" + "\n".join(f"> {key}: {value}" for key, value in payload.items())
        return url, {"msgtype": "markdown", "markdown": {"content": content[:4096]}}

    raise ValueError(f"Unknown notification channel: {channel}")


async def send_notification(
    settings: Mapping[str, str],
    title: str,
    body: str,
    payload: Mapping[str, Any] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    """Send ``title``/``body`` through every configured channel.

    Returns one result object per attempted channel: ``channel``, ``ok``,
    ``status_code`` and ``error``.  Errors are captured instead of raised so a
    single broken channel cannot block the others.
    """
    channels = resolve_channels(settings)
    if not channels:
        return []

    results: list[dict[str, Any]] = []
    async with httpx.AsyncClient(transport=transport, timeout=DEFAULT_TIMEOUT) as client:
        for channel in channels:
            result: dict[str, Any] = {
                "channel": channel,
                "ok": False,
                "status_code": None,
                "error": None,
            }
            try:
                url, data = _build_request(channel, settings, title, body, payload)
                response = await client.post(url, json=data)
                result["status_code"] = response.status_code
                result["ok"] = response.is_success
                if not response.is_success:
                    result["error"] = f"HTTP {response.status_code}"
                elif channel == "telegram":
                    # Telegram signals failures with HTTP 200 + {"ok": false}.
                    try:
                        detail = response.json()
                    except ValueError:
                        detail = None
                    if isinstance(detail, dict) and detail.get("ok") is False:
                        result["ok"] = False
                        result["error"] = str(
                            detail.get("description") or "Telegram rejected the message"
                        )
            except Exception as exc:  # noqa: BLE001 - isolate transport failures
                result["error"] = str(exc)[:500] or exc.__class__.__name__
                logger.warning("Notification channel %s failed: %s", channel, exc)
            results.append(result)

    return results


async def build_recommendation_highlights(
    session: AsyncSession, limit: int = 3
) -> list[dict[str, Any]]:
    """Return the highest-scored liked recommendations for a notification."""
    rows = (
        await session.execute(
            select(Item.fanhao, Item.title, ItemRate.score)
            .join(ItemRate, ItemRate.item_id == Item.id)
            .where(
                ItemRate.rate_type == int(RateType.SYSTEM_RATE),
                ItemRate.rate_value == int(RateValue.LIKE),
                ItemRate.score.is_not(None),
            )
            .order_by(ItemRate.score.desc(), Item.id.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "fanhao": fanhao,
            "title": title,
            "score": round(float(score), 4),
        }
        for fanhao, title, score in rows
    ]


__all__ = [
    "KNOWN_CHANNELS",
    "build_recommendation_highlights",
    "parse_channels",
    "resolve_channels",
    "send_notification",
]
