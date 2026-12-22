"""Resource discovery, saved resources, history and personalization logic.

All saved-resource and history reads/writes are scoped through the authenticated
student's profile id. Another student's saved item is reported as 404 so its
existence is not disclosed. Recommendations are computed only from real profile
interests/programme and provider metadata; nothing is fabricated.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    AppError,
    DuplicateSavedResourceError,
    InvalidResourceProviderError,
    InvalidResourceQueryError,
    NotFoundError,
    ResourceProviderAuthenticationError,
    ResourceProviderRateLimitError,
    ResourceProviderTimeoutError,
    ResourceProviderUnavailableError,
    VideoProviderNotConfiguredError,
)
from app.models.profile import Profile, StudentInterest
from app.models.resource import ResourceHistory, SavedBook, SavedVideo
from app.schemas.resources import (
    BOOK_PROVIDER_NAMES,
    BOOK_PROVIDERS,
    VIDEO_PROVIDERS,
    BookOut,
    BookSearchResponse,
    HistoryCreate,
    HistoryListOut,
    HistoryOut,
    MediaType,
    RecommendationActivityOut,
    RecommendationsOut,
    RecommendedBookOut,
    RecommendedVideoOut,
    ResourceType,
    SaveBookRequest,
    SaveVideoRequest,
    SavedBookOut,
    SavedResourceListOut,
    SavedVideoOut,
    VideoOut,
    VideoSearchResponse,
)
from app.services.resources.base import BookProvider, VideoProvider
from app.services.resources.factory import (
    create_google_books_provider,
    create_open_library_provider,
    create_youtube_provider,
)

logger = logging.getLogger("brainbridge.resources.service")

_BOOK_FALLBACK_ERRORS = (
    ResourceProviderAuthenticationError,
    ResourceProviderRateLimitError,
    ResourceProviderTimeoutError,
    ResourceProviderUnavailableError,
)

MAX_BOOK_SEARCH_LIMIT = 40
MAX_VIDEO_SEARCH_LIMIT = 50
MAX_LIST_PAGE_SIZE = 50
MAX_RECOMMENDATION_LIMIT = 25
MAX_RECOMMENDATION_QUERIES = 3
MAX_SEARCH_SIGNALS = 3
MAX_SAVED_SIGNALS_PER_TYPE = 3
MAX_VIEWED_SIGNALS_PER_TYPE = 2
MAX_RECENT_HISTORY_ROWS = 80
MAX_TOPIC_TOKENS = 8
MAX_ACTIVITY_SOURCE_SCORE = 1.5
MAX_TOTAL_ACTIVITY_SCORE = 4.0
MAX_RECURRING_BONUS = 0.6
MAX_DIVERSITY_PENALTY = 0.7
SAVED_SIGNAL_WEIGHT = 0.8
SEARCHED_SIGNAL_WEIGHT = 0.6
VIEWED_SIGNAL_WEIGHT = 0.5
RECURRING_TOPIC_BONUS = 0.3
PREVIOUSLY_VIEWED_PENALTY = 1.0
DIVERSITY_PENALTY = 0.35

_UNSET = object()
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOP_WORDS = {"a", "an", "and", "for", "in", "of", "the", "to", "with"}
_GENERIC_TOPIC_WORDS = {
    "basics",
    "beginner",
    "beginners",
    "book",
    "complete",
    "course",
    "edition",
    "essential",
    "essentials",
    "from",
    "guide",
    "handbook",
    "how",
    "introduction",
    "learn",
    "learning",
    "lesson",
    "manual",
    "primer",
    "student",
    "students",
    "study",
    "that",
    "this",
    "tutorial",
    "using",
    "video",
    "what",
    "you",
    "your",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean_query(query: str) -> str:
    cleaned = " ".join(query.split())
    if not cleaned:
        raise InvalidResourceQueryError()
    if len(cleaned) > 200:
        raise InvalidResourceQueryError("The search query is too long.")
    return cleaned


def _tokens(text: str) -> list[str]:
    seen: list[str] = []
    for token in _TOKEN_RE.findall(text.casefold()):
        if len(token) < 2 or token in _STOP_WORDS:
            continue
        if token not in seen:
            seen.append(token)
    return seen


def _activity_tokens(text: str) -> list[str]:
    """Topical tokens from real activity text, bounded and minus filler words."""
    result: list[str] = []
    for token in _tokens(text):
        if token in _GENERIC_TOPIC_WORDS:
            continue
        result.append(token)
        if len(result) >= MAX_TOPIC_TOKENS:
            break
    return result


def _contains(text: str, token: str) -> bool:
    if not text or not token:
        return False
    return (
        re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text) is not None
    )


def _dedupe(values: Iterable[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return seen


@dataclass(frozen=True)
class _ActivitySource:
    """A real piece of the student's activity used for transparent ranking.

    Saved resources and viewed resources contribute metadata topics; explicit
    search history contributes the searched query text. Weights are capped per
    source so one resource or query cannot dominate the ranking.
    """

    kind: str
    label: str
    topics: str
    weight: float
    resource_type: str | None = None
    provider: str | None = None
    provider_id: str | None = None

    def basis_label(self) -> str:
        return f"{self.kind}: {self.label}"

    def activity_out(self) -> RecommendationActivityOut:
        return RecommendationActivityOut(
            kind=self.kind,  # type: ignore[arg-type]
            label=self.label,
            resource_type=self.resource_type,  # type: ignore[arg-type]
            provider=self.provider,
            provider_id=self.provider_id,
        )


@dataclass
class _MetadataScore:
    interest_score: float
    programme_score: float
    activity_score: float
    recurring_bonus: float
    matched_interests: list[str]
    matched_activity: list[str]
    matched_terms: list[str]
    recurring_terms: list[str]
    programme_matched: bool


def _score_resource(
    *,
    title: str,
    description: str,
    subjects: str,
    people: str,
    interests: list[str],
    programme_tokens: list[str],
    activity_sources: list[_ActivitySource] | None = None,
) -> _MetadataScore:
    """Transparent rule-based score from literal metadata matches.

    Interest terms keep their original weights. Each activity source (search
    query, saved resource or viewed resource) adds a bounded score from literal
    phrase/token matches. Tokens appearing in at least two distinct activity
    sources provide a small recurring-topic bonus. Nothing is inferred beyond
    literal matches in provider metadata and stored profile/activity records.
    """
    title_text = title.casefold()
    description_text = description.casefold()
    subjects_text = subjects.casefold()
    people_text = people.casefold()

    interest_score = 0.0
    programme_score = 0.0
    matched_interests: list[str] = []
    matched_terms: list[str] = []

    for category in interests:
        category_interest_matched = False
        phrase = category.casefold().strip()
        if phrase and (
            _contains(title_text, phrase)
            or _contains(subjects_text, phrase)
            or _contains(description_text, phrase)
        ):
            interest_score += 1.0
            matched_terms.append(f"phrase: {category}")
            category_interest_matched = True
        for token in _tokens(category):
            token_matched = False
            if _contains(title_text, token):
                interest_score += 1.5
                matched_terms.append(f"title: {token}")
                token_matched = True
            if _contains(subjects_text, token):
                interest_score += 1.5
                matched_terms.append(f"subjects: {token}")
                token_matched = True
            if _contains(description_text, token):
                interest_score += 0.5
                matched_terms.append(f"description: {token}")
                token_matched = True
            if _contains(people_text, token):
                interest_score += 0.25
                matched_terms.append(f"metadata: {token}")
                token_matched = True
            if token_matched:
                category_interest_matched = True
        if category_interest_matched:
            matched_interests.append(category)

    programme_matched = False
    for token in programme_tokens:
        if _contains(title_text, token) or _contains(subjects_text, token):
            programme_score += 0.5
            matched_terms.append(f"programme: {token}")
            programme_matched = True
        elif _contains(description_text, token):
            programme_score += 0.25
            matched_terms.append(f"programme: {token}")
            programme_matched = True

    activity_score = 0.0
    matched_activity: list[str] = []
    token_source_counts: dict[str, int] = {}
    for source in activity_sources or []:
        tokens = _activity_tokens(source.topics)
        if not tokens:
            continue
        for token in set(tokens):
            token_source_counts[token] = token_source_counts.get(token, 0) + 1

        raw = 0.0
        source_matched = False
        label = source.label.casefold().strip()
        if label and (
            _contains(title_text, label)
            or _contains(subjects_text, label)
            or _contains(description_text, label)
        ):
            raw += 0.5
            matched_terms.append(f"{source.kind} phrase: {source.label}")
            source_matched = True
        for token in tokens:
            if _contains(title_text, token):
                raw += 0.75
                matched_terms.append(f"{source.kind} title: {token}")
                source_matched = True
            if _contains(subjects_text, token):
                raw += 0.75
                matched_terms.append(f"{source.kind} subjects: {token}")
                source_matched = True
            if _contains(description_text, token):
                raw += 0.25
                matched_terms.append(f"{source.kind} description: {token}")
                source_matched = True
            if _contains(people_text, token):
                raw += 0.1
                matched_terms.append(f"{source.kind} metadata: {token}")
                source_matched = True
        if source_matched:
            activity_score = min(
                activity_score + min(raw * source.weight, MAX_ACTIVITY_SOURCE_SCORE),
                MAX_TOTAL_ACTIVITY_SCORE,
            )
            label_text = source.basis_label()
            if label_text not in matched_activity:
                matched_activity.append(label_text)

    recurring_terms: list[str] = []
    recurring_bonus = 0.0
    for token, count in token_source_counts.items():
        if count < 2 or recurring_bonus >= MAX_RECURRING_BONUS:
            continue
        if _contains(title_text, token) or _contains(subjects_text, token):
            recurring_terms.append(token)
            recurring_bonus = min(
                recurring_bonus + RECURRING_TOPIC_BONUS, MAX_RECURRING_BONUS
            )
            matched_terms.append(f"recurring topic: {token}")

    return _MetadataScore(
        interest_score=round(interest_score, 2),
        programme_score=round(programme_score, 2),
        activity_score=round(activity_score, 2),
        recurring_bonus=round(recurring_bonus, 2),
        matched_interests=matched_interests,
        matched_activity=matched_activity,
        matched_terms=_dedupe(matched_terms),
        recurring_terms=_dedupe(recurring_terms),
        programme_matched=programme_matched,
    )


def _reason(
    matched_interests: list[str],
    matched_terms: list[str],
    programme_matched: bool,
    *,
    matched_activity: list[str] | None = None,
    recurring_terms: list[str] | None = None,
    previously_viewed: bool = False,
) -> str:
    parts: list[str] = []
    if matched_interests:
        parts.append("Matches your interests: " + ", ".join(matched_interests))
    if programme_matched:
        parts.append("Matches your programme")
    if matched_activity:
        parts.append("Related to your activity: " + ", ".join(matched_activity[:4]))
    if recurring_terms:
        parts.append(
            "Recurring topic in your activity: " + ", ".join(recurring_terms[:4])
        )
    if matched_terms:
        parts.append("Matched metadata: " + ", ".join(matched_terms[:6]))
    if previously_viewed:
        parts.append("Previously viewed, so ranked lower")
    if not parts:
        return "Returned by a provider search for your profile data, with no direct metadata match."
    return ". ".join(parts)


def _topics_text(
    title: str, subjects: Iterable[str] | None, description: str | None
) -> str:
    return " ".join(
        [title, " ".join(subjects or ()), (description or "")[:240]]
    ).strip()


def _rank_candidates(
    candidates: list[dict[str, Any]], *, limit: int
) -> list[dict[str, Any]]:
    """Select the top candidates with a small, documented topic-diversity penalty.

    Candidates whose title keywords overlap with an already selected item take
    a penalty of 0.35 per overlapping selected item (capped at 0.7). This keeps
    relevant alternatives from being buried behind several near-identical
    topics without changing the base scoring weights.
    """
    remaining = list(candidates)
    selected: list[dict[str, Any]] = []
    for _ in range(limit):
        if not remaining:
            break
        best_index = 0
        best_key: tuple[float, float, tuple[str, str]] | None = None
        best_penalty = 0.0
        for index, candidate in enumerate(remaining):
            shared = 0
            candidate_tokens = candidate["title_tokens"]
            if candidate_tokens:
                for chosen in selected:
                    if chosen["title_tokens"] and (
                        candidate_tokens & chosen["title_tokens"]
                    ):
                        shared += 1
                        if shared >= 2:
                            break
            max_penalty = max(0.0, round(candidate["base_score"] - 0.01, 2))
            penalty = round(
                min(DIVERSITY_PENALTY * shared, MAX_DIVERSITY_PENALTY, max_penalty),
                2,
            )
            effective = round(candidate["base_score"] - penalty, 2)
            item = candidate["item"]
            tie_key = (item.title.casefold(), item.provider_id)
            key = (effective, candidate["base_score"], tie_key)
            better = best_key is None
            if best_key is not None:
                if effective != best_key[0]:
                    better = effective > best_key[0]
                elif candidate["base_score"] != best_key[1]:
                    better = candidate["base_score"] > best_key[1]
                else:
                    better = tie_key < best_key[2]
            if better:
                best_key = key
                best_index = index
                best_penalty = penalty
        chosen = remaining.pop(best_index)
        chosen["final_score"] = round(chosen["base_score"] - best_penalty, 2)
        chosen["breakdown"]["diversity_penalty"] = -best_penalty
        selected.append(chosen)
    return selected


class ResourceService:
    def __init__(
        self,
        db: Session,
        settings: Settings | None = None,
        *,
        book_providers: dict[str, BookProvider] | None = None,
        video_provider: VideoProvider | None | object = _UNSET,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self._book_providers = book_providers
        self._video_provider = video_provider

    # ------------------------------------------------------------------
    # Provider resolution
    # ------------------------------------------------------------------

    def _book_provider(self, provider_name: str) -> BookProvider:
        if provider_name not in BOOK_PROVIDERS:
            raise InvalidResourceProviderError()
        if self._book_providers is not None and provider_name in self._book_providers:
            return self._book_providers[provider_name]
        if provider_name == "google_books":
            return create_google_books_provider(self.settings)
        return create_open_library_provider(self.settings)

    @staticmethod
    def _fallback_reason(exc: AppError) -> str:
        if isinstance(exc, ResourceProviderRateLimitError):
            return "quota_or_rate_limit"
        if isinstance(exc, ResourceProviderAuthenticationError):
            return "authentication_failed"
        if isinstance(exc, ResourceProviderTimeoutError):
            return "timeout"
        return "provider_unavailable"

    def _can_fallback_to_open_library(
        self, provider: BookProvider, exc: AppError
    ) -> bool:
        return provider.name == "google_books" and isinstance(
            exc, _BOOK_FALLBACK_ERRORS
        )

    def _search_with_open_library_fallback(
        self,
        provider: BookProvider,
        exc: AppError,
        *,
        query: str,
        limit: int,
        offset: int,
    ) -> tuple[BookProvider, Any, str]:
        """Use Open Library only when Google Books fails and OL returns items.

        Returning an empty fallback page would hide a real provider failure and
        mislead the student into thinking nothing exists, so the original safe
        error is re-raised in that case.
        """
        if not self._can_fallback_to_open_library(provider, exc):
            raise exc
        logger.warning(
            "Google Books search failed (%s); trying Open Library fallback.",
            exc.code,
        )
        fallback = self._book_provider("open_library")
        try:
            page = fallback.search(query, limit=limit, offset=offset)
        except AppError:
            raise exc from None
        if not page.items:
            raise exc
        return fallback, page, self._fallback_reason(exc)

    def _get_book_with_open_library_fallback(
        self, provider_name: str, book_id: str
    ) -> BookOut:
        provider = self._book_provider(provider_name)
        try:
            return provider.get(book_id)
        except AppError as exc:
            if not self._can_fallback_to_open_library(provider, exc):
                raise
            logger.warning(
                "Google Books detail failed (%s); trying Open Library fallback.",
                exc.code,
            )
            fallback = self._book_provider("open_library")
            try:
                return fallback.get(book_id)
            except AppError:
                raise exc from None

    def _require_video_provider(self) -> VideoProvider:
        if self._video_provider is _UNSET:
            return create_youtube_provider(self.settings)
        if self._video_provider is None:
            raise VideoProviderNotConfiguredError()
        return self._video_provider  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Book discovery
    # ------------------------------------------------------------------

    def search_books(
        self,
        profile: Profile,
        *,
        query: str,
        provider_name: str,
        limit: int = 10,
        offset: int = 0,
    ) -> BookSearchResponse:
        cleaned = _clean_query(query)
        bounded_limit = max(1, min(limit, MAX_BOOK_SEARCH_LIMIT))
        bounded_offset = max(0, offset)
        provider = self._book_provider(provider_name)
        fallback_from: str | None = None
        fallback_reason: str | None = None
        try:
            page = provider.search(cleaned, limit=bounded_limit, offset=bounded_offset)
        except AppError as exc:
            provider, page, fallback_reason = self._search_with_open_library_fallback(
                provider,
                exc,
                query=cleaned,
                limit=bounded_limit,
                offset=bounded_offset,
            )
            fallback_from = "google_books"
        self._record_history(
            profile.id,
            resource_type="book",
            provider=provider.name,
            action="searched",
            query=cleaned,
        )
        self.db.commit()
        return BookSearchResponse(
            query=cleaned,
            fallback_from=fallback_from,
            fallback_reason=fallback_reason,
            **page.model_dump(),
        )

    def get_book(self, profile: Profile, *, provider_name: str, book_id: str) -> BookOut:
        book = self._get_book_with_open_library_fallback(provider_name, book_id)
        self._record_history(
            profile.id,
            resource_type="book",
            provider=book.provider,
            provider_id=book.provider_id,
            action="viewed",
        )
        self.db.commit()
        return book

    # ------------------------------------------------------------------
    # Video discovery
    # ------------------------------------------------------------------

    def search_videos(
        self,
        profile: Profile,
        *,
        query: str,
        limit: int = 10,
        page_token: str | None = None,
    ) -> VideoSearchResponse:
        cleaned = _clean_query(query)
        bounded_limit = max(1, min(limit, MAX_VIDEO_SEARCH_LIMIT))
        token = page_token.strip() if isinstance(page_token, str) else None
        token = token or None
        provider = self._require_video_provider()
        page = provider.search(cleaned, limit=bounded_limit, page_token=token)
        self._record_history(
            profile.id,
            resource_type="video",
            provider=provider.name,
            action="searched",
            query=cleaned,
        )
        self.db.commit()
        return VideoSearchResponse(query=cleaned, **page.model_dump())

    def get_video(self, profile: Profile, *, video_id: str) -> VideoOut:
        provider = self._require_video_provider()
        video = provider.get(video_id)
        self._record_history(
            profile.id,
            resource_type="video",
            provider=provider.name,
            provider_id=video.provider_id,
            action="viewed",
        )
        self.db.commit()
        return video

    # ------------------------------------------------------------------
    # Saved resources
    # ------------------------------------------------------------------

    def save_book(self, profile: Profile, payload: SaveBookRequest) -> SavedBookOut:
        book = self._get_book_with_open_library_fallback(
            payload.provider, payload.provider_id
        )
        existing = self.db.scalar(
            select(SavedBook.id).where(
                SavedBook.profile_id == profile.id,
                SavedBook.provider == book.provider,
                SavedBook.provider_id == book.provider_id,
            )
        )
        if existing is not None:
            raise DuplicateSavedResourceError("This book is already saved.")

        saved = SavedBook(
            profile_id=profile.id,
            provider=book.provider,
            provider_id=book.provider_id,
            title=book.title,
            authors=list(book.authors) or None,
            description=book.description,
            cover_url=book.cover_url,
            publisher=book.publisher,
            published_date=book.published_date,
            isbn_10=book.isbn_10,
            isbn_13=book.isbn_13,
            language=book.language,
            subjects=list(book.subjects) or None,
            provider_url=book.provider_url,
        )
        self.db.add(saved)
        self._record_history(
            profile.id,
            resource_type="book",
            provider=book.provider,
            provider_id=book.provider_id,
            action="saved",
        )
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise DuplicateSavedResourceError("This book is already saved.") from None
        self.db.refresh(saved)
        return SavedBookOut.model_validate(saved)

    def unsave_book(self, profile: Profile, saved_id: str) -> None:
        saved = self.db.scalar(
            select(SavedBook).where(
                SavedBook.id == saved_id,
                SavedBook.profile_id == profile.id,
            )
        )
        if saved is None:
            raise NotFoundError("Saved book not found.", code="saved_resource_not_found")
        provider_name = saved.provider
        provider_id = saved.provider_id
        self.db.delete(saved)
        self._record_history(
            profile.id,
            resource_type="book",
            provider=provider_name,
            provider_id=provider_id,
            action="unsaved",
        )
        self.db.commit()

    def save_video(self, profile: Profile, payload: SaveVideoRequest) -> SavedVideoOut:
        provider = self._require_video_provider()
        video = provider.get(payload.video_id)
        existing = self.db.scalar(
            select(SavedVideo.id).where(
                SavedVideo.profile_id == profile.id,
                SavedVideo.provider == video.provider,
                SavedVideo.provider_id == video.provider_id,
            )
        )
        if existing is not None:
            raise DuplicateSavedResourceError("This video is already saved.")

        saved = SavedVideo(
            profile_id=profile.id,
            provider=video.provider,
            provider_id=video.provider_id,
            title=video.title,
            description=video.description,
            channel_id=video.channel_id,
            channel_title=video.channel_title,
            channel_url=video.channel_url,
            thumbnail_url=video.thumbnail_url,
            published_at=video.published_at,
            duration_iso8601=video.duration_iso8601,
            duration_seconds=video.duration_seconds,
            video_url=video.video_url,
        )
        self.db.add(saved)
        self._record_history(
            profile.id,
            resource_type="video",
            provider=video.provider,
            provider_id=video.provider_id,
            action="saved",
        )
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise DuplicateSavedResourceError("This video is already saved.") from None
        self.db.refresh(saved)
        return SavedVideoOut.model_validate(saved)

    def unsave_video(self, profile: Profile, saved_id: str) -> None:
        saved = self.db.scalar(
            select(SavedVideo).where(
                SavedVideo.id == saved_id,
                SavedVideo.profile_id == profile.id,
            )
        )
        if saved is None:
            raise NotFoundError("Saved video not found.", code="saved_resource_not_found")
        provider_name = saved.provider
        provider_id = saved.provider_id
        self.db.delete(saved)
        self._record_history(
            profile.id,
            resource_type="video",
            provider=provider_name,
            provider_id=provider_id,
            action="unsaved",
        )
        self.db.commit()

    def list_saved(
        self,
        profile: Profile,
        *,
        resource_type: ResourceType | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> SavedResourceListOut:
        bounded_limit = max(1, min(limit, MAX_LIST_PAGE_SIZE))
        bounded_offset = max(0, offset)

        entries: list[tuple[str, Any]] = []
        if resource_type in (None, "book"):
            books = self.db.scalars(
                select(SavedBook)
                .where(SavedBook.profile_id == profile.id)
                .order_by(SavedBook.created_at.desc(), SavedBook.id.desc())
            ).all()
            for book in books:
                entries.append(
                    (
                        f"{book.created_at.isoformat()}:{book.id}",
                        SavedBookOut.model_validate(book),
                    )
                )
        if resource_type in (None, "video"):
            videos = self.db.scalars(
                select(SavedVideo)
                .where(SavedVideo.profile_id == profile.id)
                .order_by(SavedVideo.created_at.desc(), SavedVideo.id.desc())
            ).all()
            for video in videos:
                entries.append(
                    (
                        f"{video.created_at.isoformat()}:{video.id}",
                        SavedVideoOut.model_validate(video),
                    )
                )

        entries.sort(key=lambda pair: pair[0], reverse=True)
        total = len(entries)
        page = entries[bounded_offset : bounded_offset + bounded_limit]
        return SavedResourceListOut(
            items=[item for _, item in page],
            total=total,
            limit=bounded_limit,
            offset=bounded_offset,
        )

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------

    def record_history(self, profile: Profile, payload: HistoryCreate) -> HistoryOut:
        self._validate_history_provider(payload.resource_type, payload.provider)
        entry = self._record_history(
            profile.id,
            resource_type=payload.resource_type,
            provider=payload.provider,
            provider_id=payload.provider_id,
            action=payload.action,
            query=payload.query,
        )
        self.db.commit()
        self.db.refresh(entry)
        return HistoryOut.model_validate(entry)

    def list_history(
        self,
        profile: Profile,
        *,
        resource_type: ResourceType | None = None,
        action: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> HistoryListOut:
        bounded_limit = max(1, min(limit, MAX_LIST_PAGE_SIZE))
        bounded_offset = max(0, offset)
        filters = [ResourceHistory.profile_id == profile.id]
        if resource_type:
            filters.append(ResourceHistory.resource_type == resource_type)
        if action:
            filters.append(ResourceHistory.action == action)

        total = int(
            self.db.scalar(select(func.count(ResourceHistory.id)).where(*filters)) or 0
        )
        rows = self.db.scalars(
            select(ResourceHistory)
            .where(*filters)
            .order_by(ResourceHistory.created_at.desc(), ResourceHistory.id.desc())
            .limit(bounded_limit)
            .offset(bounded_offset)
        ).all()
        return HistoryListOut(
            items=[HistoryOut.model_validate(row) for row in rows],
            total=total,
            limit=bounded_limit,
            offset=bounded_offset,
        )

    # ------------------------------------------------------------------
    # Personalized recommendations
    # ------------------------------------------------------------------

    def _load_activity(
        self, profile: Profile, media_type: MediaType
    ) -> tuple[
        list[_ActivitySource],
        list[RecommendationActivityOut],
        set[tuple[str, str]],
        set[tuple[str, str]],
    ]:
        """Load real, owner-scoped activity signals for personalization.

        Saved resource snapshots and search queries require no external calls.
        Viewed resource metadata is fetched from the same providers for at most
        a few recent items; a provider failure simply drops that signal instead
        of inventing metadata or failing the recommendation request.
        """
        activity_sources: list[_ActivitySource] = []
        activity_items: list[RecommendationActivityOut] = []
        seen_sources: set[tuple[str, str, str, str]] = set()

        def add_source(
            kind: str,
            label: str,
            topics: str,
            *,
            weight: float,
            resource_type: str | None,
            provider: str | None,
            provider_id: str | None,
        ) -> None:
            cleaned_label = " ".join((label or "").split())[:200]
            if not cleaned_label:
                return
            dedupe_key = (
                kind,
                (provider or "").casefold(),
                (provider_id or "").casefold(),
                cleaned_label.casefold(),
            )
            if dedupe_key in seen_sources:
                return
            seen_sources.add(dedupe_key)
            source = _ActivitySource(
                kind=kind,
                label=cleaned_label,
                topics=topics,
                weight=weight,
                resource_type=resource_type,
                provider=provider,
                provider_id=provider_id,
            )
            activity_sources.append(source)
            activity_items.append(source.activity_out())

        saved_keys: set[tuple[str, str]] = {
            (row[0], row[1])
            for row in self.db.execute(
                select(SavedBook.provider, SavedBook.provider_id).where(
                    SavedBook.profile_id == profile.id
                )
            ).all()
        }
        saved_keys.update(
            (row[0], row[1])
            for row in self.db.execute(
                select(SavedVideo.provider, SavedVideo.provider_id).where(
                    SavedVideo.profile_id == profile.id
                )
            ).all()
        )

        saved_books = self.db.scalars(
            select(SavedBook)
            .where(SavedBook.profile_id == profile.id)
            .order_by(SavedBook.created_at.desc(), SavedBook.id.desc())
            .limit(MAX_SAVED_SIGNALS_PER_TYPE)
        ).all()
        for book in saved_books:
            add_source(
                "saved",
                book.title,
                _topics_text(book.title, book.subjects, book.description),
                weight=SAVED_SIGNAL_WEIGHT,
                resource_type="book",
                provider=book.provider,
                provider_id=book.provider_id,
            )

        saved_videos = self.db.scalars(
            select(SavedVideo)
            .where(SavedVideo.profile_id == profile.id)
            .order_by(SavedVideo.created_at.desc(), SavedVideo.id.desc())
            .limit(MAX_SAVED_SIGNALS_PER_TYPE)
        ).all()
        for video in saved_videos:
            add_source(
                "saved",
                video.title,
                _topics_text(video.title, None, video.description),
                weight=SAVED_SIGNAL_WEIGHT,
                resource_type="video",
                provider=video.provider,
                provider_id=video.provider_id,
            )

        history_rows = self.db.scalars(
            select(ResourceHistory)
            .where(
                ResourceHistory.profile_id == profile.id,
                ResourceHistory.action.in_(("searched", "viewed")),
            )
            .order_by(ResourceHistory.created_at.desc(), ResourceHistory.id.desc())
            .limit(MAX_RECENT_HISTORY_ROWS)
        ).all()

        viewed_keys: set[tuple[str, str]] = set()
        viewed_ordered: list[ResourceHistory] = []
        viewed_seen: set[tuple[str, str, str]] = set()
        seen_queries: set[str] = set()
        search_signal_count = 0
        for row in history_rows:
            if row.action == "searched":
                cleaned_query = " ".join((row.query or "").split())[:200]
                if not cleaned_query:
                    continue
                query_key = cleaned_query.casefold()
                if query_key in seen_queries or search_signal_count >= MAX_SEARCH_SIGNALS:
                    continue
                seen_queries.add(query_key)
                search_signal_count += 1
                add_source(
                    "searched",
                    cleaned_query,
                    cleaned_query,
                    weight=SEARCHED_SIGNAL_WEIGHT,
                    resource_type=row.resource_type,
                    provider=row.provider,
                    provider_id=None,
                )
            elif row.action == "viewed" and row.provider_id:
                viewed_keys.add((row.provider, row.provider_id))
                dedupe_key = (row.resource_type, row.provider, row.provider_id)
                if dedupe_key not in viewed_seen:
                    viewed_seen.add(dedupe_key)
                    viewed_ordered.append(row)

        if media_type in ("all", "books"):
            viewed_books = [
                row for row in viewed_ordered if row.resource_type == "book"
            ][:MAX_VIEWED_SIGNALS_PER_TYPE]
            for row in viewed_books:
                provider_id = row.provider_id
                if not provider_id or (row.provider, provider_id) in saved_keys:
                    continue
                try:
                    book = self._book_provider(row.provider).get(provider_id)
                except AppError:
                    continue
                add_source(
                    "viewed",
                    book.title,
                    _topics_text(book.title, book.subjects, book.description),
                    weight=VIEWED_SIGNAL_WEIGHT,
                    resource_type="book",
                    provider=book.provider,
                    provider_id=book.provider_id,
                )

        if media_type in ("all", "videos"):
            viewed_videos = [
                row for row in viewed_ordered if row.resource_type == "video"
            ][:MAX_VIEWED_SIGNALS_PER_TYPE]
            for row in viewed_videos:
                provider_id = row.provider_id
                if not provider_id or (row.provider, provider_id) in saved_keys:
                    continue
                try:
                    video = self._require_video_provider().get(provider_id)
                except AppError:
                    continue
                add_source(
                    "viewed",
                    video.title,
                    _topics_text(video.title, None, video.description),
                    weight=VIEWED_SIGNAL_WEIGHT,
                    resource_type="video",
                    provider=video.provider,
                    provider_id=video.provider_id,
                )

        return activity_sources, activity_items, saved_keys, viewed_keys

    def recommendations(
        self,
        profile: Profile,
        *,
        media_type: MediaType = "all",
        limit: int = 10,
        book_provider_name: str = "google_books",
    ) -> RecommendationsOut:
        if media_type not in ("all", "books", "videos"):
            raise InvalidResourceProviderError("Unsupported recommendation media type.")
        bounded_limit = max(1, min(limit, MAX_RECOMMENDATION_LIMIT))

        book_provider: BookProvider | None = None
        video_provider: VideoProvider | None = None
        if media_type in ("all", "books"):
            book_provider = self._book_provider(book_provider_name)
        if media_type in ("all", "videos"):
            video_provider = self._require_video_provider()

        interest_rows = self.db.scalars(
            select(StudentInterest)
            .where(StudentInterest.profile_id == profile.id)
            .order_by(StudentInterest.created_at.asc(), StudentInterest.id.asc())
        ).all()
        interests = sorted(_dedupe(row.category for row in interest_rows))
        programme = " ".join((profile.programme or "").split())

        (
            activity_sources,
            activity_items,
            saved_keys,
            viewed_keys,
        ) = self._load_activity(profile, media_type)

        basis: list[str] = []
        queries: list[str] = []
        if interests:
            queries = list(interests[:MAX_RECOMMENDATION_QUERIES])
            basis = [f"interest: {category}" for category in queries]
        elif programme:
            queries = [programme]
            basis = [f"programme: {programme}"]

        if not queries and not activity_sources:
            return RecommendationsOut(
                media_type=media_type,
                limit=bounded_limit,
                interests=[],
                basis=[],
                activity=[],
                books=[],
                videos=[],
                message=(
                    "Add learning interests or a programme to your profile to get "
                    "personalized recommendations."
                ),
            )

        seen_queries = {query.casefold() for query in queries}
        for source in activity_sources:
            if len(queries) >= MAX_RECOMMENDATION_QUERIES:
                break
            candidate_query = " ".join(source.label.split())[:200]
            if not candidate_query:
                continue
            query_key = candidate_query.casefold()
            if query_key in seen_queries:
                continue
            seen_queries.add(query_key)
            queries.append(candidate_query)
        basis = _dedupe(
            [*basis, *(source.basis_label() for source in activity_sources)]
        )

        programme_tokens = _tokens(programme)

        books: list[BookOut] = []
        seen_books: set[tuple[str, str]] = set()
        book_fallback_from: str | None = None
        book_fallback_reason: str | None = None
        if book_provider is not None:
            active_book_provider = book_provider
            for query in queries:
                try:
                    page = active_book_provider.search(
                        query, limit=bounded_limit, offset=0
                    )
                except AppError as exc:
                    if not self._can_fallback_to_open_library(
                        active_book_provider, exc
                    ):
                        raise
                    logger.warning(
                        "Google Books recommendation search failed (%s); trying "
                        "Open Library fallback.",
                        exc.code,
                    )
                    fallback = self._book_provider("open_library")
                    try:
                        fallback_page = fallback.search(
                            query, limit=bounded_limit, offset=0
                        )
                    except AppError:
                        raise exc from None
                    if not fallback_page.items:
                        raise exc from None
                    active_book_provider = fallback
                    book_fallback_from = book_provider.name
                    book_fallback_reason = self._fallback_reason(exc)
                    page = fallback_page
                for book in page.items:
                    key = (book.provider, book.provider_id)
                    if key not in seen_books:
                        seen_books.add(key)
                        books.append(book)

        videos: list[VideoOut] = []
        seen_videos: set[tuple[str, str]] = set()
        if video_provider is not None:
            for query in queries:
                page = video_provider.search(query, limit=bounded_limit, page_token=None)
                for video in page.items:
                    key = (video.provider, video.provider_id)
                    if key not in seen_videos:
                        seen_videos.add(key)
                        videos.append(video)

        book_candidates: list[dict[str, Any]] = []
        for book in books:
            key = (book.provider, book.provider_id)
            if key in saved_keys:
                continue
            scored = _score_resource(
                title=book.title,
                description=book.description or "",
                subjects=" | ".join(book.subjects),
                people=" ".join(
                    [*book.authors, *([book.publisher] if book.publisher else [])]
                ),
                interests=interests,
                programme_tokens=programme_tokens,
                activity_sources=activity_sources,
            )
            base_score = round(
                scored.interest_score
                + scored.programme_score
                + scored.activity_score
                + scored.recurring_bonus,
                2,
            )
            previously_viewed = key in viewed_keys
            viewed_penalty = (
                round(min(PREVIOUSLY_VIEWED_PENALTY, base_score), 2)
                if previously_viewed
                else 0.0
            )
            adjusted_score = round(base_score - viewed_penalty, 2)
            if adjusted_score <= 0:
                continue
            breakdown = {
                "interests": scored.interest_score,
                "programme": scored.programme_score,
                "activity": scored.activity_score,
                "recurring_topics": scored.recurring_bonus,
                "viewed_penalty": -viewed_penalty if previously_viewed else 0.0,
                "diversity_penalty": 0.0,
            }
            book_candidates.append(
                {
                    "item": book,
                    "base_score": adjusted_score,
                    "breakdown": breakdown,
                    "title_tokens": set(_activity_tokens(book.title)),
                    "scored": scored,
                    "previously_viewed": previously_viewed,
                }
            )
        recommended_books: list[RecommendedBookOut] = []
        for candidate in _rank_candidates(book_candidates, limit=bounded_limit):
            book = candidate["item"]
            scored = candidate["scored"]
            recommended_books.append(
                RecommendedBookOut(
                    **book.model_dump(),
                    score=candidate["final_score"],
                    matched_interests=scored.matched_interests,
                    matched_activity=scored.matched_activity,
                    matched_terms=scored.matched_terms,
                    score_breakdown=candidate["breakdown"],
                    previously_viewed=candidate["previously_viewed"],
                    reason=_reason(
                        scored.matched_interests,
                        scored.matched_terms,
                        scored.programme_matched,
                        matched_activity=scored.matched_activity,
                        recurring_terms=scored.recurring_terms,
                        previously_viewed=candidate["previously_viewed"],
                    ),
                )
            )

        video_candidates: list[dict[str, Any]] = []
        for video in videos:
            key = (video.provider, video.provider_id)
            if key in saved_keys:
                continue
            scored = _score_resource(
                title=video.title,
                description=video.description or "",
                subjects="",
                people=video.channel_title or "",
                interests=interests,
                programme_tokens=programme_tokens,
                activity_sources=activity_sources,
            )
            base_score = round(
                scored.interest_score
                + scored.programme_score
                + scored.activity_score
                + scored.recurring_bonus,
                2,
            )
            previously_viewed = key in viewed_keys
            viewed_penalty = (
                round(min(PREVIOUSLY_VIEWED_PENALTY, base_score), 2)
                if previously_viewed
                else 0.0
            )
            adjusted_score = round(base_score - viewed_penalty, 2)
            if adjusted_score <= 0:
                continue
            breakdown = {
                "interests": scored.interest_score,
                "programme": scored.programme_score,
                "activity": scored.activity_score,
                "recurring_topics": scored.recurring_bonus,
                "viewed_penalty": -viewed_penalty if previously_viewed else 0.0,
                "diversity_penalty": 0.0,
            }
            video_candidates.append(
                {
                    "item": video,
                    "base_score": adjusted_score,
                    "breakdown": breakdown,
                    "title_tokens": set(_activity_tokens(video.title)),
                    "scored": scored,
                    "previously_viewed": previously_viewed,
                }
            )
        recommended_videos: list[RecommendedVideoOut] = []
        for candidate in _rank_candidates(video_candidates, limit=bounded_limit):
            video = candidate["item"]
            scored = candidate["scored"]
            recommended_videos.append(
                RecommendedVideoOut(
                    **video.model_dump(),
                    score=candidate["final_score"],
                    matched_interests=scored.matched_interests,
                    matched_activity=scored.matched_activity,
                    matched_terms=scored.matched_terms,
                    score_breakdown=candidate["breakdown"],
                    previously_viewed=candidate["previously_viewed"],
                    reason=_reason(
                        scored.matched_interests,
                        scored.matched_terms,
                        scored.programme_matched,
                        matched_activity=scored.matched_activity,
                        recurring_terms=scored.recurring_terms,
                        previously_viewed=candidate["previously_viewed"],
                    ),
                )
            )

        message = None
        if not recommended_books and not recommended_videos:
            message = "No resources matched your profile metadata in this search."
        return RecommendationsOut(
            media_type=media_type,
            limit=bounded_limit,
            interests=interests,
            basis=basis,
            activity=activity_items,
            books=recommended_books,
            videos=recommended_videos,
            message=message,
            fallback_from=book_fallback_from,
            fallback_reason=book_fallback_reason,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _record_history(
        self,
        profile_id: str,
        *,
        resource_type: str,
        provider: str,
        action: str,
        provider_id: str | None = None,
        query: str | None = None,
    ) -> ResourceHistory:
        entry = ResourceHistory(
            profile_id=profile_id,
            resource_type=resource_type,
            provider=provider,
            provider_id=provider_id,
            action=action,
            query=query,
        )
        self.db.add(entry)
        return entry

    @staticmethod
    def _validate_history_provider(resource_type: str, provider: str) -> None:
        allowed = BOOK_PROVIDERS if resource_type == "book" else VIDEO_PROVIDERS
        if provider not in allowed:
            raise InvalidResourceProviderError(
                f"Unsupported provider for {resource_type} history."
            )


__all__ = ["ResourceService", "BOOK_PROVIDER_NAMES", "VIDEO_PROVIDERS"]
