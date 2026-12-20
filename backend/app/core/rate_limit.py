"""A small in-process sliding-window rate limiter.

Suitable for a single API instance. A multi-instance deployment must move this
to Redis or an edge proxy; that limitation is documented in docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitError


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, *, limit: int, window_seconds: float) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                raise RateLimitError(
                    f"Too many requests. Try again in {retry_after} second(s)."
                )
            bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


limiter = SlidingWindowLimiter()


def rate_limit(*, limit: int, window_seconds: float, scope: str):
    """Dependency factory limiting requests per client per route scope."""

    async def _dependency(request: Request) -> None:
        if not get_settings().rate_limit_enabled:
            return
        client = request.client.host if request.client else "unknown"
        limiter.check(f"{scope}:{client}", limit=limit, window_seconds=window_seconds)

    return _dependency
