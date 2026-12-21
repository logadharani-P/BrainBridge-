"""saved books, saved videos and resource history

Revision ID: 0004_resources
Revises: 0003_documents
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_resources"
down_revision: str | None = "0003_documents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_books",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_id", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("authors", sa.JSON(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cover_url", sa.String(length=1024), nullable=True),
        sa.Column("publisher", sa.String(length=255), nullable=True),
        sa.Column("published_date", sa.String(length=64), nullable=True),
        sa.Column("isbn_10", sa.String(length=20), nullable=True),
        sa.Column("isbn_13", sa.String(length=20), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=True),
        sa.Column("subjects", sa.JSON(), nullable=True),
        sa.Column("provider_url", sa.String(length=1024), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "profile_id",
            "provider",
            "provider_id",
            name="uq_saved_books_profile_provider_resource",
        ),
        sa.CheckConstraint(
            "provider IN ('google_books','open_library')",
            name="ck_saved_books_provider",
        ),
        sa.CheckConstraint("length(provider_id) > 0", name="ck_saved_books_provider_id"),
        sa.CheckConstraint("length(title) > 0", name="ck_saved_books_title"),
    )
    op.create_index(
        "ix_saved_books_profile_created", "saved_books", ["profile_id", "created_at"]
    )

    op.create_table(
        "saved_videos",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column(
            "provider",
            sa.String(length=32),
            nullable=False,
            server_default="youtube",
        ),
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("channel_id", sa.String(length=64), nullable=True),
        sa.Column("channel_title", sa.String(length=255), nullable=True),
        sa.Column("channel_url", sa.String(length=1024), nullable=True),
        sa.Column("thumbnail_url", sa.String(length=1024), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_iso8601", sa.String(length=32), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("video_url", sa.String(length=1024), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "profile_id",
            "provider",
            "provider_id",
            name="uq_saved_videos_profile_provider_resource",
        ),
        sa.CheckConstraint("provider IN ('youtube')", name="ck_saved_videos_provider"),
        sa.CheckConstraint("length(provider_id) > 0", name="ck_saved_videos_provider_id"),
        sa.CheckConstraint("length(title) > 0", name="ck_saved_videos_title"),
        sa.CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_saved_videos_duration",
        ),
        sa.CheckConstraint("length(video_url) > 0", name="ck_saved_videos_video_url"),
    )
    op.create_index(
        "ix_saved_videos_profile_created", "saved_videos", ["profile_id", "created_at"]
    )

    op.create_table(
        "resource_history",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("resource_type", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_id", sa.String(length=255), nullable=True),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("query", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "resource_type IN ('book','video')", name="ck_resource_history_type"
        ),
        sa.CheckConstraint(
            "action IN ('searched','viewed','saved','unsaved')",
            name="ck_resource_history_action",
        ),
        sa.CheckConstraint("length(provider) > 0", name="ck_resource_history_provider"),
        sa.CheckConstraint(
            "action = 'searched' OR (provider_id IS NOT NULL AND length(provider_id) > 0)",
            name="ck_resource_history_provider_id",
        ),
        sa.CheckConstraint(
            "action <> 'searched' OR (query IS NOT NULL AND length(query) > 0)",
            name="ck_resource_history_search_query",
        ),
    )
    op.create_index(
        "ix_resource_history_profile_created",
        "resource_history",
        ["profile_id", "created_at"],
    )
    op.create_index(
        "ix_resource_history_profile_type",
        "resource_history",
        ["profile_id", "resource_type"],
    )
    op.create_index(
        "ix_resource_history_profile_resource",
        "resource_history",
        ["profile_id", "provider", "provider_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_resource_history_profile_resource", table_name="resource_history"
    )
    op.drop_index("ix_resource_history_profile_type", table_name="resource_history")
    op.drop_index("ix_resource_history_profile_created", table_name="resource_history")
    op.drop_table("resource_history")
    op.drop_index("ix_saved_videos_profile_created", table_name="saved_videos")
    op.drop_table("saved_videos")
    op.drop_index("ix_saved_books_profile_created", table_name="saved_books")
    op.drop_table("saved_books")
