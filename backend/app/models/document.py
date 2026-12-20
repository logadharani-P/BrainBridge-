"""Study document models: uploads, chunks (with embeddings) and generated study material.

``EmbeddingVector`` is a portable column type: on PostgreSQL it is a real
pgvector ``vector(N)`` column, while SQLite (development/tests) stores the
vector as JSON so the same ORM code runs in both environments. SQLite does not
provide vector search; similarity is computed in Python there and pgvector is
used on PostgreSQL.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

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
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings
from app.database.base import Base, TimestampMixin, new_uuid

try:  # pgvector is installed for PostgreSQL; keep the import optional for clarity.
    from pgvector.sqlalchemy import Vector
except Exception:  # pragma: no cover - pgvector is a declared dependency
    Vector = None  # type: ignore[assignment]

DOCUMENT_STATUSES = (
    "uploaded",
    "queued",
    "extracting",
    "chunking",
    "embedding",
    "ready",
    "failed",
    "deleting",
)
DOCUMENT_FILE_TYPES = ("pdf", "pptx")
SUMMARY_TYPES = ("short", "detailed", "section", "key_points", "definitions", "revision_notes")
FLASHCARD_LANGUAGES = ("en", "ta")
QUESTION_TYPES = ("mcq", "short_answer", "conceptual", "revision")
QUESTION_DIFFICULTIES = ("easy", "medium", "hard")


class EmbeddingVector(TypeDecorator[Any]):
    """Vector column that uses pgvector on PostgreSQL and JSON on SQLite."""

    impl = JSON
    cache_ok = True

    def __init__(self, dimension: int) -> None:
        super().__init__()
        if dimension < 1:
            raise ValueError("embedding dimension must be positive")
        self.dimension = int(dimension)

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql" and Vector is not None:
            return dialect.type_descriptor(Vector(self.dimension))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        vector = [float(component) for component in value]
        if len(vector) != self.dimension:
            raise ValueError(
                f"embedding must have {self.dimension} dimensions, got {len(vector)}"
            )
        return vector

    def process_result_value(self, value: Any, dialect: Any) -> list[float] | None:
        if value is None:
            return None
        return [float(component) for component in value]

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"EmbeddingVector({self.dimension})"


def configured_embedding_dimension() -> int:
    return get_settings().embedding_dimension


class Document(Base, TimestampMixin):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    # Display name only (sanitised on upload). Never used to build storage paths.
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(8), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Private storage object key. Never returned to clients.
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="uploaded", server_default="uploaded"
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slide_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    embedding_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    chunks: Mapped[list["DocumentChunk"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentChunk.chunk_index",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("profile_id", "sha256", name="uq_documents_profile_sha256"),
        CheckConstraint("file_type IN ('pdf','pptx')", name="ck_documents_file_type"),
        CheckConstraint(
            "status IN ('uploaded','queued','extracting','chunking','embedding',"
            "'ready','failed','deleting')",
            name="ck_documents_status",
        ),
        CheckConstraint("file_size_bytes > 0", name="ck_documents_size_positive"),
        CheckConstraint(
            "page_count IS NULL OR page_count >= 0", name="ck_documents_page_count"
        ),
        CheckConstraint(
            "slide_count IS NULL OR slide_count >= 0", name="ck_documents_slide_count"
        ),
        CheckConstraint("chunk_count >= 0", name="ck_documents_chunk_count"),
        Index("ix_documents_profile_created", "profile_id", "created_at"),
        Index("ix_documents_profile_status", "profile_id", "status"),
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slide_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(
        EmbeddingVector(configured_embedding_dimension()), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="chunks")

    __table_args__ = (
        UniqueConstraint(
            "document_id", "chunk_index", name="uq_document_chunks_document_chunk"
        ),
        CheckConstraint("chunk_index >= 0", name="ck_document_chunks_index"),
        CheckConstraint("length(content) > 0", name="ck_document_chunks_content"),
        CheckConstraint("token_count > 0", name="ck_document_chunks_tokens"),
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="ck_document_chunks_page"
        ),
        CheckConstraint(
            "slide_number IS NULL OR slide_number >= 1", name="ck_document_chunks_slide"
        ),
        Index("ix_document_chunks_document_id", "document_id"),
    )


class DocumentSummary(Base, TimestampMixin):
    __tablename__ = "document_summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    summary_type: Mapped[str] = mapped_column(String(32), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    # Structured, schema-validated JSON payload (shape depends on summary_type).
    content: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "summary_type",
            "language",
            name="uq_document_summaries_document_type_language",
        ),
        CheckConstraint(
            "summary_type IN ('short','detailed','section','key_points',"
            "'definitions','revision_notes')",
            name="ck_document_summaries_type",
        ),
        CheckConstraint("language IN ('en','ta')", name="ck_document_summaries_language"),
        Index("ix_document_summaries_document_id", "document_id"),
    )


class Flashcard(Base, TimestampMixin):
    __tablename__ = "flashcards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slide_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    # Normalised question fingerprint so regenerating never stores duplicates.
    dedupe_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint("document_id", "dedupe_hash", name="uq_flashcards_document_hash"),
        CheckConstraint("language IN ('en','ta')", name="ck_flashcards_language"),
        CheckConstraint("length(question) > 0", name="ck_flashcards_question"),
        CheckConstraint("length(answer) > 0", name="ck_flashcards_answer"),
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="ck_flashcards_page"
        ),
        CheckConstraint(
            "slide_number IS NULL OR slide_number >= 1", name="ck_flashcards_slide"
        ),
        Index("ix_flashcards_document_id", "document_id"),
    )


class PracticeQuestion(Base, TimestampMixin):
    __tablename__ = "practice_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    question_type: Mapped[str] = mapped_column(String(16), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # For MCQ: a JSON list of exactly four option strings. NULL for open-ended types.
    options: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    correct_answer: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty: Mapped[str] = mapped_column(String(8), nullable=False, default="medium")
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slide_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    dedupe_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "document_id", "dedupe_hash", name="uq_practice_questions_document_hash"
        ),
        CheckConstraint(
            "question_type IN ('mcq','short_answer','conceptual','revision')",
            name="ck_practice_questions_type",
        ),
        CheckConstraint(
            "difficulty IN ('easy','medium','hard')", name="ck_practice_questions_difficulty"
        ),
        CheckConstraint("language IN ('en','ta')", name="ck_practice_questions_language"),
        CheckConstraint("length(question) > 0", name="ck_practice_questions_question"),
        CheckConstraint("length(correct_answer) > 0", name="ck_practice_questions_answer"),
        CheckConstraint("length(explanation) > 0", name="ck_practice_questions_explanation"),
        CheckConstraint(
            "page_number IS NULL OR page_number >= 1", name="ck_practice_questions_page"
        ),
        CheckConstraint(
            "slide_number IS NULL OR slide_number >= 1", name="ck_practice_questions_slide"
        ),
        Index("ix_practice_questions_document_id", "document_id"),
    )
