"""Sentence/paragraph-aware chunking with page/slide boundary preservation.

Chunks never span a page or slide boundary. Each chunk carries its source
metadata (page number or slide number and optional section title) so retrieval
citations can point to the real page/slide, and adjacent chunks inside a page
share a configurable overlap measured in characters.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.services.documents.extraction import ExtractedBlock, ExtractedDocument

MIN_CHUNK_SIZE = 50
MAX_SECTION_TITLE_CHARS = 255

_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।])\s+")
_SENTENCE_BOUNDARY = re.compile(r"[.!?।]\s+")


@dataclass(frozen=True)
class ChunkDraft:
    chunk_index: int
    content: str
    token_count: int
    page_number: int | None
    slide_number: int | None
    section_title: str | None


def estimate_token_count(text: str) -> int:
    """Approximate token count (documented estimate: ~4 characters per token).

    No tokenizer call is made during ingestion; the value is only used for
    sizing/reporting and never presented as exact provider token usage.
    """
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, math.ceil(len(stripped) / 4))


def _split_paragraphs(text: str) -> list[str]:
    paragraphs: list[str] = []
    for raw in _PARAGRAPH_SPLIT.split(text.replace("\r\n", "\n").replace("\r", "\n")):
        collapsed = " ".join(raw.split())
        if collapsed:
            paragraphs.append(collapsed)
    return paragraphs


def _split_sentences(paragraph: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(paragraph) if part.strip()]


def _hard_split(unit: str, max_chars: int) -> list[str]:
    """Split a single over-long sentence/word list at word boundaries."""
    if len(unit) <= max_chars:
        return [unit]
    pieces: list[str] = []
    current = ""
    for word in unit.split():
        if len(word) > max_chars:
            if current:
                pieces.append(current)
                current = ""
            # Extremely long token (for example a long URL): hard slice.
            for start in range(0, len(word), max_chars):
                pieces.append(word[start : start + max_chars])
            continue
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                pieces.append(current)
            current = word
    if current:
        pieces.append(current)
    return [piece for piece in pieces if piece]


def _build_units(text: str, max_chars: int) -> list[str]:
    units: list[str] = []
    for paragraph in _split_paragraphs(text):
        for sentence in _split_sentences(paragraph):
            units.extend(_hard_split(sentence, max_chars))
    return units


def _overlap_tail(content: str, limit: int) -> str:
    """Return up to ``limit`` trailing characters, snapped to a boundary."""
    if limit <= 0 or not content:
        return ""
    if len(content) <= limit:
        return content
    candidate = content[-limit:]
    # Prefer starting at a complete sentence when one begins inside the tail.
    boundary = _SENTENCE_BOUNDARY.search(candidate)
    if boundary is not None:
        sentence_tail = candidate[boundary.end() :].strip()
        if sentence_tail and len(sentence_tail) <= limit:
            return sentence_tail
    # Otherwise snap to the first whole word inside the window.
    space_index = candidate.find(" ")
    if space_index != -1 and space_index + 1 < len(candidate):
        word_tail = candidate[space_index + 1 :].strip()
        if word_tail:
            return word_tail
    return candidate.strip()


def chunk_block(
    block: ExtractedBlock, *, chunk_size: int, chunk_overlap: int
) -> list[str]:
    """Split one block's text into chunks no longer than ``chunk_size``."""
    if chunk_size < MIN_CHUNK_SIZE:
        raise ValueError(f"chunk_size must be at least {MIN_CHUNK_SIZE}")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and smaller than chunk_size")

    units = _build_units(block.text, chunk_size)
    if not units:
        return []

    chunks: list[str] = []
    index = 0
    overlap_prefix = ""
    while index < len(units):
        taken: list[str] = []
        used = len(overlap_prefix)
        while index < len(units):
            unit = units[index]
            separator = 1 if (taken or overlap_prefix) else 0
            if used + separator + len(unit) > chunk_size:
                break
            taken.append(unit)
            used += separator + len(unit)
            index += 1

        if not taken:
            # The next unit fits chunk_size but not the available capacity
            # (only possible when overlap consumed too much room): drop the
            # overlap for this chunk and retry without consuming the unit.
            if overlap_prefix:
                overlap_prefix = ""
                continue
            # Defensive: a unit longer than chunk_size should not survive
            # _build_units; take it anyway to guarantee progress.
            taken.append(units[index])
            index += 1

        parts = [overlap_prefix, *taken]
        content = " ".join(part for part in parts if part).strip()
        if len(content) > chunk_size:
            # Should be unreachable with the packing above; trim overlap only.
            content = content[-chunk_size:].strip()
        chunks.append(content)
        overlap_prefix = _overlap_tail(content, chunk_overlap)

    return chunks


def chunk_document(
    extracted: ExtractedDocument, *, chunk_size: int, chunk_overlap: int
) -> list[ChunkDraft]:
    """Chunk every extracted page/slide block, preserving source metadata."""
    drafts: list[ChunkDraft] = []
    chunk_index = 0
    for block in extracted.blocks:
        section_title = (block.section_title or "").strip()[:MAX_SECTION_TITLE_CHARS] or None
        for content in chunk_block(
            block, chunk_size=chunk_size, chunk_overlap=chunk_overlap
        ):
            cleaned = content.strip()
            if not cleaned:
                continue
            drafts.append(
                ChunkDraft(
                    chunk_index=chunk_index,
                    content=cleaned,
                    token_count=estimate_token_count(cleaned),
                    page_number=block.page_number,
                    slide_number=block.slide_number,
                    section_title=section_title,
                )
            )
            chunk_index += 1
    return drafts
