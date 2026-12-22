"""Shared HTTP resilience for external educational resource providers.

The policy is intentionally small and dependency-free:

* successful JSON responses are cached for a short TTL and shared across
  request-scoped provider instances;
* transient failures (timeouts, network errors and safe GET 5xx responses)
  are retried a bounded number of times with exponential backoff;
* quota/rate-limit responses start a cooldown for the credential so an
  exhausted quota is not hammered by repeated retries. Quota responses are
  never retried.

Nothing here caches errors or invents data; only real provider JSON is stored.
"""

from __future__ import annotations

import copy
import threading
import time
from collections.abc import Callable
from typing import Any

DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_BACKOFF_SECONDS = 0.25
DEFAULT_CACHE_TTL_SECONDS = 300.0
DEFAULT_QUOTA_COOLDOWN_SECONDS = 300.0
DEFAULT_MAX_CACHE_ENTRIES = 256
MAX_BACKOFF_SECONDS = 5.0


class ProviderHttpPolicy:
    """Bounded retry, response cache and quota cooldown state.

    ``clock`` and ``sleep`` are injectable so tests can verify retry bounds and
    cooldown behaviour without real waiting. Each production provider shares one
    module-level policy, while tests can pass a fresh policy per provider.
    """

    def __init__(
        self,
        *,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
        cache_ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS,
        quota_cooldown_seconds: float = DEFAULT_QUOTA_COOLDOWN_SECONDS,
        max_cache_entries: int = DEFAULT_MAX_CACHE_ENTRIES,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self.cache_ttl_seconds = max(0.0, float(cache_ttl_seconds))
        self.quota_cooldown_seconds = max(0.0, float(quota_cooldown_seconds))
        self.max_cache_entries = max(1, int(max_cache_entries))
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, Any]] = {}
        self._cooldowns: dict[str, float] = {}

    def backoff_seconds(self, attempt: int) -> float:
        """Exponential backoff for retry number ``attempt`` (0-based)."""
        if self.retry_backoff_seconds <= 0:
            return 0.0
        return min(self.retry_backoff_seconds * (2**attempt), MAX_BACKOFF_SECONDS)

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            self._sleep(seconds)

    def get_cached(self, key: str) -> Any | None:
        now = self._clock()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= now:
                self._cache.pop(key, None)
                return None
            return copy.deepcopy(value)

    def set_cached(self, key: str, value: Any, *, ttl_seconds: float | None = None) -> None:
        ttl = self.cache_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl <= 0:
            return
        now = self._clock()
        with self._lock:
            # Drop expired entries and bound memory even under varied queries.
            expired = [k for k, (expires, _) in self._cache.items() if expires <= now]
            for expired_key in expired:
                self._cache.pop(expired_key, None)
            if key not in self._cache and len(self._cache) >= self.max_cache_entries:
                oldest_key = next(iter(self._cache), None)
                if oldest_key is not None:
                    self._cache.pop(oldest_key, None)
            self._cache[key] = (now + ttl, copy.deepcopy(value))

    def remaining_cooldown(self, key: str) -> float:
        now = self._clock()
        with self._lock:
            until = self._cooldowns.get(key)
            if until is None:
                return 0.0
            remaining = until - now
            if remaining <= 0:
                self._cooldowns.pop(key, None)
                return 0.0
            return remaining

    def start_cooldown(self, key: str) -> None:
        if self.quota_cooldown_seconds <= 0:
            return
        now = self._clock()
        with self._lock:
            self._cooldowns[key] = now + self.quota_cooldown_seconds

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._cooldowns.clear()


_SHARED_POLICY = ProviderHttpPolicy()


def get_shared_policy() -> ProviderHttpPolicy:
    """Process-wide policy shared by request-scoped production providers."""
    return _SHARED_POLICY
