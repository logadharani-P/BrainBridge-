"""Shared helpers for grounding study-material generation in document chunks."""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from app.core.errors import AIInvalidResponseError, DocumentTooLargeToSummarizeError
from app.models.document import Document, DocumentChunk

LANGUAGE_RULES: dict[str, str] = {
    "en": "Write everything in clear, natural English.",
    "ta": (
        "Write everything in Tamil (தமிழ்) in clear, natural language. Keep standard "
        "English technical terms in parentheses the first time they are used when that "
        "improves precision."
    ),
}

MAX_SOURCE_TOPIC_CHARS = 80
MAX_SOURCE_TEXT_CHARS = 600


def language_rule(language: str) -> str:
    return LANGUAGE_RULES.get(language, LANGUAGE_RULES["en"])


@dataclass(frozen=True)
class SegmentText:
    text: str
    chunks: tuple[DocumentChunk, ...]


def chunk_source_label(chunk: DocumentChunk, document: Document) -> str:
    if document.file_type == "pdf" and chunk.page_number is not None:
        return f"Page {chunk.page_number}"
    if chunk.slide_number is not None:
        return f"Slide {chunk.slide_number}"
    if chunk.page_number is not None:
        return f"Page {chunk.page_number}"
    return "Source"


def format_chunk_for_ai(chunk: DocumentChunk, document: Document) -> str:
    header_parts = [chunk_source_label(chunk, document)]
    if chunk.section_title:
        header_parts.append(f"Section: {chunk.section_title}")
    return f"[{' | '.join(header_parts)}]\n{chunk.content}"


def pack_chunks(
    chunks: Sequence[DocumentChunk],
    document: Document,
    *,
    max_chars: int,
    max_segments: int,
) -> list[SegmentText]:
    """Pack chunks into ordered segments bounded by ``max_chars`` each."""
    if max_chars < 100:
        raise DocumentTooLargeToSummarizeError(
            "SUMMARY_SEGMENT_CHARS is configured too small to process this document."
        )
    segments: list[SegmentText] = []
    current_blocks: list[str] = []
    current_chunks: list[DocumentChunk] = []
    current_len = 0

    def flush() -> None:
        nonlocal current_blocks, current_chunks, current_len
        if current_blocks:
            segments.append(
                SegmentText(
                    text="\n\n".join(current_blocks),
                    chunks=tuple(current_chunks),
                )
            )
            current_blocks = []
            current_chunks = []
            current_len = 0

    for chunk in chunks:
        block = format_chunk_for_ai(chunk, document)
        if len(block) > max_chars:
            raise DocumentTooLargeToSummarizeError(
                "A text section of this document is larger than SUMMARY_SEGMENT_CHARS. "
                "Increase SUMMARY_SEGMENT_CHARS or reduce DOCUMENT_CHUNK_SIZE."
            )
        extra = len(block) + (2 if current_blocks else 0)
        if current_blocks and current_len + extra > max_chars:
            flush()
            extra = len(block)
        current_blocks.append(block)
        current_chunks.append(chunk)
        current_len += extra
    flush()
    if len(segments) > max_segments:
        raise DocumentTooLargeToSummarizeError(
            f"This document needs more than the configured {max_segments} processing "
            "segments. Increase SUMMARY_MAX_SEGMENTS or split the document."
        )
    return segments


def spread_segments(segments: Sequence[SegmentText], limit: int) -> list[SegmentText]:
    """Select up to ``limit`` segments evenly spread across the document."""
    if len(segments) <= limit:
        return list(segments)
    if limit <= 1:
        return [segments[0]]
    step = (len(segments) - 1) / (limit - 1)
    indexes = sorted({round(i * step) for i in range(limit)})
    return [segments[index] for index in indexes]


def validate_source_reference(
    document: Document, *, page_number: int | None, slide_number: int | None
) -> tuple[int | None, int | None]:
    """Require a real page (PDF) or slide (PPTX) reference inside the document."""
    if document.file_type == "pdf":
        page_count = document.page_count or 0
        if (
            slide_number is not None
            or page_number is None
            or isinstance(page_number, bool)
            or not (1 <= page_number <= page_count)
        ):
            raise AIInvalidResponseError(
                "The AI service returned a source reference that does not match this PDF."
            )
        return page_number, None
    slide_count = document.slide_count or 0
    if (
        page_number is not None
        or slide_number is None
        or isinstance(slide_number, bool)
        or not (1 <= slide_number <= slide_count)
    ):
        raise AIInvalidResponseError(
            "The AI service returned a source reference that does not match this "
            "presentation."
        )
    return None, slide_number


def validate_optional_source_reference(
    document: Document, *, page_number: int | None, slide_number: int | None
) -> tuple[int | None, int | None]:
    """Validate a source reference when supplied; allow both to be omitted."""
    if page_number is None and slide_number is None:
        return None, None
    if page_number is not None and isinstance(page_number, bool):
        raise AIInvalidResponseError(
            "The AI service returned an invalid source reference."
        )
    if slide_number is not None and isinstance(slide_number, bool):
        raise AIInvalidResponseError(
            "The AI service returned an invalid source reference."
        )
    return validate_source_reference(
        document, page_number=page_number, slide_number=slide_number
    )


def normalise_dedupe_text(text: str) -> str:
    cleaned = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(cleaned.split())


def dedupe_hash(text: str) -> str:
    return hashlib.sha256(normalise_dedupe_text(text).encode("utf-8")).hexdigest()


def clean_required_text(value: str, *, field: str, max_chars: int) -> str:
    cleaned = " ".join(str(value).split()).strip()
    if not cleaned:
        raise AIInvalidResponseError(
            f"The AI service returned {field} that is empty or invalid."
        )
    return cleaned[:max_chars]


def clean_optional_text(value: str | None, *, max_chars: int) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(str(value).split()).strip()
    if not cleaned:
        return None
    return cleaned[:max_chars]
