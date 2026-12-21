"""Google Books API provider (official volumes endpoint).

API key is optional for the public volumes endpoint; when configured it is sent
as the ``key`` query parameter and never logged or returned to clients.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from app.core.errors import ResourceProviderInvalidResponseError
from app.schemas.resources import BookOut, BookSearchPage
from app.services.resources.base import (
    BookProvider,
    handle_http_status,
    parse_json_object,
    request_with_safe_errors,
)

GOOGLE_BOOKS_BASE_URL = "https://www.googleapis.com/books/v1"
MAX_RESULTS = 40


def _string(value: object) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return None


def _string_list(value: object, *, limit: int = 30) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            result.append(item.strip())
            if len(result) >= limit:
                break
    return result


def parse_google_volume(
    item: object, *, fallback_id: str | None = None, display_name: str = "Google Books"
) -> BookOut | None:
    """Map a Google Books volume JSON object to BookOut.

    Returns ``None`` when an item has no usable identifier or title so search
    results never invent placeholder metadata.
    """
    if not isinstance(item, dict):
        return None
    provider_id = _string(item.get("id")) or fallback_id
    if not provider_id:
        return None
    info = item.get("volumeInfo")
    if not isinstance(info, dict):
        return None
    title = _string(info.get("title"))
    if not title:
        return None

    authors = _string_list(info.get("authors"))
    description = _string(info.get("description"))
    publisher = _string(info.get("publisher"))
    published_date = _string(info.get("publishedDate"))
    language = _string(info.get("language"))

    cover_url: str | None = None
    image_links = info.get("imageLinks")
    if isinstance(image_links, dict):
        for key in ("thumbnail", "smallThumbnail", "medium", "large"):
            candidate = _string(image_links.get(key))
            if candidate:
                cover_url = candidate
                break

    isbn_10: str | None = None
    isbn_13: str | None = None
    identifiers = info.get("industryIdentifiers")
    if isinstance(identifiers, list):
        for identifier in identifiers:
            if not isinstance(identifier, dict):
                continue
            kind = _string(identifier.get("type"))
            value = _string(identifier.get("identifier"))
            if not value:
                continue
            if kind == "ISBN_10" and isbn_10 is None:
                isbn_10 = value
            elif kind == "ISBN_13" and isbn_13 is None:
                isbn_13 = value

    subjects = _string_list(info.get("categories"))
    provider_url = _string(info.get("canonicalVolumeLink")) or _string(info.get("infoLink"))

    return BookOut(
        provider="google_books",
        provider_id=provider_id,
        title=title,
        authors=authors,
        description=description,
        cover_url=cover_url,
        publisher=publisher,
        published_date=published_date,
        isbn_10=isbn_10,
        isbn_13=isbn_13,
        language=language,
        subjects=subjects,
        provider_url=provider_url,
        attribution=display_name,
    )


class GoogleBooksProvider(BookProvider):
    name = "google_books"
    display_name = "Google Books"
    attribution = "Google Books API"

    def __init__(
        self,
        *,
        api_key: str = "",
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._client = client

    def _request(
        self, path: str, params: dict[str, Any], *, is_detail: bool = False
    ) -> dict[str, Any]:
        request_params = dict(params)
        if self._api_key:
            request_params["key"] = self._api_key
        url = f"{GOOGLE_BOOKS_BASE_URL}{path}"
        if self._client is not None:
            response = request_with_safe_errors(
                self._client,
                "GET",
                url,
                display_name=self.display_name,
                timeout_seconds=self._timeout_seconds,
                params=request_params,
            )
        else:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = request_with_safe_errors(
                    client,
                    "GET",
                    url,
                    display_name=self.display_name,
                    timeout_seconds=self._timeout_seconds,
                    params=request_params,
                )
        handle_http_status(response, display_name=self.display_name, is_detail=is_detail)
        return parse_json_object(response, display_name=self.display_name)

    def search(self, query: str, *, limit: int, offset: int) -> BookSearchPage:
        bounded_limit = max(1, min(limit, MAX_RESULTS))
        data = self._request(
            "/volumes",
            {"q": query, "startIndex": offset, "maxResults": bounded_limit},
        )
        if "items" in data and not isinstance(data["items"], list):
            raise ResourceProviderInvalidResponseError(
                "Google Books returned a response that could not be used. Please try again."
            )
        if "items" not in data and "totalItems" not in data:
            raise ResourceProviderInvalidResponseError(
                "Google Books returned a response that could not be used. Please try again."
            )

        raw_items = data.get("items", [])
        items: list[BookOut] = []
        for raw in raw_items:
            parsed = parse_google_volume(raw, display_name=self.attribution)
            if parsed is not None:
                items.append(parsed)

        total_raw = data.get("totalItems")
        total = (
            total_raw
            if isinstance(total_raw, int)
            and not isinstance(total_raw, bool)
            and total_raw >= 0
            else None
        )
        if total is not None:
            next_offset = offset + bounded_limit if offset + bounded_limit < total else None
        elif len(raw_items) >= bounded_limit:
            next_offset = offset + bounded_limit
        else:
            next_offset = None

        return BookSearchPage(
            provider=self.name,
            provider_name=self.display_name,
            attribution=self.attribution,
            items=items,
            total=total,
            limit=bounded_limit,
            offset=offset,
            next_offset=next_offset,
        )

    def get(self, book_id: str) -> BookOut:
        cleaned = book_id.strip()
        if not cleaned:
            raise ResourceProviderInvalidResponseError(
                "Google Books returned a response that could not be used. Please try again."
            )
        data = self._request(
            f"/volumes/{quote(cleaned, safe='')}", {}, is_detail=True
        )
        parsed = parse_google_volume(
            data, fallback_id=cleaned, display_name=self.attribution
        )
        if parsed is None:
            raise ResourceProviderInvalidResponseError(
                "Google Books returned a response that could not be used. Please try again."
            )
        return parsed
