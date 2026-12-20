"""Application-level login brute-force protection.

Tracks failed login attempts per client IP in a sliding time window. Successful
logins clear the counter for that IP. The limiter is intentionally in-process
and dependency-free; it complements (does not replace) reverse-proxy limits.
"""

from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Request


class LoginRateLimiter:
    """Sliding-window failed-login limiter keyed by client IP."""

    def __init__(
        self,
        *,
        max_failures: int = 5,
        window_seconds: int = 15 * 60,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_failures = max(1, int(max_failures))
        self.window_seconds = max(1, int(window_seconds))
        self._clock = clock or time.monotonic
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, ip: str, now: float) -> deque[float]:
        entries = self._failures[ip]
        cutoff = now - self.window_seconds
        while entries and entries[0] <= cutoff:
            entries.popleft()
        if not entries:
            self._failures.pop(ip, None)
        return entries

    def retry_after(self, ip: str) -> int:
        """Return seconds until *ip* may retry, or ``0`` when allowed."""
        now = self._clock()
        with self._lock:
            entries = self._prune(ip, now)
            if len(entries) < self.max_failures:
                return 0
            oldest = entries[0]
            remaining = self.window_seconds - (now - oldest)
            return max(1, int(math.ceil(remaining)))

    def is_blocked(self, ip: str) -> bool:
        return self.retry_after(ip) > 0

    def record_failure(self, ip: str) -> None:
        now = self._clock()
        with self._lock:
            entries = self._prune(ip, now)
            entries.append(now)
            # Bound memory: keep at most the failures needed to block.
            while len(entries) > self.max_failures:
                entries.popleft()
            self._failures[ip] = entries

    def reset(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)

    def clear(self) -> None:
        """Reset all counters (useful in tests)."""
        with self._lock:
            self._failures.clear()


def get_client_ip(request: Request) -> str:
    """Resolve the client IP, honouring the first ``X-Forwarded-For`` entry."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:64]
    client = request.client
    host = client.host if client is not None else ""
    return (host or "unknown")[:64]


def get_login_rate_limiter(request: Request) -> LoginRateLimiter:
    """Return the app-wide limiter, creating one lazily if needed."""
    limiter = getattr(request.app.state, "login_rate_limiter", None)
    if limiter is None:
        limiter = LoginRateLimiter()
        request.app.state.login_rate_limiter = limiter
    return limiter


__all__ = [
    "LoginRateLimiter",
    "get_client_ip",
    "get_login_rate_limiter",
]
