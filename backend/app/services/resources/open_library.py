"""Open Library provider (public search and works JSON endpoints).

Open Library does not require an API key. Only metadata present in the response
is returned; missing fields remain ``None`` or empty lists.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.core.errors import ResourceNotFoundError, ResourceProviderInvalidResponseError
from app.schemas.resources import BookOut, BookSearchPage
from app.services.resources.base import (
    BookProvider,
    handle_http_status,
    parse_json_object,
    request_with_safe_errors,
)

OPEN_LIBRARY_BASE_URL = "https://openlibrary.org"
_ID_PART = re.compile(r"^[A-Za-z0-9_-]+$")


def _string(value: object) -> str | None:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return None


def _string_list(value: object, *, limit: int = 30) -> list[str]:
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            result.append(item.strip())
            if len(result) >= limit:
                break
    return result


def _first_string(value: object) -> str | None:
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return None


def _description(value: object) -> str | None:
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, dict):
        return _string(value.get("value"))
    return None


def _classify_isbn(values: object) -> tuple[str | None, str | None]:
    isbn_10: str | None = None
    isbn_13: str | None = None
    if not isinstance(values, list):
        values = [values] if isinstance(values, str) else []
    for item in values:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        digits = cleaned.replace("-", "").replace(" ", "")
        if len(digits) == 10 and isbn_10 is None:
            isbn_10 = cleaned
        elif len(digits) == 13 and isbn_13 is None:
            isbn_13 = cleaned
    return isbn_10, isbn_13


def _cover_url(doc: dict[str, Any]) -> str | None:
    cover_id = doc.get("cover_i")
    if isinstance(cover_id, int) and not isinstance(cover_id, bool):
        return f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
    if isinstance(cover_id, str) and cover_id.strip():
        return f"https://covers.openlibrary.org/b/id/{cover_id.strip()}-M.jpg"
    edition_key = _string(doc.get("cover_edition_key"))
    if edition_key:
        return f"https://covers.openlibrary.org/b/olid/{edition_key}-M.jpg"
    cover_edition = _string(doc.get("cover_edition"))
    if cover_edition:
        return f"https://covers.openlibrary.org/b/olid/{cover_edition}-M.jpg"
    return None


def parse_open_library_search_doc(
    doc: object, *, display_name: str = "Open Library API"
) -> BookOut | None:
    if not isinstance(doc, dict):
        return None
    key = _string(doc.get("key"))
    title = _string(doc.get("title"))
    if not key or not title:
        return None
    provider_id = key.lstrip("/")
    if not provider_id:
        return None
    authors = _string_list(doc.get("author_name"))
    publisher = _first_string(doc.get("publisher"))
    published_date: str | None = None
    first_year = doc.get("first_publish_year")
    if isinstance(first_year, int) and not isinstance(first_year, bool):
        published_date = str(first_year)
    elif isinstance(first_year, str) and first_year.strip():
        published_date = first_year.strip()
    isbn_10, isbn_13 = _classify_isbn(doc.get("isbn"))
    language = _first_string(doc.get("language"))
    subjects = _string_list(doc.get("subject"), limit=20)
    return BookOut(
        provider="open_library",
        provider_id=provider_id,
        title=title,
        authors=authors,
        description=_description(doc.get("description")),
        cover_url=_cover_url(doc),
        publisher=publisher,
        published_date=published_date,
        isbn_10=isbn_10,
        isbn_13=isbn_13,
        language=language,
        subjects=subjects,
        provider_url=f"https://openlibrary.org/{provider_id}",
        attribution=display_name,
    )


def _normalise_detail_id(book_id: str) -> str:
    cleaned = book_id.strip().strip("/")
    if not cleaned:
        raise ResourceNotFoundError("Book not found.", code="resource_not_found")
    if "/" in cleaned:
        prefix, _, suffix = cleaned.partition("/")
        if prefix not in ("works", "books") or not suffix or "/" in suffix:
            raise ResourceNotFoundError("Book not found.", code="resource_not_found")
        if not _ID_PART.match(suffix):
            raise ResourceNotFoundError("Book not found.", code="resource_not_found")
        return f"{prefix}/{suffix}"
    if not _ID_PART.match(cleaned):
        raise ResourceNotFoundError("Book not found.", code="resource_not_found")
    return f"works/{cleaned}"


def parse_open_library_work(
    data: dict[str, Any],
    *,
    requested_id: str,
    display_name: str = "Open Library API",
) -> BookOut:
    if _string(data.get("error")) == "notfound":
        raise ResourceNotFoundError("Book not found.", code="resource_not_found")
    title = _string(data.get("title"))
    if not title:
        raise ResourceProviderInvalidResponseError(
            "Open Library returned a response that could not be used. Please try again."
        )
    provider_id = _string(data.get("key"))
    provider_id = provider_id.lstrip("/") if provider_id else requested_id

    authors: list[str] = []
    raw_authors = data.get("authors")
    if isinstance(raw_authors, list):
        for entry in raw_authors:
            if isinstance(entry, str) and entry.strip():
                authors.append(entry.strip())
            elif isinstance(entry, dict):
                name = _string(entry.get("name"))
                if not name and isinstance(entry.get("author"), dict):
                    name = _string(entry["author"].get("name"))
                if name:
                    authors.append(name)
            if len(authors) >= 20:
                break

    publishers = _string_list(data.get("publishers"))
    publisher = publishers[0] if publishers else _first_string(data.get("publisher"))
    published_date = _string(data.get("publish_date")) or _string(
        data.get("first_publish_date")
    )
    isbn_10, isbn_13 = _classify_isbn(
        data.get("isbn_13") or data.get("isbn_10") or data.get("isbn")
    )
    if data.get("isbn_10") and not isbn_10:
        isbn_10, _ = _classify_isbn(data.get("isbn_10"))
    if data.get("isbn_13") and not isbn_13:
        _, isbn_13 = _classify_isbn(data.get("isbn_13"))

    language: str | None = None
    raw_languages = data.get("languages")
    if isinstance(raw_languages, list):
        for entry in raw_languages:
            if isinstance(entry, str) and entry.strip():
                language = entry.strip().rsplit("/", 1)[-1]
                break
            if isinstance(entry, dict):
                key = _string(entry.get("key"))
                if key:
                    language = key.rsplit("/", 1)[-1]
                    break
    elif isinstance(raw_languages, str):
        language = raw_languages.strip().rsplit("/", 1)[-1] or None

    cover_url: str | None = None
    covers = data.get("covers")
    if isinstance(covers, list):
        for cover in covers:
            if isinstance(cover, int) and not isinstance(cover, bool) and cover > 0:
                cover_url = f"https://covers.openlibrary.org/b/id/{cover}-M.jpg"
                break
    if cover_url is None:
        cover_url = _cover_url(data)

    subjects = _string_list(data.get("subjects"), limit=30)
    return BookOut(
        provider="open_library",
        provider_id=provider_id,
        title=title,
        authors=authors,
        description=_description(data.get("description")),
        cover_url=cover_url,
        publisher=publisher,
        published_date=published_date,
        isbn_10=isbn_10,
        isbn_13=isbn_13,
        language=language,
        subjects=subjects,
        provider_url=f"https://openlibrary.org/{provider_id}",
        attribution=display_name,
    )


class OpenLibraryProvider(BookProvider):
    name = "open_library"
    display_name = "Open Library"
    attribution = "Open Library API"

    def __init__(
        self,
        *,
        timeout_seconds: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._client = client

    def _request(self, path: str, params: dict[str, Any] | None = None, *, is_detail: bool = False) -> dict[str, Any]:
        url = f"{OPEN_LIBRARY_BASE_URL}{path}"
        if self._client is not None:
            response = request_with_safe_errors(
                self._client,
                "GET",
                url,
                display_name=self.display_name,
                timeout_seconds=self._timeout_seconds,
                params=params or {},
            )
        else:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = request_with_safe_errors(
                    client,
                    "GET",
                    url,
                    display_name=self.display_name,
                    timeout_seconds=self._timeout_seconds,
                    params=params or {},
                )
        handle_http_status(
            response,
            display_name=self.display_name,
            is_detail=is_detail,
            auth_message="Open Library rejected the request. Please try again later.",
        )
        return parse_json_object(response, display_name=self.display_name)

    def search(self, query: str, *, limit: int, offset: int) -> BookSearchPage:
        bounded_limit = max(1, min(limit, 100))
        skip = offset % bounded_limit
        page = offset // bounded_limit + 1
        request_limit = bounded_limit + skip
        data = self._request(
            "/search.json",
            {"q": query, "page": page, "limit": request_limit},
        )
        raw_docs = data.get("docs")
        if not isinstance(raw_docs, list):
            raise ResourceProviderInvalidResponseError(
                "Open Library returned a response that could not be used. Please try again."
            )
        docs = raw_docs[skip : skip + bounded_limit]
        items: list[BookOut] = []
        for raw in docs:
            parsed = parse_open_library_search_doc(
                raw, display_name=self.attribution
            )
            if parsed is not None:
                items.append(parsed)

        num_found = data.get("numFound")
        total = (
            num_found
            if isinstance(num_found, int)
            and not isinstance(num_found, bool)
            and num_found >= 0
            else None
        )
        if total is not None:
            next_offset = (
                offset + bounded_limit if offset + bounded_limit < total else None
            )
        elif len(docs) >= bounded_limit:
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
        provider_id = _normalise_detail_id(book_id)
        data = self._request(f"/{provider_id}.json", is_detail=True)
        return parse_open_library_work(
            data, requested_id=provider_id, display_name=self.attribution
        )
