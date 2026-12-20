"""Shared fakes and real file builders for Phase 2.3 document tests.

Nothing here touches the network, real Supabase, or Gemini. PDFs/PPTX files
are generated in memory with the same libraries the application parses, so
validation, extraction and chunking run for real against genuine files.
"""

from __future__ import annotations

import hashlib
import io
import math
import re
import uuid
import zipfile
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, TypeVar

import fitz  # PyMuPDF
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_ai_provider,
    get_document_storage,
    get_embedding_provider,
    get_optional_embedding_provider,
)
from app.core.config import Settings, get_settings
from app.core.errors import AIInvalidResponseError, ConfigurationError
from app.database.base import new_uuid
from app.models.document import Document, DocumentChunk
from app.models.profile import Profile
from app.schemas.ai import AIRequest, AIResponse, AIStructuredResponse, AIUsage
from app.services.ai.base import AIProvider
from app.services.embeddings.base import EmbeddingProvider, EmbeddingTaskType
from app.services.storage import DocumentStorage

DEFAULT_DIMENSION = 768
StructuredT = TypeVar("StructuredT", bound=BaseModel)

PDF_MIME = "application/pdf"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def make_settings(**overrides: Any) -> Settings:
    """Settings instance with safe test defaults (never reads backend/.env)."""
    base: dict[str, Any] = {
        "ai_provider": "gemini",
        "gemini_api_key": "",
        "environment": "test",
        "rate_limit_enabled": True,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type,return-value]


# ---------------------------------------------------------------------------
# Fake embedding provider
# ---------------------------------------------------------------------------


class FakeEmbeddingProvider(EmbeddingProvider):
    """Deterministic hashed bag-of-words embeddings (no network, no randomness).

    Texts that share vocabulary get a higher cosine similarity than unrelated
    texts, which is enough to exercise ranking, thresholds and citations.
    """

    name = "fake-embedding"

    def __init__(
        self,
        dimension: int = DEFAULT_DIMENSION,
        *,
        error: Exception | None = None,
        model_name: str = "fake-embedding-model",
    ) -> None:
        self._dimension = int(dimension)
        self._model_name = model_name
        self.error = error
        self.calls: list[tuple[list[str], str]] = []
        self.embed_calls = 0

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def vector_for(self, text: str) -> list[float]:
        vector = [0.0] * self._dimension
        tokens = re.findall(r"[\w\u0B80-\u0BFF]+", text.casefold()) or ["empty"]
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self._dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(component * component for component in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [component / norm for component in vector]

    def _maybe_fail(self) -> None:
        if self.error is not None:
            raise self.error

    def embed_text(
        self, text: str, *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[float]:
        self._maybe_fail()
        if not isinstance(text, str) or not text.strip():
            raise ValueError("cannot embed blank text")
        self.embed_calls += 1
        self.calls.append(([text], task_type))
        return self.vector_for(text)

    def embed_batch(
        self, texts: Sequence[str], *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        items = list(texts)
        if not items:
            return []
        self._maybe_fail()
        for index, text in enumerate(items):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"cannot embed blank text at index {index}")
        self.embed_calls += 1
        self.calls.append((items, task_type))
        return [self.vector_for(text) for text in items]


# ---------------------------------------------------------------------------
# Scripted fake AI provider
# ---------------------------------------------------------------------------


def text_response(text: str) -> AIResponse:
    return AIResponse(
        text=text,
        provider="fake",
        model="fake-model",
        usage=AIUsage(prompt_tokens=11, completion_tokens=22, total_tokens=33),
        finish_reason="STOP",
    )


class ScriptedAIProvider(AIProvider):
    """AIProvider whose structured outputs are queued or produced by a hook."""

    name = "fake"

    def __init__(
        self,
        *,
        text: str = "A clear, helpful explanation.",
        error: Exception | None = None,
    ) -> None:
        self.text = text
        self.error = error
        self.requests: list[AIRequest] = []
        self.structured_requests: list[tuple[AIRequest, type[BaseModel]]] = []
        self.queue: list[Any] = []
        self.generate_hook: Any = None
        self.structured_hook: Any = None

    @property
    def model(self) -> str:
        return "fake-model"

    def queue_structured(self, *values: Any) -> None:
        self.queue.extend(values)

    def generate(self, request: AIRequest) -> AIResponse:
        self.requests.append(request)
        if self.generate_hook is not None:
            result = self.generate_hook(request)
            if isinstance(result, Exception):
                raise result
            if isinstance(result, str):
                return text_response(result)
            return result
        if self.error is not None:
            raise self.error
        return text_response(self.text)

    def generate_structured(
        self, request: AIRequest, schema: type[StructuredT]
    ) -> AIStructuredResponse[StructuredT]:
        self.structured_requests.append((request, schema))
        if self.structured_hook is not None:
            result = self.structured_hook(request, schema)
            if isinstance(result, Exception):
                raise result
        elif self.queue:
            result = self.queue.pop(0)
        else:
            raise AssertionError(
                f"No structured response queued for {schema.__name__} (request: {request.messages[-1].content[:120]!r})"
            )
        data: Any
        if isinstance(result, schema):
            data = result
        elif isinstance(result, dict):
            data = schema.model_validate(result)
        elif isinstance(result, str):
            data = schema.model_validate_json(result)
        else:
            raise AIInvalidResponseError(
                "The AI service returned a response that could not be used."
            )
        return AIStructuredResponse(
            data=data,  # type: ignore[arg-type]
            response=text_response(data.model_dump_json()),
        )


# ---------------------------------------------------------------------------
# Real PDF/PPTX builders
# ---------------------------------------------------------------------------


def build_pdf_bytes(
    pages: Sequence[str | None], *, toc: Sequence[tuple[int, str]] | None = None
) -> bytes:
    """Create a real PDF with one page per entry (``None`` = blank page)."""
    doc = fitz.open()
    for text in pages:
        page = doc.new_page(width=595, height=842)
        if text:
            rect = fitz.Rect(50, 50, 545, 792)
            remainder = page.insert_textbox(rect, text, fontsize=10)
            if remainder < 0:
                raise RuntimeError("test PDF text did not fit on one page")
    if toc:
        doc.set_toc([[1, title, page_number] for page_number, title in toc])
    data = doc.tobytes()
    doc.close()
    return data


def build_image_only_pdf_bytes() -> bytes:
    """A valid PDF page with vector graphics but no text layer."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.draw_rect(fitz.Rect(60, 60, 400, 300), color=(0, 0, 0), fill=(0.85, 0.85, 0.85))
    data = doc.tobytes()
    doc.close()
    return data


def build_encrypted_pdf_bytes(text: str = "Confidential study notes.") -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_textbox(fitz.Rect(50, 50, 545, 792), text, fontsize=10)
    data = doc.tobytes(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner-secret-password",
        user_pw="user-secret-password",
    )
    doc.close()
    return data


def build_pptx_bytes(slides: Sequence[dict[str, Any]]) -> bytes:
    """Create a real PPTX. Each spec: ``title``, ``body`` and/or ``graphic``."""
    presentation = Presentation()
    for spec in slides:
        title = spec.get("title")
        body = spec.get("body")
        graphic = spec.get("graphic", False)
        if title is None and body is None:
            slide = presentation.slides.add_slide(presentation.slide_layouts[6])
            slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(2), Inches(2)
            )
            if graphic:
                slide.shapes.add_shape(
                    MSO_SHAPE.OVAL, Inches(4), Inches(1), Inches(2), Inches(2)
                )
            continue
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        if title is not None:
            slide.shapes.title.text = title
        if body is not None:
            lines = body.split("\n")
            frame = slide.placeholders[1].text_frame
            frame.text = lines[0]
            for line in lines[1:]:
                paragraph = frame.add_paragraph()
                paragraph.text = line
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def build_pptx_with_table_bytes() -> bytes:
    """A one-slide PPTX whose body is a table (tests table extraction)."""
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Data Table"
    rows, cols = 2, 2
    shape = slide.shapes.add_table(rows, cols, Inches(1), Inches(2), Inches(6), Inches(2))
    table = shape.table
    table.cell(0, 0).text = "Term"
    table.cell(0, 1).text = "Meaning"
    table.cell(1, 0).text = "Osmosis"
    table.cell(1, 1).text = "Water movement across a membrane"
    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def build_invalid_pptx_zip_bytes() -> bytes:
    """A ZIP that passes the signature/structure check but is not a real PPTX."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("ppt/presentation.xml", "not xml at all")
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# Database seeding helpers
# ---------------------------------------------------------------------------


def seed_profile(
    db: Session,
    user_id: str,
    *,
    email: str = "student@example.edu",
    preferred_language: str = "en",
) -> Profile:
    existing = db.scalar(select(Profile).where(Profile.user_id == user_id))
    if existing is not None:
        return existing
    profile = Profile(
        user_id=user_id, email=email, preferred_language=preferred_language
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def override_document_deps(
    client: TestClient,
    *,
    storage: DocumentStorage,
    embedding_provider: Any = None,
    settings: Settings | None = None,
    ai_provider: AIProvider | None = None,
) -> None:
    """Install in-memory fakes for document-related FastAPI dependencies.

    ``embedding_provider`` may be an exception instance to simulate an
    unconfigured/broken provider.
    """
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    overrides[get_document_storage] = lambda: storage
    if embedding_provider is not None:
        if isinstance(embedding_provider, BaseException):
            def _raise_embedding() -> Any:
                raise embedding_provider

            overrides[get_embedding_provider] = _raise_embedding
            if isinstance(embedding_provider, ConfigurationError):
                # Mirrors get_optional_embedding_provider: unconfigured embeddings
                # are allowed for ordinary chat and rejected only for document Q&A.
                overrides[get_optional_embedding_provider] = lambda: None
            else:
                overrides[get_optional_embedding_provider] = _raise_embedding
        else:
            overrides[get_embedding_provider] = lambda: embedding_provider
            overrides[get_optional_embedding_provider] = lambda: embedding_provider
    if settings is not None:
        overrides[get_settings] = lambda: settings
    if ai_provider is not None:
        overrides[get_ai_provider] = lambda: ai_provider


def seed_ready_document(
    db: Session,
    *,
    profile_id: str,
    chunks: Sequence[dict[str, Any]],
    filename: str = "notes.pdf",
    file_type: str = "pdf",
    page_count: int | None = None,
    slide_count: int | None = None,
    embedding_provider: FakeEmbeddingProvider | None = None,
    document_id: str | None = None,
) -> Document:
    """Insert a ready document with embedded chunks (for RAG/study tests)."""
    provider = embedding_provider or FakeEmbeddingProvider()
    if file_type == "pdf":
        mime = PDF_MIME
        page_count = page_count if page_count is not None else len(chunks)
        slide_count = None
    else:
        mime = PPTX_MIME
        slide_count = slide_count if slide_count is not None else len(chunks)
        page_count = None
    doc = Document(
        id=document_id or new_uuid(),
        profile_id=profile_id,
        filename=filename,
        file_type=file_type,
        mime_type=mime,
        file_size_bytes=1024,
        sha256=hashlib.sha256(f"{filename}:{uuid.uuid4()}".encode()).hexdigest(),
        storage_path=f"user-{profile_id}/{new_uuid()}.{file_type}",
        status="ready",
        chunk_count=len(chunks),
        page_count=page_count,
        slide_count=slide_count,
        embedding_model=provider.model_name,
        embedding_dimension=provider.dimension,
        processed_at=datetime.now(timezone.utc),
    )
    db.add(doc)
    db.flush()
    for index, spec in enumerate(chunks):
        content = spec["content"]
        db.add(
            DocumentChunk(
                document_id=doc.id,
                chunk_index=spec.get("chunk_index", index),
                content=content,
                token_count=spec.get("token_count", max(1, len(content) // 4)),
                page_number=spec.get("page_number"),
                slide_number=spec.get("slide_number"),
                section_title=spec.get("section_title"),
                embedding=spec.get("embedding", provider.vector_for(content)),
            )
        )
    db.commit()
    db.refresh(doc)
    return doc


def seed_study_document(
    db: Session,
    *,
    profile_id: str,
    chunk_texts: Sequence[str],
    filename: str = "biology.pdf",
    file_type: str = "pdf",
    section_titles: Sequence[str | None] | None = None,
) -> Document:
    """Shorthand: create a ready PDF/PPTX whose chunks mirror ``chunk_texts``."""
    chunks: list[dict[str, Any]] = []
    for index, content in enumerate(chunk_texts):
        section = section_titles[index] if section_titles is not None else None
        if file_type == "pdf":
            chunks.append(
                {
                    "content": content,
                    "page_number": index + 1,
                    "slide_number": None,
                    "section_title": section,
                }
            )
        else:
            chunks.append(
                {
                    "content": content,
                    "page_number": None,
                    "slide_number": index + 1,
                    "section_title": section,
                }
            )
    return seed_ready_document(
        db,
        profile_id=profile_id,
        chunks=chunks,
        filename=filename,
        file_type=file_type,
    )
