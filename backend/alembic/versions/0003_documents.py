"""study documents, chunks with embeddings, summaries, flashcards, practice questions

Revision ID: 0003_documents
Revises: 0002_assistant
Create Date: 2026-12-20

PostgreSQL note: the ``embedding`` column on ``document_chunks`` is a pgvector
``vector(EMBEDDING_DIMENSION)`` column (default 768 for gemini-embedding-001)
and this migration enables the ``vector`` extension first. On SQLite (local
development and tests) the same column is stored as JSON; SQLite does not
provide vector search.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0003_documents"
down_revision: str | None = "0002_assistant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIMENSION = get_settings().embedding_dimension


def _embedding_type() -> sa.types.TypeEngine:
    if op.get_bind().dialect.name == "postgresql":
        from pgvector.sqlalchemy import Vector

        return Vector(EMBEDDING_DIMENSION)
    return sa.JSON()


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Extend Phase 2.2 assistant tables with document grounding provenance.
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(sa.Column("active_document_ids", sa.JSON(), nullable=True))
    with op.batch_alter_table("messages") as batch_op:
        batch_op.add_column(sa.Column("citations", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("sources", sa.JSON(), nullable=True))

    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_type", sa.String(length=8), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_path", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="uploaded"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("slide_count", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedding_model", sa.String(length=64), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.UniqueConstraint("profile_id", "sha256", name="uq_documents_profile_sha256"),
        sa.CheckConstraint("file_type IN ('pdf','pptx')", name="ck_documents_file_type"),
        sa.CheckConstraint(
            "status IN ('uploaded','queued','extracting','chunking','embedding',"
            "'ready','failed','deleting')",
            name="ck_documents_status",
        ),
        sa.CheckConstraint("file_size_bytes > 0", name="ck_documents_size_positive"),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count >= 0", name="ck_documents_page_count"
        ),
        sa.CheckConstraint(
            "slide_count IS NULL OR slide_count >= 0", name="ck_documents_slide_count"
        ),
        sa.CheckConstraint("chunk_count >= 0", name="ck_documents_chunk_count"),
    )
    op.create_index("ix_documents_profile_created", "documents", ["profile_id", "created_at"])
    op.create_index("ix_documents_profile_status", "documents", ["profile_id", "status"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("slide_number", sa.Integer(), nullable=True),
        sa.Column("section_title", sa.String(length=255), nullable=True),
        sa.Column("embedding", _embedding_type(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "document_id", "chunk_index", name="uq_document_chunks_document_chunk"
        ),
        sa.CheckConstraint("chunk_index >= 0", name="ck_document_chunks_index"),
        sa.CheckConstraint("length(content) > 0", name="ck_document_chunks_content"),
        sa.CheckConstraint("token_count > 0", name="ck_document_chunks_tokens"),
        sa.CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="ck_document_chunks_page"
        ),
        sa.CheckConstraint(
            "slide_number IS NULL OR slide_number >= 1", name="ck_document_chunks_slide"
        ),
    )
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])

    op.create_table(
        "document_summaries",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("summary_type", sa.String(length=32), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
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
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "document_id",
            "summary_type",
            "language",
            name="uq_document_summaries_document_type_language",
        ),
        sa.CheckConstraint(
            "summary_type IN ('short','detailed','section','key_points',"
            "'definitions','revision_notes')",
            name="ck_document_summaries_type",
        ),
        sa.CheckConstraint(
            "language IN ('en','ta')", name="ck_document_summaries_language"
        ),
    )
    op.create_index(
        "ix_document_summaries_document_id", "document_summaries", ["document_id"]
    )

    op.create_table(
        "flashcards",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("topic", sa.String(length=120), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("slide_number", sa.Integer(), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("dedupe_hash", sa.String(length=64), nullable=False),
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
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("document_id", "dedupe_hash", name="uq_flashcards_document_hash"),
        sa.CheckConstraint("language IN ('en','ta')", name="ck_flashcards_language"),
        sa.CheckConstraint("length(question) > 0", name="ck_flashcards_question"),
        sa.CheckConstraint("length(answer) > 0", name="ck_flashcards_answer"),
        sa.CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="ck_flashcards_page"
        ),
        sa.CheckConstraint(
            "slide_number IS NULL OR slide_number >= 1", name="ck_flashcards_slide"
        ),
    )
    op.create_index("ix_flashcards_document_id", "flashcards", ["document_id"])

    op.create_table(
        "practice_questions",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("question_type", sa.String(length=16), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=True),
        sa.Column("correct_answer", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.String(length=8), nullable=False, server_default="medium"),
        sa.Column("topic", sa.String(length=120), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("slide_number", sa.Integer(), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("dedupe_hash", sa.String(length=64), nullable=False),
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
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "document_id", "dedupe_hash", name="uq_practice_questions_document_hash"
        ),
        sa.CheckConstraint(
            "question_type IN ('mcq','short_answer','conceptual','revision')",
            name="ck_practice_questions_type",
        ),
        sa.CheckConstraint(
            "difficulty IN ('easy','medium','hard')", name="ck_practice_questions_difficulty"
        ),
        sa.CheckConstraint(
            "language IN ('en','ta')", name="ck_practice_questions_language"
        ),
        sa.CheckConstraint(
            "length(question) > 0", name="ck_practice_questions_question"
        ),
        sa.CheckConstraint(
            "length(correct_answer) > 0", name="ck_practice_questions_answer"
        ),
        sa.CheckConstraint(
            "length(explanation) > 0", name="ck_practice_questions_explanation"
        ),
        sa.CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="ck_practice_questions_page"
        ),
        sa.CheckConstraint(
            "slide_number IS NULL OR slide_number >= 1", name="ck_practice_questions_slide"
        ),
    )
    op.create_index(
        "ix_practice_questions_document_id", "practice_questions", ["document_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_practice_questions_document_id", table_name="practice_questions")
    op.drop_table("practice_questions")
    op.drop_index("ix_flashcards_document_id", table_name="flashcards")
    op.drop_table("flashcards")
    op.drop_index("ix_document_summaries_document_id", table_name="document_summaries")
    op.drop_table("document_summaries")
    op.drop_index("ix_document_chunks_document_id", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_index("ix_documents_profile_status", table_name="documents")
    op.drop_index("ix_documents_profile_created", table_name="documents")
    op.drop_table("documents")

    with op.batch_alter_table("messages") as batch_op:
        batch_op.drop_column("sources")
        batch_op.drop_column("citations")
    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_column("active_document_ids")
