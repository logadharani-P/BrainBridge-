"""Request/response schemas for study documents, content preview and document Q&A."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentStatus = Literal[
    "uploaded",
    "queued",
    "extracting",
    "chunking",
    "embedding",
    "ready",
    "failed",
    "deleting",
]
DocumentFileType = Literal["pdf", "pptx"]
LanguageCode = Literal["en", "ta"]

MAX_QUESTION_DOCUMENTS = 10
MAX_QA_QUESTION_CHARS = 4000


def clean_document_ids(value: list[str] | None, *, allow_empty: bool = True) -> list[str] | None:
    """Strip, de-duplicate and validate document id lists from clients."""
    if value is None:
        return None
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("document ids must be non-empty strings")
        identifier = item.strip()
        if len(identifier) > 64:
            raise ValueError("document id is too long")
        if identifier not in cleaned:
            cleaned.append(identifier)
    if not cleaned and not allow_empty:
        raise ValueError("select at least one document")
    if len(cleaned) > MAX_QUESTION_DOCUMENTS:
        raise ValueError(f"select at most {MAX_QUESTION_DOCUMENTS} documents")
    return cleaned


class DocumentOut(BaseModel):
    """Public view of a study document. Storage paths and hashes are never exposed."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    file_type: DocumentFileType
    mime_type: str
    file_size_bytes: int = Field(ge=1)
    status: DocumentStatus
    error_code: str | None = None
    error_message: str | None = None
    page_count: int | None = None
    slide_count: int | None = None
    chunk_count: int = Field(ge=0)
    embedding_model: str | None = None
    embedding_dimension: int | None = None
    processed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: DocumentStatus
    error_code: str | None = None
    error_message: str | None = None
    chunk_count: int = Field(ge=0)
    page_count: int | None = None
    slide_count: int | None = None
    processed_at: datetime | None = None
    updated_at: datetime


class DocumentListOut(BaseModel):
    items: list[DocumentOut]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class DocumentContentChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_index: int
    page_number: int | None = None
    slide_number: int | None = None
    section_title: str | None = None
    content: str
    token_count: int


class DocumentContentOut(BaseModel):
    document_id: str
    filename: str
    file_type: DocumentFileType
    page_count: int | None = None
    slide_count: int | None = None
    total_chunks: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    chunks: list[DocumentContentChunkOut]


class CitationOut(BaseModel):
    """A verified citation pointing at a real retrieved chunk of the student's document."""

    document_id: str
    document_name: str
    file_type: DocumentFileType
    page_number: int | None = None
    slide_number: int | None = None
    label: str
    section_title: str | None = None
    chunk_index: int | None = None


class DocumentQaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=MAX_QA_QUESTION_CHARS)
    document_ids: list[str] = Field(min_length=1, max_length=MAX_QUESTION_DOCUMENTS)
    language: LanguageCode | None = None

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question cannot be blank")
        return cleaned

    @field_validator("document_ids")
    @classmethod
    def _clean_document_ids(cls, value: list[str]) -> list[str]:
        cleaned = clean_document_ids(value, allow_empty=False)
        assert cleaned is not None
        return cleaned


class DocumentQaResponse(BaseModel):
    answer: str
    citations: list[CitationOut] = Field(default_factory=list)
    sources: list[CitationOut] = Field(default_factory=list)
    provider: str
    model: str
