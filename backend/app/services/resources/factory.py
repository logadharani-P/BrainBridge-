"""Factory functions for book and video resource providers."""

from __future__ import annotations

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import VideoProviderNotConfiguredError
from app.services.resources.google_books import GoogleBooksProvider
from app.services.resources.open_library import OpenLibraryProvider
from app.services.resources.youtube import YouTubeProvider


def create_google_books_provider(
    settings: Settings | None = None, *, client: httpx.Client | None = None
) -> GoogleBooksProvider:
    resolved = settings or get_settings()
    return GoogleBooksProvider(
        api_key=resolved.google_books_api_key,
        timeout_seconds=resolved.resource_http_timeout_seconds,
        client=client,
    )


def create_open_library_provider(
    settings: Settings | None = None, *, client: httpx.Client | None = None
) -> OpenLibraryProvider:
    resolved = settings or get_settings()
    return OpenLibraryProvider(
        timeout_seconds=resolved.resource_http_timeout_seconds,
        client=client,
    )


def create_youtube_provider(
    settings: Settings | None = None, *, client: httpx.Client | None = None
) -> YouTubeProvider:
    resolved = settings or get_settings()
    if not resolved.youtube_api_key.strip():
        raise VideoProviderNotConfiguredError()
    return YouTubeProvider(
        api_key=resolved.youtube_api_key,
        timeout_seconds=resolved.resource_http_timeout_seconds,
        client=client,
    )
