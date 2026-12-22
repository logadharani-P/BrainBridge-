"""Request/response schemas for book/video discovery, saved resources,
history and personalized recommendations (Phase 3.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BookProvider = Literal["google_books", "open_library"]
ResourceType = Literal["book", "video"]
MediaType = Literal["all", "books", "videos"]
HistoryAction = Literal["searched", "viewed", "saved", "unsaved"]
RecordableHistoryAction = Literal["searched", "viewed"]

BOOK_PROVIDERS = ("google_books", "open_library")
VIDEO_PROVIDERS = ("youtube",)
BOOK_PROVIDER_NAMES = {
    "google_books": "Google Books",
    "open_library": "Open Library",
}
VIDEO_PROVIDER_NAMES = {"youtube": "YouTube"}


def _strip_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    return cleaned or None


def _validate_provider_for_type(resource_type: str, provider: str) -> None:
    allowed = BOOK_PROVIDERS if resource_type == "book" else VIDEO_PROVIDERS
    if provider not in allowed:
        raise ValueError(
            f"provider must be one of {', '.join(allowed)} for {resource_type} resources"
        )


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: BookProvider
    provider_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    description: str | None = None
    cover_url: str | None = None
    publisher: str | None = None
    published_date: str | None = None
    isbn_10: str | None = None
    isbn_13: str | None = None
    language: str | None = None
    subjects: list[str] = Field(default_factory=list)
    provider_url: str | None = None
    attribution: str = ""

    @field_validator("authors", "subjects", mode="before")
    @classmethod
    def _none_to_list(cls, value: object) -> object:
        return [] if value is None else value


class BookSearchPage(BaseModel):
    provider: BookProvider
    provider_name: str
    attribution: str
    items: list[BookOut] = Field(default_factory=list)
    total: int | None = None
    limit: int
    offset: int
    next_offset: int | None = None


class BookSearchResponse(BookSearchPage):
    query: str
    fallback_from: BookProvider | None = None
    fallback_reason: str | None = None


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: Literal["youtube"] = "youtube"
    provider_id: str
    title: str
    description: str | None = None
    channel_id: str | None = None
    channel_title: str | None = None
    channel_url: str | None = None
    thumbnail_url: str | None = None
    published_at: datetime | None = None
    duration_iso8601: str | None = None
    duration_seconds: int | None = None
    video_url: str
    attribution: str = ""


class VideoSearchPage(BaseModel):
    provider: Literal["youtube"] = "youtube"
    provider_name: str
    attribution: str
    items: list[VideoOut] = Field(default_factory=list)
    total: int | None = None
    limit: int
    page_token: str | None = None
    next_page_token: str | None = None


class VideoSearchResponse(VideoSearchPage):
    query: str


class SaveBookRequest(BaseModel):
    provider: BookProvider = "google_books"
    provider_id: str = Field(min_length=1, max_length=255)

    @field_validator("provider_id", mode="before")
    @classmethod
    def _clean_provider_id(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("provider_id must not be blank")
            return cleaned
        return value


class SaveVideoRequest(BaseModel):
    video_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

    @field_validator("video_id", mode="before")
    @classmethod
    def _clean_video_id(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value


class SavedBookOut(BookOut):
    resource_type: Literal["book"] = "book"
    id: str
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _fill_attribution(self) -> "SavedBookOut":
        if not self.attribution:
            self.attribution = BOOK_PROVIDER_NAMES.get(self.provider, self.provider)
        return self


class SavedVideoOut(VideoOut):
    resource_type: Literal["video"] = "video"
    id: str
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _fill_attribution(self) -> "SavedVideoOut":
        if not self.attribution:
            self.attribution = "YouTube"
        return self


SavedResourceOut = Annotated[
    SavedBookOut | SavedVideoOut, Field(discriminator="resource_type")
]


class SavedResourceListOut(BaseModel):
    items: list[SavedResourceOut] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class HistoryCreate(BaseModel):
    resource_type: ResourceType
    provider: str = Field(min_length=1, max_length=32)
    provider_id: str | None = Field(default=None, max_length=255)
    action: RecordableHistoryAction
    query: str | None = Field(default=None, max_length=300)

    @field_validator("provider", "provider_id", "query", mode="before")
    @classmethod
    def _clean_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            return _strip_text(value)
        return value

    @model_validator(mode="after")
    def _validate_history(self) -> "HistoryCreate":
        if self.provider is None:
            raise ValueError("provider must not be blank")
        _validate_provider_for_type(self.resource_type, self.provider)
        if self.action == "viewed" and not self.provider_id:
            raise ValueError("provider_id is required when action is 'viewed'")
        if self.action == "searched" and not self.query:
            raise ValueError("query is required when action is 'searched'")
        return self


class HistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    resource_type: ResourceType
    provider: str
    provider_id: str | None
    action: HistoryAction
    query: str | None
    created_at: datetime


class HistoryListOut(BaseModel):
    items: list[HistoryOut] = Field(default_factory=list)
    total: int
    limit: int
    offset: int


class RecommendationActivityOut(BaseModel):
    """One real activity signal used to personalize recommendations."""

    kind: Literal["searched", "viewed", "saved"]
    label: str
    resource_type: ResourceType | None = None
    provider: str | None = None
    provider_id: str | None = None


class RecommendedBookOut(BookOut):
    score: float = Field(ge=0)
    matched_interests: list[str] = Field(default_factory=list)
    matched_activity: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    previously_viewed: bool = False
    reason: str


class RecommendedVideoOut(VideoOut):
    score: float = Field(ge=0)
    matched_interests: list[str] = Field(default_factory=list)
    matched_activity: list[str] = Field(default_factory=list)
    matched_terms: list[str] = Field(default_factory=list)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    previously_viewed: bool = False
    reason: str


class RecommendationsOut(BaseModel):
    media_type: MediaType
    limit: int
    interests: list[str] = Field(default_factory=list)
    basis: list[str] = Field(default_factory=list)
    activity: list[RecommendationActivityOut] = Field(default_factory=list)
    books: list[RecommendedBookOut] = Field(default_factory=list)
    videos: list[RecommendedVideoOut] = Field(default_factory=list)
    message: str | None = None
    fallback_from: BookProvider | None = None
    fallback_reason: str | None = None
