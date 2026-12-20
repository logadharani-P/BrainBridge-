"""Document retrieval (RAG), grounded prompt context and citation validation.

Retrieval is always scoped to the authenticated student's ready documents.
On PostgreSQL pgvector's cosine-distance operator (``<=>``) orders candidates
in the database; on SQLite (development/tests) cosine similarity is computed in
Python over the student's stored chunks. Both paths apply the configured
top-K and similarity threshold and never return chunks from other students.

Citations are only accepted when they match a chunk that was actually
retrieved for this request. Invented or altered citation markers returned by a
model are removed before the answer is shown or saved.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import cast, literal, select
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk

_SENTENCE_PUNCTUATION = re.compile(r"\s+([.,;:!?])")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_STRICT_CITATION = re.compile(
    r"\[([^\[\]\n]{1,200}?),\s*(page|slide)\s+(\d{1,6})\]", re.IGNORECASE
)
MAX_CITATION_LABEL_CHARS = 255


@dataclass(frozen=True)
class RetrievedChunk:
    document_id: str
    document_name: str
    file_type: str
    chunk_index: int
    content: str
    page_number: int | None
    slide_number: int | None
    section_title: str | None
    similarity: float

    @property
    def citation_label(self) -> str:
        """Canonical citation marker used in grounded answers."""
        if self.file_type == "pdf" and self.page_number is not None:
            return f"[{self.document_name}, Page {self.page_number}]"
        if self.slide_number is not None:
            return f"[{self.document_name}, Slide {self.slide_number}]"
        if self.page_number is not None:
            return f"[{self.document_name}, Page {self.page_number}]"
        return f"[{self.document_name}]"

    @property
    def citation_key(self) -> str:
        """Case/whitespace-insensitive inner text used to validate model citations."""
        return _normalise_citation_key(self.citation_label[1:-1])

    def as_citation(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "document_name": self.document_name,
            "file_type": self.file_type,
            "page_number": self.page_number,
            "slide_number": self.slide_number,
            "label": self.citation_label,
            "section_title": self.section_title,
            "chunk_index": self.chunk_index,
        }


def _normalise_citation_key(value: str) -> str:
    return " ".join(value.split()).casefold()


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right):
        dot += a * b
        left_norm += a * a
        right_norm += b * b
    if left_norm <= 0.0 or right_norm <= 0.0:
        return 0.0
    return dot / (math.sqrt(left_norm) * math.sqrt(right_norm))


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(value):.8f}" for value in vector) + "]"


def retrieve_chunks(
    db: Session,
    *,
    profile_id: str,
    document_ids: Sequence[str],
    query_vector: Sequence[float],
    top_k: int,
    similarity_threshold: float,
) -> list[RetrievedChunk]:
    """Return up to ``top_k`` chunks from the student's ready documents."""
    if top_k <= 0 or not document_ids or not query_vector:
        return []

    threshold = max(0.0, min(1.0, float(similarity_threshold)))
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        return _retrieve_postgres(
            db,
            profile_id=profile_id,
            document_ids=document_ids,
            query_vector=query_vector,
            top_k=top_k,
            threshold=threshold,
        )
    return _retrieve_python(
        db,
        profile_id=profile_id,
        document_ids=document_ids,
        query_vector=query_vector,
        top_k=top_k,
        threshold=threshold,
    )


def _base_filters(profile_id: str, document_ids: Sequence[str]) -> list[Any]:
    return [
        Document.profile_id == profile_id,
        Document.status == "ready",
        Document.id.in_(list(document_ids)),
        DocumentChunk.embedding.isnot(None),
    ]


def _retrieve_python(
    db: Session,
    *,
    profile_id: str,
    document_ids: Sequence[str],
    query_vector: Sequence[float],
    top_k: int,
    threshold: float,
) -> list[RetrievedChunk]:
    rows = db.execute(
        select(DocumentChunk, Document.filename, Document.file_type)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(*_base_filters(profile_id, document_ids))
    ).all()

    scored: list[RetrievedChunk] = []
    for chunk, filename, file_type in rows:
        embedding = chunk.embedding
        if not embedding or len(embedding) != len(query_vector):
            continue
        similarity = cosine_similarity(query_vector, embedding)
        if similarity < threshold:
            continue
        scored.append(
            RetrievedChunk(
                document_id=chunk.document_id,
                document_name=filename,
                file_type=file_type,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                page_number=chunk.page_number,
                slide_number=chunk.slide_number,
                section_title=chunk.section_title,
                similarity=similarity,
            )
        )
    scored.sort(key=lambda item: (-item.similarity, item.document_id, item.chunk_index))
    return scored[:top_k]


def _retrieve_postgres(
    db: Session,
    *,
    profile_id: str,
    document_ids: Sequence[str],
    query_vector: Sequence[float],
    top_k: int,
    threshold: float,
) -> list[RetrievedChunk]:
    from pgvector.sqlalchemy import Vector

    vector_type = Vector(len(query_vector))
    query_literal = cast(literal(_vector_literal(query_vector)), vector_type)
    distance = DocumentChunk.embedding.op("<=>")(query_literal)
    rows = db.execute(
        select(DocumentChunk, Document.filename, Document.file_type, distance.label("distance"))
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            *_base_filters(profile_id, document_ids),
            distance <= (1.0 - threshold),
        )
        .order_by(distance.asc(), Document.id.asc(), DocumentChunk.chunk_index.asc())
        .limit(top_k)
    ).all()

    results: list[RetrievedChunk] = []
    for chunk, filename, file_type, raw_distance in rows:
        try:
            similarity = 1.0 - float(raw_distance)
        except (TypeError, ValueError):
            continue
        results.append(
            RetrievedChunk(
                document_id=chunk.document_id,
                document_name=filename,
                file_type=file_type,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                page_number=chunk.page_number,
                slide_number=chunk.slide_number,
                section_title=chunk.section_title,
                similarity=similarity,
            )
        )
    return results


def build_context(
    retrieved: Sequence[RetrievedChunk], max_chars: int
) -> tuple[str, list[RetrievedChunk]]:
    """Pack retrieved excerpts into a bounded context string.

    Excerpts that do not fit the configured character budget are omitted
    (never partially included), and the included list is returned alongside the
    text so citations can be validated against exactly what the model saw.
    """
    if max_chars <= 0:
        return "", []
    blocks: list[str] = []
    included: list[RetrievedChunk] = []
    used = 0
    for chunk in retrieved:
        block = f"{chunk.citation_label}\n{chunk.content}"
        added = len(block) + (2 if blocks else 0)
        if used + added > max_chars:
            continue
        blocks.append(block)
        included.append(chunk)
        used += added
    return "\n\n".join(blocks), included


def sources_from_chunks(retrieved: Sequence[RetrievedChunk]) -> list[dict[str, Any]]:
    """Unique retrieved sources (one per document page/slide, in rank order)."""
    seen: set[str] = set()
    sources: list[dict[str, Any]] = []
    for chunk in retrieved:
        key = chunk.citation_key
        if key in seen:
            continue
        seen.add(key)
        sources.append(chunk.as_citation())
    return sources


def extract_citations(
    answer_text: str, retrieved: Sequence[RetrievedChunk]
) -> tuple[str, list[dict[str, Any]]]:
    """Validate citation markers against retrieved chunks.

    Markers that do not match a retrieved document/page/slide are invented or
    altered and are removed from the text. Returns ``(clean_text, citations)``
    where citations are de-duplicated in order of first appearance.
    """
    allowed: dict[str, RetrievedChunk] = {}
    for chunk in retrieved:
        allowed.setdefault(chunk.citation_key, chunk)

    citations: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    pieces: list[str] = []
    last_index = 0
    removed_any = False
    for match in _STRICT_CITATION.finditer(answer_text):
        name = match.group(1)
        kind = match.group(2).capitalize()
        number = match.group(3)
        key = _normalise_citation_key(f"{name}, {kind} {number}")
        chunk = allowed.get(key)
        pieces.append(answer_text[last_index : match.start()])
        if chunk is not None:
            pieces.append(chunk.citation_label)
            if key not in seen_keys:
                seen_keys.add(key)
                citations.append(chunk.as_citation())
        else:
            removed_any = True
        last_index = match.end()
    pieces.append(answer_text[last_index:])
    cleaned = "".join(pieces)

    if removed_any:
        cleaned = _SENTENCE_PUNCTUATION.sub(r"\1", cleaned)
        cleaned = _MULTI_SPACE.sub(" ", cleaned)
        cleaned = "\n".join(line.rstrip() for line in cleaned.splitlines())
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

    return cleaned, citations


def select_context_budget(system_prefix: str, *, configured_context_chars: int) -> int:
    """Respect both the configured RAG budget and the AI request schema cap."""
    from app.schemas.ai import MAX_SYSTEM_INSTRUCTION_CHARS

    available = MAX_SYSTEM_INSTRUCTION_CHARS - len(system_prefix) - 300
    return max(0, min(configured_context_chars, available))
