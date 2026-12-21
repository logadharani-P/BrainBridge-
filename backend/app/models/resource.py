"""Saved educational resources and interaction history (Phase 3).

Saved books and videos store an owner-scoped snapshot of metadata returned by a
real provider. ``resource_history`` records real interactions (searches, detail
views, saves and unsaves); nothing here is seeded or simulated.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, new_uuid

BOOK_PROVIDERS = ("google_books", "open_library")
VIDEO_PROVIDERS = ("youtube",)
RESOURCE_TYPES = ("book", "video")
HISTORY_ACTIONS = ("searched", "viewed", "saved", "unsaved")


class SavedBook(Base, TimestampMixin):
    __tablename__ = "saved_books"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(255), nullable=False)

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    authors: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    published_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    isbn_10: Mapped[str | None] = mapped_column(String(20), nullable=True)
    isbn_13: Mapped[str | None] = mapped_column(String(20), nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    subjects: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    provider_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "provider",
            "provider_id",
            name="uq_saved_books_profile_provider_resource",
        ),
        CheckConstraint(
            "provider IN ('google_books','open_library')",
            name="ck_saved_books_provider",
        ),
        CheckConstraint("length(provider_id) > 0", name="ck_saved_books_provider_id"),
        CheckConstraint("length(title) > 0", name="ck_saved_books_title"),
        Index("ix_saved_books_profile_created", "profile_id", "created_at"),
    )


class SavedVideo(Base, TimestampMixin):
    __tablename__ = "saved_videos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(
        String(32), nullable=False, default="youtube", server_default="youtube"
    )
    provider_id: Mapped[str] = mapped_column(String(64), nullable=False)

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    channel_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    channel_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_iso8601: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    video_url: Mapped[str] = mapped_column(String(1024), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "provider",
            "provider_id",
            name="uq_saved_videos_profile_provider_resource",
        ),
        CheckConstraint("provider IN ('youtube')", name="ck_saved_videos_provider"),
        CheckConstraint("length(provider_id) > 0", name="ck_saved_videos_provider_id"),
        CheckConstraint("length(title) > 0", name="ck_saved_videos_title"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_saved_videos_duration",
        ),
        CheckConstraint("length(video_url) > 0", name="ck_saved_videos_video_url"),
        Index("ix_saved_videos_profile_created", "profile_id", "created_at"),
    )


class ResourceHistory(Base):
    __tablename__ = "resource_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    resource_type: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    query: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('book','video')", name="ck_resource_history_type"
        ),
        CheckConstraint(
            "action IN ('searched','viewed','saved','unsaved')",
            name="ck_resource_history_action",
        ),
        CheckConstraint("length(provider) > 0", name="ck_resource_history_provider"),
        CheckConstraint(
            "action = 'searched' OR (provider_id IS NOT NULL AND length(provider_id) > 0)",
            name="ck_resource_history_provider_id",
        ),
        CheckConstraint(
            "action <> 'searched' OR (query IS NOT NULL AND length(query) > 0)",
            name="ck_resource_history_search_query",
        ),
        Index("ix_resource_history_profile_created", "profile_id", "created_at"),
        Index("ix_resource_history_profile_type", "profile_id", "resource_type"),
        Index(
            "ix_resource_history_profile_resource",
            "profile_id",
            "provider",
            "provider_id",
        ),
    )


# Relationship kept out of the model classes to avoid importing Profile here
# (and creating a circular import); queries always scope by profile_id.
__all__ = [
    "SavedBook",
    "SavedVideo",
    "ResourceHistory",
    "BOOK_PROVIDERS",
    "VIDEO_PROVIDERS",
    "RESOURCE_TYPES",
    "HISTORY_ACTIONS",
]
