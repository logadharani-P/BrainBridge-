"""Shared HTTP fakes, payload builders and client setup for Phase 3.1 tests.

No test using these helpers performs network I/O. Providers are exercised over
``httpx.MockTransport`` so request parameters, response parsing and error
translation all run for real.
"""

from __future__ import annotations

from typing import Any, Callable

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import (
    get_google_books_provider,
    get_open_library_provider,
    get_optional_youtube_provider,
)
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser
from app.models.profile import Profile, StudentInterest
from app.services.resources.google_books import GoogleBooksProvider
from app.services.resources.open_library import OpenLibraryProvider
from app.services.resources.resilience import ProviderHttpPolicy
from app.services.resources.youtube import YouTubeProvider
from tests.conftest import build_client


def make_resource_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "environment": "test",
        "rate_limit_enabled": True,
        "youtube_api_key": "",
        "google_books_api_key": "",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type,return-value]


def http_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def google_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    api_key: str = "",
    policy: ProviderHttpPolicy | None = None,
) -> GoogleBooksProvider:
    return GoogleBooksProvider(
        api_key=api_key,
        timeout_seconds=5.0,
        client=http_client(handler),
        policy=policy or ProviderHttpPolicy(max_retries=0, quota_cooldown_seconds=0),
    )


def open_library_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    policy: ProviderHttpPolicy | None = None,
) -> OpenLibraryProvider:
    return OpenLibraryProvider(
        timeout_seconds=5.0,
        client=http_client(handler),
        policy=policy or ProviderHttpPolicy(max_retries=0, quota_cooldown_seconds=0),
    )


def youtube_provider(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    api_key: str = "test-youtube-key",
    policy: ProviderHttpPolicy | None = None,
) -> YouTubeProvider:
    return YouTubeProvider(
        api_key=api_key,
        timeout_seconds=5.0,
        client=http_client(handler),
        policy=policy or ProviderHttpPolicy(max_retries=0, quota_cooldown_seconds=0),
    )


def google_volume(
    volume_id: str,
    title: str,
    *,
    authors: list[str] | None = None,
    description: str | None = None,
    publisher: str | None = None,
    published_date: str | None = None,
    categories: list[str] | None = None,
    language: str | None = None,
    isbn_10: str | None = None,
    isbn_13: str | None = None,
    thumbnail: str | None = None,
    provider_url: str | None = None,
) -> dict[str, Any]:
    info: dict[str, Any] = {"title": title}
    if authors is not None:
        info["authors"] = authors
    if description is not None:
        info["description"] = description
    if publisher is not None:
        info["publisher"] = publisher
    if published_date is not None:
        info["publishedDate"] = published_date
    if categories is not None:
        info["categories"] = categories
    if language is not None:
        info["language"] = language
    identifiers: list[dict[str, str]] = []
    if isbn_10 is not None:
        identifiers.append({"type": "ISBN_10", "identifier": isbn_10})
    if isbn_13 is not None:
        identifiers.append({"type": "ISBN_13", "identifier": isbn_13})
    if identifiers:
        info["industryIdentifiers"] = identifiers
    if thumbnail is not None:
        info["imageLinks"] = {"thumbnail": thumbnail}
    if provider_url is not None:
        info["canonicalVolumeLink"] = provider_url
    return {"id": volume_id, "volumeInfo": info}


def open_search_doc(
    key: str,
    title: str,
    *,
    authors: list[str] | None = None,
    publisher: list[str] | None = None,
    first_publish_year: int | None = None,
    isbn: list[str] | None = None,
    language: list[str] | None = None,
    subjects: list[str] | None = None,
    cover_id: int | None = None,
    cover_edition_key: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {"key": key, "title": title}
    if authors is not None:
        doc["author_name"] = authors
    if publisher is not None:
        doc["publisher"] = publisher
    if first_publish_year is not None:
        doc["first_publish_year"] = first_publish_year
    if isbn is not None:
        doc["isbn"] = isbn
    if language is not None:
        doc["language"] = language
    if subjects is not None:
        doc["subject"] = subjects
    if cover_id is not None:
        doc["cover_i"] = cover_id
    if cover_edition_key is not None:
        doc["cover_edition_key"] = cover_edition_key
    if description is not None:
        doc["description"] = description
    return doc


def open_work(
    key: str,
    title: str,
    *,
    authors: list[dict[str, Any]] | None = None,
    description: str | dict[str, Any] | None = None,
    subjects: list[str] | None = None,
    covers: list[int] | None = None,
    publishers: list[str] | None = None,
    publish_date: str | None = None,
    languages: list[dict[str, Any]] | None = None,
    isbn_10: str | None = None,
    isbn_13: str | None = None,
) -> dict[str, Any]:
    work: dict[str, Any] = {"key": key, "title": title}
    if authors is not None:
        work["authors"] = authors
    if description is not None:
        work["description"] = description
    if subjects is not None:
        work["subjects"] = subjects
    if covers is not None:
        work["covers"] = covers
    if publishers is not None:
        work["publishers"] = publishers
    if publish_date is not None:
        work["publish_date"] = publish_date
    if languages is not None:
        work["languages"] = languages
    if isbn_10 is not None:
        work["isbn_10"] = isbn_10
    if isbn_13 is not None:
        work["isbn_13"] = isbn_13
    return work


def youtube_snippet(
    title: str,
    *,
    channel_id: str | None = "UC123",
    channel_title: str | None = "Study Channel",
    description: str | None = "A lesson",
    published_at: str | None = "2024-01-15T10:00:00Z",
    thumbnail_url: str | None = "https://i.ytimg.com/vi/abc/high.jpg",
) -> dict[str, Any]:
    snippet: dict[str, Any] = {"title": title}
    if channel_id is not None:
        snippet["channelId"] = channel_id
    if channel_title is not None:
        snippet["channelTitle"] = channel_title
    if description is not None:
        snippet["description"] = description
    if published_at is not None:
        snippet["publishedAt"] = published_at
    if thumbnail_url is not None:
        snippet["thumbnails"] = {"high": {"url": thumbnail_url}}
    return snippet


def youtube_search_item(
    video_id: str,
    title: str,
    **snippet_kwargs: Any,
) -> dict[str, Any]:
    return {
        "kind": "youtube#searchResult",
        "id": {"kind": "youtube#video", "videoId": video_id},
        "snippet": youtube_snippet(title, **snippet_kwargs),
    }


def youtube_video_item(
    video_id: str,
    title: str,
    *,
    duration: str | None = "PT10M5S",
    **snippet_kwargs: Any,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "kind": "youtube#video",
        "id": video_id,
        "snippet": youtube_snippet(title, **snippet_kwargs),
    }
    if duration is not None:
        item["contentDetails"] = {"duration": duration}
    return item


class ResourceHttp:
    """Configurable in-memory HTTP backend for Google Books/Open Library/YouTube."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.google_items: list[dict[str, Any]] = []
        self.google_total_items: int | None = None
        self.google_volumes: dict[str, dict[str, Any]] = {}
        self.open_docs: list[dict[str, Any]] = []
        self.open_total: int | None = None
        self.open_works: dict[str, dict[str, Any]] = {}
        self.youtube_search_items: list[dict[str, Any]] = []
        self.youtube_video_items: dict[str, dict[str, Any]] = {}
        self.youtube_next_page_token: str | None = None
        self.youtube_total_results: int | None = None
        self.raw_overrides: dict[str, httpx.Response] = {}
        self.error_overrides: dict[str, Exception] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        for prefix, response in self.raw_overrides.items():
            if prefix in path:
                return response
        for prefix, error in self.error_overrides.items():
            if prefix in path:
                raise error

        if path.endswith("/books/v1/volumes"):
            params = request.url.params
            start = int(params.get("startIndex", "0"))
            limit = int(params.get("maxResults", "10"))
            total = (
                self.google_total_items
                if self.google_total_items is not None
                else len(self.google_items)
            )
            body: dict[str, Any] = {"kind": "books#volumes", "totalItems": total}
            page_items = self.google_items[start : start + limit]
            if page_items:
                body["items"] = page_items
            return httpx.Response(200, json=body)
        if "/books/v1/volumes/" in path:
            volume_id = path.split("/books/v1/volumes/", 1)[1]
            volume = self.google_volumes.get(volume_id)
            if volume is None:
                return httpx.Response(404, json={"error": {"code": 404, "message": "Not Found"}})
            return httpx.Response(200, json=volume)
        if path == "/search.json":
            params = request.url.params
            page = int(params.get("page", "1"))
            limit = int(params.get("limit", "10"))
            start = (page - 1) * limit
            total = self.open_total if self.open_total is not None else len(self.open_docs)
            return httpx.Response(
                200,
                json={"numFound": total, "docs": self.open_docs[start : start + limit]},
            )
        if path.startswith("/works/") or path.startswith("/books/"):
            key = path.lstrip("/")
            if key.endswith(".json"):
                key = key[: -len(".json")]
            work = self.open_works.get(key) or self.open_works.get(key.rsplit("/", 1)[-1])
            if work is None:
                return httpx.Response(404, json={"error": "notfound"})
            return httpx.Response(200, json=work)
        if path.endswith("/youtube/v3/search"):
            params = request.url.params
            limit = int(params.get("maxResults", "10"))
            total = (
                self.youtube_total_results
                if self.youtube_total_results is not None
                else len(self.youtube_search_items)
            )
            body: dict[str, Any] = {
                "kind": "youtube#searchListResponse",
                "items": self.youtube_search_items[:limit],
                "pageInfo": {"totalResults": total, "resultsPerPage": limit},
            }
            if self.youtube_next_page_token:
                body["nextPageToken"] = self.youtube_next_page_token
            return httpx.Response(200, json=body)
        if path.endswith("/youtube/v3/videos"):
            params = request.url.params
            ids = [item for item in params.get("id", "").split(",") if item]
            items = [self.youtube_video_items[vid] for vid in ids if vid in self.youtube_video_items]
            return httpx.Response(
                200,
                json={
                    "kind": "youtube#videoListResponse",
                    "items": items,
                    "pageInfo": {"totalResults": len(items)},
                },
            )
        return httpx.Response(404, json={"error": {"code": 404, "message": "unexpected path"}})

    def client(self) -> httpx.Client:
        return http_client(self.handler)

    def providers(self) -> tuple[GoogleBooksProvider, OpenLibraryProvider, YouTubeProvider]:
        client = self.client()
        policy = ProviderHttpPolicy(max_retries=0, quota_cooldown_seconds=0)
        return (
            GoogleBooksProvider(timeout_seconds=5.0, client=client, policy=policy),
            OpenLibraryProvider(timeout_seconds=5.0, client=client, policy=policy),
            YouTubeProvider(
                api_key="test-key", timeout_seconds=5.0, client=client, policy=policy
            ),
        )


_UNSET = object()


def build_resource_client(
    factory: sessionmaker[Session],
    user: AuthenticatedUser | None = None,
    *,
    google_books: Any = _UNSET,
    open_library: Any = _UNSET,
    youtube: Any = _UNSET,
    settings: Settings | None = None,
) -> TestClient:
    client = build_client(factory, user)
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    if google_books is not _UNSET:
        overrides[get_google_books_provider] = lambda: google_books
    if open_library is not _UNSET:
        overrides[get_open_library_provider] = lambda: open_library
    if youtube is not _UNSET:
        overrides[get_optional_youtube_provider] = lambda: youtube
    if settings is not None:
        overrides[get_settings] = lambda: settings
    return client


def seed_profile_with_interests(
    db: Session,
    user_id: str,
    *,
    email: str = "student@example.edu",
    interests: list[str] | None = None,
    programme: str | None = None,
) -> Profile:
    profile = db.scalar(select(Profile).where(Profile.user_id == user_id))
    if profile is None:
        profile = Profile(user_id=user_id, email=email, programme=programme)
        db.add(profile)
        db.flush()
    elif programme is not None:
        profile.programme = programme
    for category in interests or []:
        db.add(StudentInterest(profile_id=profile.id, category=category))
    db.commit()
    db.refresh(profile)
    return profile
