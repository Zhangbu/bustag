"""Anti-bot / challenge page detection.

Sites protected by Cloudflare or similar WAFs frequently answer with a
``403``/``503`` challenge page (or a ``200`` page whose body asks the visitor
to solve a CAPTCHA) instead of the requested content. Such a response must
never be parsed as an empty listing: the crawler must abort that mirror and
either fail over to a configured mirror or report the block clearly. This
module deliberately does **not** attempt to solve or bypass any challenge.
"""

from __future__ import annotations

# Status codes that are treated as an interception. 403 is the canonical
# Cloudflare/WAF block; 503 is what several mirrors return while the challenge
# is being served.
BLOCKED_STATUS_CODES = frozenset({403, 503})

# Markers are matched case-insensitively against the response body. Keep the
# list focused on challenge pages to minimise false positives on real pages.
BLOCK_MARKERS: tuple[str, ...] = (
    "cf-challenge",
    "cf_chl",
    "cf_chl_opt",
    "challenge-platform",
    "just a moment...",
    "just a moment",
    "attention required",
    "verify you are human",
    "checking your browser",
    "enable javascript and cookies",
    "ddos protection by cloudflare",
    "captcha",
    "recaptcha",
    "hcaptcha",
    "cf-turnstile",
    "unusual traffic",
    "access denied",
    "人机验证",
    "验证码",
    "访问被拒绝",
)


class BlockedByAntiBotError(RuntimeError):
    """Raised when a mirror serves an anti-bot / CAPTCHA challenge page."""

    def __init__(
        self,
        url: str,
        *,
        status_code: int | None = None,
        reason: str | None = None,
    ) -> None:
        self.url = url
        self.status_code = status_code
        self.reason = reason
        message = f"Blocked by anti-bot protection at {url}"
        if status_code is not None:
            message += f" (HTTP {status_code})"
        if reason:
            message += f": {reason}"
        super().__init__(message)


def detect_anti_bot(
    status_code: int | None,
    body: str | None,
    *,
    url: str = "",
) -> str | None:
    """Return a human-readable reason when *body* is a challenge page.

    ``None`` means the response looks like regular content. A blocked status
    code is always reported even when the body carries no known marker.
    """
    lowered = (body or "").lower()
    for marker in BLOCK_MARKERS:
        if marker in lowered:
            return marker

    if status_code in BLOCKED_STATUS_CODES:
        # 401/403/503 without a marker is still not usable content; report it
        # so callers can fail over instead of parsing an error shell.
        return f"HTTP {status_code}"

    return None


def ensure_not_blocked(
    status_code: int | None,
    body: str | None,
    *,
    url: str = "",
) -> None:
    """Raise :class:`BlockedByAntiBotError` if the response is a challenge."""
    reason = detect_anti_bot(status_code, body, url=url)
    if reason is not None:
        raise BlockedByAntiBotError(url, status_code=status_code, reason=reason)


def is_network_failure(exc: BaseException) -> bool:
    """Whether *exc* is a transient/transport failure worth mirror failover."""
    import httpx

    return isinstance(exc, (httpx.TransportError, httpx.TimeoutException))


__all__ = [
    "BLOCKED_STATUS_CODES",
    "BLOCK_MARKERS",
    "BlockedByAntiBotError",
    "detect_anti_bot",
    "ensure_not_blocked",
    "is_network_failure",
]
