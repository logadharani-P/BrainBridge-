"""Educational resource discovery providers and service."""

from app.services.resources.base import BookProvider, VideoProvider
from app.services.resources.factory import (
    create_google_books_provider,
    create_open_library_provider,
    create_youtube_provider,
)
from app.services.resources.google_books import GoogleBooksProvider
from app.services.resources.open_library import OpenLibraryProvider
from app.services.resources.service import ResourceService
from app.services.resources.youtube import YouTubeProvider

__all__ = [
    "BookProvider",
    "VideoProvider",
    "GoogleBooksProvider",
    "OpenLibraryProvider",
    "YouTubeProvider",
    "ResourceService",
    "create_google_books_provider",
    "create_open_library_provider",
    "create_youtube_provider",
]
