"""Request/response schemas for the AI assistant."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.documents import CitationOut, clean_document_ids

ChatLanguage = Literal["en", "ta"]
MessageRole = Literal["user", "assistant"]

MAX_CHAT_MESSAGE_CHARS = 4000
MAX_CONVERSATION_TITLE_CHARS = 120


def _strip_required_text(value: str, *, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} cannot be blank")
    return cleaned


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=MAX_CONVERSATION_TITLE_CHARS)
    language: ChatLanguage | None = None

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_text(value, label="title")


class ConversationUpdate(BaseModel):
    """Rename a conversation and/or change its response language."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=MAX_CONVERSATION_TITLE_CHARS)
    language: ChatLanguage | None = None

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _strip_required_text(value, label="title")

    @model_validator(mode="after")
    def _validate_fields(self) -> "ConversationUpdate":
        if not self.model_fields_set:
            raise ValueError("provide at least one of: title, language")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=MAX_CHAT_MESSAGE_CHARS)
    # Optional document grounding for this message. Omitted/null keeps the
    # conversation's current selection; an empty list clears it; a list of ids
    # selects (and validates ownership of) those ready documents.
    document_ids: list[str] | None = Field(default=None, max_length=10)

    @field_validator("content")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        return _strip_required_text(value, label="message")

    @field_validator("document_ids")
    @classmethod
    def _clean_document_ids(cls, value: list[str] | None) -> list[str] | None:
        return clean_document_ids(value, allow_empty=True)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    language: ChatLanguage
    created_at: datetime
    updated_at: datetime
    message_count: int = Field(default=0, ge=0)
    active_document_ids: list[str] = Field(default_factory=list)

    @field_validator("active_document_ids", mode="before")
    @classmethod
    def _normalise_active_docs(cls, value: object) -> object:
        if value is None:
            return []
        return value


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    role: MessageRole
    content: str
    position: int
    provider: str | None = None
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    citations: list[CitationOut] = Field(default_factory=list)
    sources: list[CitationOut] = Field(default_factory=list)
    created_at: datetime

    @field_validator("citations", "sources", mode="before")
    @classmethod
    def _normalise_refs(cls, value: object) -> object:
        if value is None:
            return []
        return value


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)


class SendMessageResponse(BaseModel):
    conversation: ConversationOut
    user_message: MessageOut
    assistant_message: MessageOut
