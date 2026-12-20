"""Flashcard generation and storage for study documents."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    ConflictError,
    DocumentNotReadyError,
    InvalidDocumentError,
    NotFoundError,
)
from app.models.document import Document, DocumentChunk, Flashcard
from app.models.profile import Profile
from app.schemas.ai import AIResponse
from app.schemas.study import (
    FlashcardBatch,
    FlashcardGenerateRequest,
    FlashcardGenerateResponse,
    FlashcardListOut,
    FlashcardOut,
)
from app.services.ai.base import AIProvider
from app.services.documents.service import DocumentService
from app.services.study.grounding import (
    clean_optional_text,
    clean_required_text,
    dedupe_hash,
    pack_chunks,
    spread_segments,
    validate_source_reference,
)
from app.services.study.prompts import build_flashcard_request

MAX_RESOURCE_SEGMENTS = 4
MAX_LIST_LIMIT = 100


class FlashcardService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.documents = DocumentService(db, self.settings)

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    def generate(
        self,
        profile: Profile,
        document_id: str,
        payload: FlashcardGenerateRequest,
        provider: AIProvider,
    ) -> FlashcardGenerateResponse:
        document = self._require_ready_document(profile.id, document_id)
        language = payload.language or profile.preferred_language or "en"
        chunks = self._chunks_for(document)
        segments = pack_chunks(
            chunks,
            document,
            max_chars=self.settings.summary_segment_chars,
            max_segments=self.settings.summary_max_segments,
        )
        if not segments:
            raise InvalidDocumentError("This document has no extracted text.")

        selected = spread_segments(segments, MAX_RESOURCE_SEGMENTS)
        per_segment: list[int] = []
        base, remainder = divmod(payload.count, len(selected))
        for index in range(len(selected)):
            per_segment.append(base + (1 if index < remainder else 0))

        candidates: list[dict[str, Any]] = []
        batch_hashes: set[str] = set()
        skipped_count = 0
        for segment, segment_count in zip(selected, per_segment):
            if segment_count <= 0:
                continue
            request = build_flashcard_request(
                document,
                language=language,
                count=segment_count,
                segment_text=segment.text,
            )
            structured = provider.generate_structured(request, FlashcardBatch)
            raw: AIResponse = structured.response
            for item in structured.data.flashcards:
                validated = self._validate_card(document, item)
                if validated["dedupe_hash"] in batch_hashes:
                    skipped_count += 1
                    continue
                batch_hashes.add(validated["dedupe_hash"])
                validated["provider"] = raw.provider[:32]
                validated["model"] = raw.model[:64]
                candidates.append(validated)

        existing_hashes = set(
            self.db.scalars(
                select(Flashcard.dedupe_hash).where(
                    Flashcard.document_id == document.id
                )
            ).all()
        )
        new_cards: list[Flashcard] = []
        for candidate in candidates:
            if candidate["dedupe_hash"] in existing_hashes:
                skipped_count += 1
                continue
            if len(new_cards) >= payload.count:
                break
            existing_hashes.add(candidate["dedupe_hash"])
            new_cards.append(
                Flashcard(
                    document_id=document.id,
                    question=candidate["question"],
                    answer=candidate["answer"],
                    explanation=candidate["explanation"],
                    topic=candidate["topic"],
                    page_number=candidate["page_number"],
                    slide_number=candidate["slide_number"],
                    language=language,
                    provider=candidate["provider"],
                    model=candidate["model"],
                    dedupe_hash=candidate["dedupe_hash"],
                )
            )

        if new_cards:
            self.db.add_all(new_cards)
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                raise ConflictError(
                    "Flashcards for this document changed while generating. Please try again."
                ) from None
            for card in new_cards:
                self.db.refresh(card)

        total = int(
            self.db.scalar(
                select(func.count(Flashcard.id)).where(
                    Flashcard.document_id == document.id
                )
            )
            or 0
        )
        return FlashcardGenerateResponse(
            flashcards=[FlashcardOut.model_validate(card) for card in new_cards],
            created_count=len(new_cards),
            skipped_count=skipped_count,
            total_count=total,
        )

    @staticmethod
    def _validate_card(document: Document, item: Any) -> dict[str, Any]:
        question = clean_required_text(
            item.question, field="a flashcard question", max_chars=300
        )
        answer = clean_required_text(item.answer, field="a flashcard answer", max_chars=600)
        explanation = clean_optional_text(item.explanation, max_chars=600)
        topic = clean_optional_text(item.topic, max_chars=80)
        page_number, slide_number = validate_source_reference(
            document, page_number=item.page_number, slide_number=item.slide_number
        )
        return {
            "question": question,
            "answer": answer,
            "explanation": explanation,
            "topic": topic,
            "page_number": page_number,
            "slide_number": slide_number,
            "dedupe_hash": dedupe_hash(question),
        }

    # ------------------------------------------------------------------
    # Queries / deletion
    # ------------------------------------------------------------------

    def list_flashcards(
        self,
        profile: Profile,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> FlashcardListOut:
        document = self.documents.require_owned(profile.id, document_id)
        limit = max(1, min(limit, MAX_LIST_LIMIT))
        offset = max(0, offset)
        total = int(
            self.db.scalar(
                select(func.count(Flashcard.id)).where(
                    Flashcard.document_id == document.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(Flashcard)
                .where(Flashcard.document_id == document.id)
                .order_by(Flashcard.created_at.asc(), Flashcard.id.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return FlashcardListOut(
            items=[FlashcardOut.model_validate(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_flashcard(
        self, profile: Profile, document_id: str, flashcard_id: str
    ) -> FlashcardOut:
        document = self.documents.require_owned(profile.id, document_id)
        card = self._require_owned_card(document.id, flashcard_id)
        return FlashcardOut.model_validate(card)

    def delete_flashcard(
        self, profile: Profile, document_id: str, flashcard_id: str
    ) -> None:
        document = self.documents.require_owned(profile.id, document_id)
        card = self._require_owned_card(document.id, flashcard_id)
        self.db.delete(card)
        self.db.commit()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _require_ready_document(self, profile_id: str, document_id: str) -> Document:
        document = self.documents.require_owned(profile_id, document_id)
        if document.status != "ready":
            raise DocumentNotReadyError()
        return document

    def _chunks_for(self, document: Document) -> list[DocumentChunk]:
        chunks = list(
            self.db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document.id)
                .order_by(DocumentChunk.chunk_index.asc())
            ).all()
        )
        if not chunks:
            raise InvalidDocumentError("This document has no extracted text.")
        return chunks

    def _require_owned_card(self, document_id: str, flashcard_id: str) -> Flashcard:
        card = self.db.scalar(
            select(Flashcard).where(
                Flashcard.id == flashcard_id,
                Flashcard.document_id == document_id,
            )
        )
        if card is None:
            raise NotFoundError("Flashcard not found.", code="flashcard_not_found")
        return card
