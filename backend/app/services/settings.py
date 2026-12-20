"""Dynamic application settings stored in the ``app_settings`` table.

Values are persisted as text. ``DEFAULT_SETTINGS`` is merged underneath the
stored values so callers always receive a complete configuration object.
Sensitive keys (proxy URL with credentials, cookies) are masked when exposed
through the API.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSetting
from app.models.base import utcnow

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

DEFAULT_SETTINGS: dict[str, str] = {
    "crawl.root_url": "https://www.javbus.com",
    "crawl.mirror_urls": "",
    "crawl.existmag_cookie": "false",
    "crawl.referer": "",
    "crawl.proxy": "",
    "crawl.cookie": "",
    "crawl.user_agent": DEFAULT_USER_AGENT,
    "crawl.count": "100",
    "crawl.interval_seconds": "10800",
    "crawl.concurrency": "4",
    "crawl.delay_min": "0.5",
    "crawl.delay_max": "1.5",
    "crawl.stop_after_existing": "0",
    "crawl.enabled": "false",
    "local.video_extensions": ".mp4,.mkv,.avi,.wmv,.mov,.ts",
    "ml.min_train_samples": "50",
    "ml.recommend_threshold": "0.5",
    "ml.auto_recommend_after_crawl": "true",
    "ml.auto_retrain_enabled": "false",
    "ml.auto_retrain_every_n": "30",
    "ml.time_decay_half_life_days": "180",
    "notify.enabled": "false",
    "notify.channels": "",
    "notify.webhook_url": "",
    "notify.telegram_token": "",
    "notify.telegram_chat_id": "",
    "notify.bark_url": "",
    "notify.wecom_url": "",
    "ai.api_base": "",
    "ai.api_key": "",
    "ai.model": "",
    "ai.timeout_seconds": "45",
    "ai.embedding_endpoint": "",
    "ai.embedding_model": "",
    "ai.embedding_api_key": "",
    "maintenance.enabled": "true",
    "maintenance.cover_cache_max_mb": "2048",
    "maintenance.task_retention_days": "30",
    "maintenance.interval_hours": "24",
    "ml.use_visual_features": "true",
    "ml.use_external_tags": "true",
    "ml.use_skip_feedback": "true",
    "ml.skip_negative_threshold": "2",
    "ml.skip_negative_weight": "0.35",
}

SENSITIVE_KEYS = frozenset(
    {
        "crawl.proxy",
        "crawl.cookie",
        "notify.webhook_url",
        "notify.telegram_token",
        "notify.bark_url",
        "notify.wecom_url",
        "ai.api_key",
        "ai.embedding_api_key",
    }
)
MASKED_VALUE = "***"

_BOOL_TRUE = {"1", "true", "yes", "on"}


def as_bool(value: str | bool | None, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in _BOOL_TRUE


def as_int(value: str | int | None, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def as_float(value: str | float | None, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_mirror_urls(value: str | None) -> list[str]:
    """Split the comma/newline separated ``crawl.mirror_urls`` setting."""
    parts = re.split(r"[,\n;]+", value or "")
    mirrors: list[str] = []
    seen: set[str] = set()
    for raw in parts:
        url = raw.strip().rstrip("/")
        if not url or url in seen:
            continue
        seen.add(url)
        mirrors.append(url)
    return mirrors


async def load_app_settings(session: AsyncSession) -> dict[str, str]:
    """Return defaults merged with persisted values."""
    values = dict(DEFAULT_SETTINGS)
    rows = (await session.scalars(select(AppSetting))).all()
    for row in rows:
        values[row.key] = row.value if row.value is not None else ""
    return values


def mask_settings(values: dict[str, str]) -> dict[str, str]:
    """Mask sensitive values that are actually configured."""
    masked = dict(values)
    for key in SENSITIVE_KEYS:
        if masked.get(key):
            masked[key] = MASKED_VALUE
    return masked


def _coerce_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value).strip()


async def save_app_settings(
    session: AsyncSession,
    values: dict[str, Any],
) -> dict[str, str]:
    """Persist known settings, ignoring masked placeholder values.

    Unknown keys raise ``ValueError``. Returns the full merged configuration.
    """
    unknown = set(values) - set(DEFAULT_SETTINGS)
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")

    existing = {row.key: row for row in (await session.scalars(select(AppSetting))).all()}
    for key, raw_value in values.items():
        if key in SENSITIVE_KEYS and raw_value == MASKED_VALUE:
            continue  # client echoed the mask; keep the stored secret
        coerced = _coerce_value(raw_value)
        row = existing.get(key)
        if row is None:
            session.add(AppSetting(key=key, value=coerced, updated_at=utcnow()))
        else:
            row.value = coerced
            row.updated_at = utcnow()

    await session.commit()
    return await load_app_settings(session)


__all__ = [
    "DEFAULT_SETTINGS",
    "DEFAULT_USER_AGENT",
    "MASKED_VALUE",
    "SENSITIVE_KEYS",
    "as_bool",
    "as_float",
    "as_int",
    "load_app_settings",
    "mask_settings",
    "parse_mirror_urls",
    "save_app_settings",
]
