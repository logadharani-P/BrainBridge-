"""Summary generation and storage for study documents."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    AIInvalidResponseError,
    DocumentNotReadyError,
    InvalidDocumentError,
    NotFoundError,
    SectionStructureUnavailableError,
    DocumentTooLargeToSummarizeError,
)
from app.models.document import Document, DocumentChunk, DocumentSummary
from app.models.profile import Profile
from app.schemas.ai import AIResponse
from app.schemas.study import (
    SUMMARY_SCHEMAS,
    DetailedSummaryContent,
    DefinitionsContent,
    KeyPointsContent,
    RevisionNotesContent,
    SectionSummaryContent,
    SegmentNotes,
    ShortSummaryContent,
    SummaryGenerateRequest,
    SummaryGenerateResponse,
    SummaryListOut,
    SummaryOut,
    SummarySection,
)
from app.services.ai.base import AIProvider
from app.services.documents.service import DocumentService
from app.services.study.grounding import (
    SegmentText,
    clean_required_text,
    format_chunk_for_ai,
    pack_chunks,
    validate_optional_source_reference,
)
from app.services.study.prompts import (
    build_notes_condense_request,
    build_section_summary_request,
    build_summary_final_request,
    build_summary_map_request,
)

MAX_SECTIONS_FOR_SUMMARY = 15
MAX_NOTE_CHARS = 600
# Upper bound for the reduce-step note material (inside MAX_MESSAGE_CHARS).
REDUCE_NOTES_MAX_CHARS = 14_000
# Size of one hierarchical condense group (stays well inside MAX_MESSAGE_CHARS).
REDUCE_GROUP_CHARS = 7_000
MAX_CONDENSE_ROUNDS = 6


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _clean_string_list(values: list[str], *, max_items: int) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        item = " ".join(str(value).split()).strip()
        if item:
            cleaned.append(item[:MAX_NOTE_CHARS])
        if len(cleaned) >= max_items:
            break
    return cleaned


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AIInvalidResponseError(message)


class SummaryService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.documents = DocumentService(db, self.settings)

    # ------------------------------------------------------------------
    # Public operations
    # ------------------------------------------------------------------

    def generate(
        self,
        profile: Profile,
        document_id: str,
        payload: SummaryGenerateRequest,
        provider: AIProvider,
    ) -> SummaryGenerateResponse:
        document = self._require_ready_document(profile.id, document_id)
        language = payload.language or profile.preferred_language or "en"
        existing = self._find_summary(document.id, payload.summary_type, language)
        if existing is not None and not payload.regenerate:
            return SummaryGenerateResponse(
                summary=SummaryOut.model_validate(existing), cached=True
            )

        content, raw = self._generate_content(
            document, payload.summary_type, language, provider
        )
        if existing is None:
            existing = DocumentSummary(
                document_id=document.id,
                summary_type=payload.summary_type,
                language=language,
                content=content,
                provider=raw.provider[:32],
                model=raw.model[:64],
            )
            self.db.add(existing)
        else:
            existing.content = content
            existing.provider = raw.provider[:32]
            existing.model = raw.model[:64]
            existing.updated_at = _now()
        self.db.commit()
        self.db.refresh(existing)
        return SummaryGenerateResponse(
            summary=SummaryOut.model_validate(existing), cached=False
        )

    def regenerate(
        self,
        profile: Profile,
        document_id: str,
        summary_id: str,
        provider: AIProvider,
    ) -> SummaryOut:
        document = self._require_ready_document(profile.id, document_id)
        summary = self._require_owned_summary(document.id, summary_id)
        content, raw = self._generate_content(
            document, summary.summary_type, summary.language, provider
        )
        summary.content = content
        summary.provider = raw.provider[:32]
        summary.model = raw.model[:64]
        summary.updated_at = _now()
        self.db.commit()
        self.db.refresh(summary)
        return SummaryOut.model_validate(summary)

    def list_summaries(self, profile: Profile, document_id: str) -> SummaryListOut:
        document = self.documents.require_owned(profile.id, document_id)
        rows = list(
            self.db.scalars(
                select(DocumentSummary)
                .where(DocumentSummary.document_id == document.id)
                .order_by(DocumentSummary.summary_type.asc(), DocumentSummary.language.asc())
            ).all()
        )
        return SummaryListOut(
            items=[SummaryOut.model_validate(row) for row in rows], total=len(rows)
        )

    def get_summary(self, profile: Profile, document_id: str, summary_id: str) -> SummaryOut:
        document = self.documents.require_owned(profile.id, document_id)
        summary = self._require_owned_summary(document.id, summary_id)
        return SummaryOut.model_validate(summary)

    def delete_summary(self, profile: Profile, document_id: str, summary_id: str) -> None:
        document = self.documents.require_owned(profile.id, document_id)
        summary = self._require_owned_summary(document.id, summary_id)
        self.db.delete(summary)
        self.db.commit()

    # ------------------------------------------------------------------
    # Generation internals
    # ------------------------------------------------------------------

    def _require_ready_document(self, profile_id: str, document_id: str) -> Document:
        document = self.documents.require_owned(profile_id, document_id)
        if document.status != "ready":
            raise DocumentNotReadyError()
        return document

    def _find_summary(
        self, document_id: str, summary_type: str, language: str
    ) -> DocumentSummary | None:
        return self.db.scalar(
            select(DocumentSummary).where(
                DocumentSummary.document_id == document_id,
                DocumentSummary.summary_type == summary_type,
                DocumentSummary.language == language,
            )
        )

    def _require_owned_summary(self, document_id: str, summary_id: str) -> DocumentSummary:
        summary = self.db.scalar(
            select(DocumentSummary).where(
                DocumentSummary.id == summary_id,
                DocumentSummary.document_id == document_id,
            )
        )
        if summary is None:
            raise NotFoundError("Summary not found.", code="summary_not_found")
        return summary

    def _chunks_for(self, document: Document) -> list[DocumentChunk]:
        chunks = list(
            self.db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document.id)
                .order_by(DocumentChunk.chunk_index.asc())
            ).all()
        )
        if not chunks:
            raise InvalidDocumentError(
                "This document has no extracted text to summarise."
            )
        return chunks

    def _generate_content(
        self,
        document: Document,
        summary_type: str,
        language: str,
        provider: AIProvider,
    ) -> tuple[dict[str, Any], AIResponse]:
        chunks = self._chunks_for(document)
        if summary_type == "section":
            return self._generate_section_content(document, chunks, language, provider)

        schema = SUMMARY_SCHEMAS[summary_type]
        segments = pack_chunks(
            chunks,
            document,
            max_chars=self.settings.summary_segment_chars,
            max_segments=self.settings.summary_max_segments,
        )
        if not segments:
            raise InvalidDocumentError("This document has no extracted text to summarise.")

        if len(segments) == 1:
            request = build_summary_final_request(
                document,
                summary_type=summary_type,
                language=language,
                material=segments[0].text,
                from_notes=False,
            )
            structured = provider.generate_structured(request, schema)
            data = structured.data
            raw = structured.response
        else:
            notes = self._map_notes(document, segments, language, provider)
            notes = self._condense_notes(document, notes, language, provider)
            reduce_material = "\n".join(f"- {note}" for note in notes)
            request = build_summary_final_request(
                document,
                summary_type=summary_type,
                language=language,
                material=reduce_material,
                from_notes=True,
            )
            structured = provider.generate_structured(request, schema)
            data = structured.data
            raw = structured.response

        content = self._sanitise_content(document, summary_type, data)
        return content, raw

    def _map_notes(
        self,
        document: Document,
        segments: list[SegmentText],
        language: str,
        provider: AIProvider,
    ) -> list[str]:
        notes: list[str] = []
        total = len(segments)
        for index, segment in enumerate(segments, start=1):
            request = build_summary_map_request(
                document,
                segment,
                language=language,
                segment_number=index,
                segment_total=total,
            )
            structured = provider.generate_structured(request, SegmentNotes)
            cleaned = _clean_string_list(structured.data.notes, max_items=12)
            _require(
                bool(cleaned),
                "The AI service returned an empty intermediate summary.",
            )
            notes.extend(cleaned)
        return notes

    def _condense_notes(
        self,
        document: Document,
        notes: list[str],
        language: str,
        provider: AIProvider,
    ) -> list[str]:
        """Hierarchically condense notes until the complete set fits one prompt.

        Never truncates or silently drops map notes: when the combined notes
        exceed the reduce budget, notes are grouped and every group is
        condensed by the model before the next round.
        """
        current = list(notes)
        for _round in range(MAX_CONDENSE_ROUNDS):
            material = "\n".join(f"- {note}" for note in current)
            if len(material) <= REDUCE_NOTES_MAX_CHARS:
                return current
            if not current:
                break

            groups: list[list[str]] = []
            group: list[str] = []
            group_size = 0
            for note in current:
                extra = len(note) + 3
                if group and group_size + extra > REDUCE_GROUP_CHARS:
                    groups.append(group)
                    group, group_size = [], 0
                group.append(note)
                group_size += extra
            if group:
                groups.append(group)

            before_size = sum(len(note) + 3 for note in current)
            condensed: list[str] = []
            for index, group_notes in enumerate(groups, start=1):
                request = build_notes_condense_request(
                    document,
                    language=language,
                    notes=group_notes,
                    group_number=index,
                    group_total=len(groups),
                )
                structured = provider.generate_structured(request, SegmentNotes)
                cleaned = _clean_string_list(structured.data.notes, max_items=10)
                _require(
                    bool(cleaned),
                    "The AI service returned empty intermediate notes while "
                    "condensing this document.",
                )
                condensed.extend(cleaned)

            after_size = sum(len(note) + 3 for note in condensed)
            if after_size >= before_size:
                # One group made no progress; try once more only when the
                # grouping reduced the item count, otherwise fail honestly.
                if len(condensed) >= len(current):
                    raise DocumentTooLargeToSummarizeError(
                        "This document's extracted notes are too large to condense "
                        "for a final summary. Try splitting the document."
                    )
            current = condensed

        raise DocumentTooLargeToSummarizeError(
            "This document is too large to summarise within the configured limits. "
            "Try splitting the document."
        )

    def _generate_section_content(
        self,
        document: Document,
        chunks: list[DocumentChunk],
        language: str,
        provider: AIProvider,
    ) -> tuple[dict[str, Any], AIResponse]:
        grouped: dict[str, list[DocumentChunk]] = {}
        for chunk in chunks:
            title = (chunk.section_title or "").strip()
            if not title:
                continue
            grouped.setdefault(title, []).append(chunk)
        if not grouped:
            raise SectionStructureUnavailableError()
        if len(grouped) > MAX_SECTIONS_FOR_SUMMARY:
            raise DocumentTooLargeToSummarizeError(
                f"This document has more than {MAX_SECTIONS_FOR_SUMMARY} sections, which "
                "is too many to summarise in one request."
            )

        sections: list[dict[str, Any]] = []
        last_raw: AIResponse | None = None
        for heading, section_chunks in grouped.items():
            blocks = [format_chunk_for_ai(chunk, document) for chunk in section_chunks]
            if any(len(block) > self.settings.summary_segment_chars for block in blocks):
                raise DocumentTooLargeToSummarizeError(
                    "A section of this document is too large to summarise with the "
                    "current SUMMARY_SEGMENT_CHARS setting."
                )
            segment_text = "\n\n".join(blocks)
            if len(segment_text) <= self.settings.summary_segment_chars:
                request = build_section_summary_request(
                    document,
                    language=language,
                    section_title=heading,
                    section_text=segment_text,
                )
                structured = provider.generate_structured(request, SummarySection)
                section = structured.data
                last_raw = structured.response
            else:
                section_segments: list[SegmentText] = []
                current_blocks: list[str] = []
                current_chunks: list[DocumentChunk] = []
                current_len = 0
                for chunk, block in zip(section_chunks, blocks):
                    extra = len(block) + (2 if current_blocks else 0)
                    if current_blocks and (
                        current_len + extra > self.settings.summary_segment_chars
                    ):
                        section_segments.append(
                            SegmentText(
                                text="\n\n".join(current_blocks),
                                chunks=tuple(current_chunks),
                            )
                        )
                        current_blocks, current_chunks, current_len = [], [], 0
                        extra = len(block)
                    current_blocks.append(block)
                    current_chunks.append(chunk)
                    current_len += extra
                if current_blocks:
                    section_segments.append(
                        SegmentText(
                            text="\n\n".join(current_blocks),
                            chunks=tuple(current_chunks),
                        )
                    )
                notes = self._map_notes(document, section_segments, language, provider)
                notes = self._condense_notes(document, notes, language, provider)
                request = build_section_summary_request(
                    document,
                    language=language,
                    section_title=heading,
                    section_text="\n".join(f"- {note}" for note in notes),
                    from_notes=True,
                )
                structured = provider.generate_structured(request, SummarySection)
                section = structured.data
                last_raw = structured.response

            summary_text = clean_required_text(
                section.summary, field="a section summary", max_chars=1500
            )
            key_points = _clean_string_list(section.key_points, max_items=6)
            sections.append(
                {
                    "heading": heading[:160],
                    "summary": summary_text,
                    "key_points": key_points,
                }
            )

        _require(last_raw is not None, "The AI service did not return a summary.")
        return {"sections": sections}, last_raw

    # ------------------------------------------------------------------
    # Validation / sanitising of structured model output
    # ------------------------------------------------------------------

    @staticmethod
    def _sanitise_content(
        document: Document, summary_type: str, data: Any
    ) -> dict[str, Any]:
        if summary_type == "short":
            _require(isinstance(data, ShortSummaryContent), "Invalid summary format.")
            title = clean_required_text(data.title, field="a title", max_chars=200)
            overview = clean_required_text(
                data.overview, field="an overview", max_chars=2000
            )
            points = _clean_string_list(data.key_points, max_items=8)
            _require(bool(points), "The AI service returned a summary without key points.")
            return {"title": title, "overview": overview, "key_points": points}

        if summary_type == "detailed":
            _require(isinstance(data, DetailedSummaryContent), "Invalid summary format.")
            return {
                "title": clean_required_text(data.title, field="a title", max_chars=200),
                "overview": clean_required_text(
                    data.overview, field="an overview", max_chars=2000
                ),
                "sections": SummaryService._sanitise_sections(data.sections),
            }

        if summary_type == "section":
            _require(isinstance(data, SectionSummaryContent), "Invalid summary format.")
            return {"sections": SummaryService._sanitise_sections(data.sections)}

        if summary_type == "key_points":
            _require(isinstance(data, KeyPointsContent), "Invalid summary format.")
            title = clean_required_text(data.title, field="a title", max_chars=200)
            items: list[dict[str, Any]] = []
            for item in data.key_points:
                text = clean_required_text(item.text, field="a key point", max_chars=600)
                page_number, slide_number = validate_optional_source_reference(
                    document,
                    page_number=item.page_number,
                    slide_number=item.slide_number,
                )
                items.append(
                    {
                        "text": text,
                        "page_number": page_number,
                        "slide_number": slide_number,
                    }
                )
            _require(bool(items), "The AI service returned no key points.")
            return {"title": title, "key_points": items}

        if summary_type == "definitions":
            _require(isinstance(data, DefinitionsContent), "Invalid summary format.")
            title = clean_required_text(data.title, field="a title", max_chars=200)
            definitions: list[dict[str, Any]] = []
            for item in data.definitions:
                term = clean_required_text(item.term, field="a definition term", max_chars=160)
                definition = clean_required_text(
                    item.definition, field="a definition", max_chars=800
                )
                page_number, slide_number = validate_optional_source_reference(
                    document,
                    page_number=item.page_number,
                    slide_number=item.slide_number,
                )
                definitions.append(
                    {
                        "term": term,
                        "definition": definition,
                        "page_number": page_number,
                        "slide_number": slide_number,
                    }
                )
            _require(bool(definitions), "The AI service returned no definitions.")
            return {"title": title, "definitions": definitions}

        if summary_type == "revision_notes":
            _require(isinstance(data, RevisionNotesContent), "Invalid summary format.")
            title = clean_required_text(data.title, field="a title", max_chars=200)
            quick_review = _clean_string_list(data.quick_review, max_items=8)
            sections: list[dict[str, Any]] = []
            for section in data.sections:
                heading = clean_required_text(
                    section.heading, field="a revision heading", max_chars=160
                )
                notes = _clean_string_list(section.notes, max_items=10)
                _require(bool(notes), "The AI service returned a revision section without notes.")
                sections.append({"heading": heading, "notes": notes})
            _require(
                bool(quick_review) and bool(sections),
                "The AI service returned incomplete revision notes.",
            )
            return {"title": title, "quick_review": quick_review, "sections": sections}

        raise AIInvalidResponseError("Unsupported summary type.")

    @staticmethod
    def _sanitise_sections(sections: list[Any]) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for section in sections:
            heading = clean_required_text(
                section.heading, field="a section heading", max_chars=160
            )
            summary = clean_required_text(
                section.summary, field="a section summary", max_chars=1500
            )
            key_points = _clean_string_list(section.key_points, max_items=6)
            cleaned.append(
                {"heading": heading, "summary": summary, "key_points": key_points}
            )
        _require(bool(cleaned), "The AI service returned a summary without sections.")
        return cleaned
