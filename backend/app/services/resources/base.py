"""Provider-neutral interfaces and HTTP helpers for educational resources."""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.core.errors import (
    ResourceNotFoundError,
    ResourceProviderAuthenticationError,
    ResourceProviderInvalidResponseError,
    ResourceProviderRateLimitError,
    ResourceProviderTimeoutError,
    ResourceProviderUnavailableError,
)
from app.schemas.resources import BookOut, BookSearchPage, VideoOut, VideoSearchPage
from app.services.resources.resilience import ProviderHttpPolicy, get_shared_policy

_QUOTA_REASONS = {
    "dailyLimitExceeded",
    "quotaExceeded",
    "rateLimitExceeded",
    "userRateLimitExceeded",
}


class BookProvider(ABC):
    """A real book metadata provider (Google Books or Open Library)."""

    name: str
    display_name: str
    attribution: str

    @abstractmethod
    def search(self, query: str, *, limit: int, offset: int) -> BookSearchPage:
        """Search books and return only metadata reported by the provider."""

    @abstractmethod
    def get(self, book_id: str) -> BookOut:
        """Fetch one book's metadata by provider identifier."""


class VideoProvider(ABC):
    """A real video metadata provider (YouTube Data API)."""

    name: str
    display_name: str
    attribution: str

    @abstractmethod
    def search(
        self, query: str, *, limit: int, page_token: str | None = None
    ) -> VideoSearchPage:
        """Search videos using the provider's pagination token."""

    @abstractmethod
    def get(self, video_id: str) -> VideoOut:
        """Fetch one video's metadata by provider identifier."""


def request_with_safe_errors(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    display_name: str,
    timeout_seconds: float,
    **kwargs: Any,
) -> httpx.Response:
    """Send a request and translate transport failures into safe AppErrors."""
    try:
        return client.request(method, url, timeout=timeout_seconds, **kwargs)
    except httpx.TimeoutException as exc:
        raise ResourceProviderTimeoutError(
            f"{display_name} took too long to respond. Please try again."
        ) from exc
    except httpx.HTTPError as exc:
        raise ResourceProviderUnavailableError(
            f"{display_name} is temporarily unavailable. Please try again shortly."
        ) from exc


def parse_json_object(response: httpx.Response, *, display_name: str) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise ResourceProviderInvalidResponseError(
            f"{display_name} returned a response that could not be used. Please try again."
        ) from exc
    if not isinstance(data, dict):
        raise ResourceProviderInvalidResponseError(
            f"{display_name} returned a response that could not be used. Please try again."
        )
    return data


def credential_fingerprint(secret: str) -> str:
    """Non-reversible credential identifier for cache/cooldown keys."""
    cleaned = secret.strip()
    if not cleaned:
        return "anonymous"
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]


def build_cache_key(
    *,
    provider: str,
    credential: str,
    path: str,
    params: dict[str, Any] | None = None,
) -> str:
    """Cache key that never contains the API key or other secret values."""
    public_params = sorted(
        (str(key), str(value))
        for key, value in (params or {}).items()
        if key not in {"key", "api_key"}
    )
    return (
        f"{provider}|{credential_fingerprint(credential)}|{path}|"
        f"{public_params!r}"
    )


def build_cooldown_key(*, provider: str, credential: str) -> str:
    """Quota cooldown key scoped to provider and credential fingerprint."""
    return f"{provider}|{credential_fingerprint(credential)}"


def request_json_with_policy(
    client: httpx.Client | None,
    url: str,
    *,
    params: dict[str, Any],
    display_name: str,
    timeout_seconds: float,
    policy: ProviderHttpPolicy | None = None,
    cache_key: str,
    cooldown_key: str,
    is_detail: bool = False,
    auth_message: str | None = None,
) -> dict[str, Any]:
    """GET JSON with shared cache, bounded retry and quota cooldown.

    Only safe GET requests are retried, and only for transient network
    failures/timeouts or 5xx responses. Quota/rate-limit responses are mapped
    immediately and start a cooldown so subsequent requests fail fast without
    hitting the exhausted upstream quota again. Successful JSON only is cached.
    """
    resolved = policy or get_shared_policy()

    cached = resolved.get_cached(cache_key)
    if cached is not None:
        return cached

    remaining = resolved.remaining_cooldown(cooldown_key)
    if remaining > 0:
        raise ResourceProviderRateLimitError(
            f"{display_name} is busy or its quota is exhausted. Please try again later."
        )

    def _run(active_client: httpx.Client) -> dict[str, Any]:
        attempts = resolved.max_retries + 1
        for attempt in range(attempts):
            try:
                response = active_client.request(
                    "GET", url, timeout=timeout_seconds, params=params
                )
            except httpx.TimeoutException as exc:
                if attempt + 1 < attempts:
                    resolved.sleep(resolved.backoff_seconds(attempt))
                    continue
                raise ResourceProviderTimeoutError(
                    f"{display_name} took too long to respond. Please try again."
                ) from exc
            except httpx.HTTPError as exc:
                if attempt + 1 < attempts:
                    resolved.sleep(resolved.backoff_seconds(attempt))
                    continue
                raise ResourceProviderUnavailableError(
                    f"{display_name} is temporarily unavailable. Please try again shortly."
                ) from exc

            if response.status_code >= 500 and attempt + 1 < attempts:
                resolved.sleep(resolved.backoff_seconds(attempt))
                continue

            try:
                handle_http_status(
                    response,
                    display_name=display_name,
                    is_detail=is_detail,
                    auth_message=auth_message,
                )
            except ResourceProviderRateLimitError:
                # 429 and quota-exhausted 403 responses are never retried; a
                # cooldown prevents repeated calls from hammering the quota.
                resolved.start_cooldown(cooldown_key)
                raise

            data = parse_json_object(response, display_name=display_name)
            resolved.set_cached(cache_key, data)
            return data

        # The loop always returns or raises; this satisfies type checkers.
        raise ResourceProviderUnavailableError(
            f"{display_name} is temporarily unavailable. Please try again shortly."
        )

    if client is not None:
        return _run(client)
    with httpx.Client(timeout=timeout_seconds) as local_client:
        return _run(local_client)


def google_error_reasons(response: httpx.Response) -> set[str]:
    """Extract Google API error reasons without trusting or exposing the payload."""
    try:
        data = response.json()
    except Exception:  # noqa: BLE001 - malformed error body is simply ignored
        return set()
    if not isinstance(data, dict):
        return set()
    error = data.get("error")
    if not isinstance(error, dict):
        return set()
    reasons: set[str] = set()
    errors = error.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, dict) and isinstance(item.get("reason"), str):
                reasons.add(item["reason"])
    status = error.get("status")
    if isinstance(status, str):
        reasons.add(status)
    return reasons


def handle_http_status(
    response: httpx.Response,
    *,
    display_name: str,
    is_detail: bool = False,
    auth_message: str | None = None,
) -> None:
    """Map non-200 provider responses to safe application errors."""
    code = response.status_code
    if code == 200:
        return
    if code == 404:
        if is_detail:
            raise ResourceNotFoundError()
        raise ResourceProviderUnavailableError(
            f"{display_name} could not complete the request. Please try again."
        )
    if code in (401, 403):
        reasons = google_error_reasons(response)
        if reasons & _QUOTA_REASONS:
            raise ResourceProviderRateLimitError(
                f"{display_name} is busy or its quota is exhausted. Please try again later."
            )
        raise ResourceProviderAuthenticationError(
            auth_message
            or (
                f"{display_name} rejected the server's credentials. Check the "
                "provider API key configuration."
            )
        )
    if code == 429:
        raise ResourceProviderRateLimitError(
            f"{display_name} is busy or its quota is exhausted. Please try again later."
        )
    if code >= 500:
        raise ResourceProviderUnavailableError(
            f"{display_name} is temporarily unavailable. Please try again shortly."
        )
    raise ResourceProviderUnavailableError(
        f"{display_name} could not complete the request. Please try again."
    )
