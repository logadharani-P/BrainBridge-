"""Authenticated book/video discovery, saved resources, history and
personalized recommendations endpoints (Phase 3.1)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.api.deps import CurrentProfile, ResourceServiceDep
from app.core.rate_limit import rate_limit
from app.schemas.resources import (
    BookOut,
    BookProvider,
    BookSearchResponse,
    HistoryAction,
    HistoryCreate,
    HistoryListOut,
    HistoryOut,
    MediaType,
    RecommendationsOut,
    ResourceType,
    SaveBookRequest,
    SaveVideoRequest,
    SavedBookOut,
    SavedResourceListOut,
    SavedVideoOut,
    VideoOut,
    VideoSearchResponse,
)

router = APIRouter(prefix="/resources", tags=["resources"])

SEARCH_RATE_LIMIT = 60
DETAIL_RATE_LIMIT = 60
SAVE_RATE_LIMIT = 30
RECOMMENDATION_RATE_LIMIT = 20
HISTORY_RATE_LIMIT = 60


# ---------------------------------------------------------------------------
# Book discovery
# ---------------------------------------------------------------------------


@router.get(
    "/books/search",
    response_model=BookSearchResponse,
    summary="Search books via Google Books or Open Library",
    dependencies=[
        Depends(rate_limit(limit=SEARCH_RATE_LIMIT, window_seconds=60, scope="resources-book-search"))
    ],
)
def search_books(
    profile: CurrentProfile,
    service: ResourceServiceDep,
    q: str = Query(min_length=1, max_length=200, description="Title, author, subject or keyword"),
    provider: BookProvider = Query(default="google_books"),
    limit: int = Query(default=10, ge=1, le=40),
    offset: int = Query(default=0, ge=0),
) -> BookSearchResponse:
    """Search real provider metadata. Provider attribution and pagination are returned."""
    return service.search_books(
        profile,
        query=q,
        provider_name=provider,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/books/{provider}/{book_id:path}",
    response_model=BookOut,
    summary="Fetch one book's details from a provider",
    dependencies=[
        Depends(rate_limit(limit=DETAIL_RATE_LIMIT, window_seconds=60, scope="resources-book-detail"))
    ],
)
def get_book(
    provider: BookProvider,
    profile: CurrentProfile,
    service: ResourceServiceDep,
    book_id: str = Path(min_length=1, max_length=255),
) -> BookOut:
    """Return only metadata reported by the provider; missing fields stay empty/null."""
    return service.get_book(profile, provider_name=provider, book_id=book_id)


@router.post(
    "/books/saved",
    response_model=SavedBookOut,
    status_code=status.HTTP_201_CREATED,
    summary="Save a book to the student's library",
    dependencies=[
        Depends(rate_limit(limit=SAVE_RATE_LIMIT, window_seconds=60, scope="resources-book-save"))
    ],
)
def save_book(
    payload: SaveBookRequest,
    profile: CurrentProfile,
    service: ResourceServiceDep,
) -> SavedBookOut:
    """Fetch authoritative metadata from the provider and store it for this student."""
    return service.save_book(profile, payload)


@router.delete(
    "/books/saved/{saved_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Remove a saved book from the student's library",
    dependencies=[
        Depends(rate_limit(limit=SAVE_RATE_LIMIT, window_seconds=60, scope="resources-book-unsave"))
    ],
)
def unsave_book(
    saved_id: str,
    profile: CurrentProfile,
    service: ResourceServiceDep,
) -> Response:
    service.unsave_book(profile, saved_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Video discovery
# ---------------------------------------------------------------------------


@router.get(
    "/videos/search",
    response_model=VideoSearchResponse,
    summary="Search educational videos via the official YouTube Data API",
    dependencies=[
        Depends(rate_limit(limit=SEARCH_RATE_LIMIT, window_seconds=60, scope="resources-video-search"))
    ],
)
def search_videos(
    profile: CurrentProfile,
    service: ResourceServiceDep,
    q: str = Query(min_length=1, max_length=200, description="Topic or keyword"),
    limit: int = Query(default=10, ge=1, le=50),
    page_token: str | None = Query(default=None, max_length=200),
) -> VideoSearchResponse:
    """Search YouTube Data API only (no scraping) with token pagination."""
    return service.search_videos(
        profile,
        query=q,
        limit=limit,
        page_token=page_token,
    )


@router.post(
    "/videos/saved",
    response_model=SavedVideoOut,
    status_code=status.HTTP_201_CREATED,
    summary="Save a video to the student's library",
    dependencies=[
        Depends(rate_limit(limit=SAVE_RATE_LIMIT, window_seconds=60, scope="resources-video-save"))
    ],
)
def save_video(
    payload: SaveVideoRequest,
    profile: CurrentProfile,
    service: ResourceServiceDep,
) -> SavedVideoOut:
    """Fetch authoritative metadata from YouTube and store it for this student."""
    return service.save_video(profile, payload)


@router.delete(
    "/videos/saved/{saved_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Remove a saved video from the student's library",
    dependencies=[
        Depends(rate_limit(limit=SAVE_RATE_LIMIT, window_seconds=60, scope="resources-video-unsave"))
    ],
)
def unsave_video(
    saved_id: str,
    profile: CurrentProfile,
    service: ResourceServiceDep,
) -> Response:
    service.unsave_video(profile, saved_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/videos/{video_id}",
    response_model=VideoOut,
    summary="Fetch one video's details from the YouTube Data API",
    dependencies=[
        Depends(rate_limit(limit=DETAIL_RATE_LIMIT, window_seconds=60, scope="resources-video-detail"))
    ],
)
def get_video(
    profile: CurrentProfile,
    service: ResourceServiceDep,
    video_id: str = Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
) -> VideoOut:
    return service.get_video(profile, video_id=video_id)


# ---------------------------------------------------------------------------
# Saved resources listing
# ---------------------------------------------------------------------------


@router.get(
    "/saved",
    response_model=SavedResourceListOut,
    summary="List the student's saved books and videos",
)
def list_saved(
    profile: CurrentProfile,
    service: ResourceServiceDep,
    resource_type: ResourceType | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> SavedResourceListOut:
    return service.list_saved(
        profile,
        resource_type=resource_type,
        limit=limit,
        offset=offset,
    )


# ---------------------------------------------------------------------------
# Personalized recommendations
# ---------------------------------------------------------------------------


@router.get(
    "/recommendations",
    response_model=RecommendationsOut,
    summary="Get transparent rule-based recommendations from profile interests",
    dependencies=[
        Depends(
            rate_limit(
                limit=RECOMMENDATION_RATE_LIMIT,
                window_seconds=60,
                scope="resources-recommendations",
            )
        )
    ],
)
def recommendations(
    profile: CurrentProfile,
    service: ResourceServiceDep,
    media_type: MediaType = Query(default="all"),
    book_provider: BookProvider = Query(default="google_books"),
    limit: int = Query(default=10, ge=1, le=25),
) -> RecommendationsOut:
    """Rank provider results using only real profile interests/programme and metadata.

    Each returned item includes its score, matched interests, matched metadata
    terms and a human-readable reason.
    """
    return service.recommendations(
        profile,
        media_type=media_type,
        limit=limit,
        book_provider_name=book_provider,
    )


# ---------------------------------------------------------------------------
# Resource history
# ---------------------------------------------------------------------------


@router.get(
    "/history",
    response_model=HistoryListOut,
    summary="List the student's resource interaction history",
)
def list_history(
    profile: CurrentProfile,
    service: ResourceServiceDep,
    resource_type: ResourceType | None = Query(default=None),
    action: HistoryAction | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> HistoryListOut:
    return service.list_history(
        profile,
        resource_type=resource_type,
        action=action,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/history",
    response_model=HistoryOut,
    status_code=status.HTTP_201_CREATED,
    summary="Record a search or detail-view interaction",
    dependencies=[
        Depends(rate_limit(limit=HISTORY_RATE_LIMIT, window_seconds=60, scope="resources-history"))
    ],
)
def record_history(
    payload: HistoryCreate,
    profile: CurrentProfile,
    service: ResourceServiceDep,
) -> HistoryOut:
    """Record a real client-side search or view event for the current student."""
    return service.record_history(profile, payload)
