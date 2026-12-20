"""AI assistant conversation and message models."""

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

from app.database.base import Base, TimestampMixin, new_uuid

DEFAULT_CONVERSATION_TITLE = "New conversation"
CHAT_LANGUAGES = ("en", "ta")
MESSAGE_ROLES = ("user", "assistant")


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        default=DEFAULT_CONVERSATION_TITLE,
        server_default=DEFAULT_CONVERSATION_TITLE,
    )
    language: Mapped[str] = mapped_column(
        String(8), nullable=False, default="en", server_default="en"
    )
    # Documents the student attached to this conversation for grounded answers.
    # ``NULL`` or an empty list means general (non-document) conversation.
    active_document_ids: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.position",
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint("language IN ('en','ta')", name="ck_conversations_language"),
        CheckConstraint("length(title) > 0", name="ck_conversations_title_not_empty"),
        Index("ix_conversations_profile_updated", "profile_id", "updated_at"),
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Monotonic per-conversation order (1, 2, 3, ...). Deterministic even when
    # timestamps tie, and enforced by a unique constraint.
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    # Provenance of assistant messages (NULL for student messages).
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Document Q&A provenance (NULL for messages not grounded in documents).
    citations: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    conversation: Mapped[Conversation] = relationship(back_populates="messages")

    __table_args__ = (
        UniqueConstraint("conversation_id", "position", name="uq_messages_conversation_position"),
        CheckConstraint("role IN ('user','assistant')", name="ck_messages_role"),
        CheckConstraint("position >= 1", name="ck_messages_position"),
        CheckConstraint("length(content) > 0", name="ck_messages_content_not_empty"),
    )
