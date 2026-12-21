"""Provider-neutral interfaces and HTTP helpers for educational resources."""

from __future__ import annotations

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
