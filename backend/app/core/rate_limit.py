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

# Stale client buckets are pruned opportunistically so long-running instances
# do not grow memory without bound as client IPs change.
_PRUNE_EVERY_CHECKS = 1024
_STALE_BUCKET_SECONDS = 3600


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._checks = 0

    def check(self, key: str, *, limit: int, window_seconds: float) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            self._checks += 1
            if self._checks % _PRUNE_EVERY_CHECKS == 0:
                stale_cutoff = now - _STALE_BUCKET_SECONDS
                stale_keys = [
                    existing
                    for existing, bucket in self._events.items()
                    if not bucket or bucket[-1] <= stale_cutoff
                ]
                for existing in stale_keys:
                    del self._events[existing]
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
            self._checks = 0


limiter = SlidingWindowLimiter()


def rate_limit(*, limit: int, window_seconds: float, scope: str):
    """Dependency factory limiting requests per client per route scope."""

    async def _dependency(request: Request) -> None:
        if not get_settings().rate_limit_enabled:
            return
        client = request.client.host if request.client else "unknown"
        limiter.check(f"{scope}:{client}", limit=limit, window_seconds=window_seconds)

    return _dependency
