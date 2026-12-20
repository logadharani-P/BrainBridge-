"""Practice question / MCQ generation, listing and answer submission."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    AIInvalidResponseError,
    ConflictError,
    DocumentNotReadyError,
    InvalidDocumentError,
    NotFoundError,
)
from app.models.document import Document, DocumentChunk, PracticeQuestion
from app.models.profile import Profile
from app.schemas.ai import AIResponse
from app.schemas.study import (
    PracticeAnswerIn,
    PracticeQuestionBatch,
    PracticeQuestionGenerateRequest,
    PracticeQuestionGenerateResponse,
    PracticeQuestionListOut,
    PracticeQuestionOut,
    PracticeQuestionResult,
    PracticeSubmitRequest,
    PracticeSubmitResponse,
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
from app.services.study.prompts import build_practice_question_request

MAX_RESOURCE_SEGMENTS = 4
MAX_LIST_LIMIT = 100
MCQ_OPTION_COUNT = 4


class PracticeQuestionService:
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
        payload: PracticeQuestionGenerateRequest,
        provider: AIProvider,
    ) -> PracticeQuestionGenerateResponse:
        document = self._require_ready_document(profile.id, document_id)
        language = payload.language or profile.preferred_language or "en"
        allowed_types = set(payload.question_types)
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
            request = build_practice_question_request(
                document,
                language=language,
                count=segment_count,
                question_types=list(payload.question_types),
                segment_text=segment.text,
            )
            structured = provider.generate_structured(request, PracticeQuestionBatch)
            raw: AIResponse = structured.response
            for item in structured.data.questions:
                validated = self._validate_question(
                    document, item, allowed_types=allowed_types
                )
                if validated["dedupe_hash"] in batch_hashes:
                    skipped_count += 1
                    continue
                batch_hashes.add(validated["dedupe_hash"])
                validated["provider"] = raw.provider[:32]
                validated["model"] = raw.model[:64]
                candidates.append(validated)

        existing_hashes = set(
            self.db.scalars(
                select(PracticeQuestion.dedupe_hash).where(
                    PracticeQuestion.document_id == document.id
                )
            ).all()
        )
        new_questions: list[PracticeQuestion] = []
        for candidate in candidates:
            if candidate["dedupe_hash"] in existing_hashes:
                skipped_count += 1
                continue
            if len(new_questions) >= payload.count:
                break
            existing_hashes.add(candidate["dedupe_hash"])
            new_questions.append(
                PracticeQuestion(
                    document_id=document.id,
                    question_type=candidate["question_type"],
                    question=candidate["question"],
                    options=candidate["options"],
                    correct_answer=candidate["correct_answer"],
                    explanation=candidate["explanation"],
                    difficulty=candidate["difficulty"],
                    topic=candidate["topic"],
                    page_number=candidate["page_number"],
                    slide_number=candidate["slide_number"],
                    language=language,
                    provider=candidate["provider"],
                    model=candidate["model"],
                    dedupe_hash=candidate["dedupe_hash"],
                )
            )

        if new_questions:
            self.db.add_all(new_questions)
            try:
                self.db.commit()
            except IntegrityError:
                self.db.rollback()
                raise ConflictError(
                    "Practice questions for this document changed while generating. "
                    "Please try again."
                ) from None
            for question in new_questions:
                self.db.refresh(question)

        total = int(
            self.db.scalar(
                select(func.count(PracticeQuestion.id)).where(
                    PracticeQuestion.document_id == document.id
                )
            )
            or 0
        )
        return PracticeQuestionGenerateResponse(
            questions=[
                PracticeQuestionOut.model_validate(question)
                for question in new_questions
            ],
            created_count=len(new_questions),
            skipped_count=skipped_count,
            total_count=total,
        )

    @staticmethod
    def _validate_question(
        document: Document, item: Any, *, allowed_types: set[str]
    ) -> dict[str, Any]:
        if item.question_type not in allowed_types:
            raise AIInvalidResponseError(
                "The AI service returned a question type that was not requested."
            )
        question = clean_required_text(
            item.question, field="a practice question", max_chars=600
        )
        explanation = clean_required_text(
            item.explanation, field="a practice explanation", max_chars=800
        )
        topic = clean_optional_text(item.topic, max_chars=80)
        page_number, slide_number = validate_source_reference(
            document, page_number=item.page_number, slide_number=item.slide_number
        )

        options: list[str] | None
        if item.question_type == "mcq":
            raw_options = item.options
            if not isinstance(raw_options, list) or len(raw_options) != MCQ_OPTION_COUNT:
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-choice question without exactly "
                    "four options."
                )
            options = [
                clean_required_text(option, field="a multiple-choice option", max_chars=300)
                for option in raw_options
            ]
            if len({option.casefold() for option in options}) != MCQ_OPTION_COUNT:
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-choice question with duplicate "
                    "options."
                )
            correct_answer = " ".join(str(item.correct_answer).split()).strip()
            if correct_answer not in options:
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-choice answer that does not match "
                    "any option."
                )
        else:
            if item.options not in (None, []):
                raise AIInvalidResponseError(
                    "The AI service returned options for an open-ended question."
                )
            options = None
            correct_answer = clean_required_text(
                item.correct_answer, field="a model answer", max_chars=600
            )

        return {
            "question_type": item.question_type,
            "question": question,
            "options": options,
            "correct_answer": correct_answer,
            "explanation": explanation,
            "difficulty": item.difficulty,
            "topic": topic,
            "page_number": page_number,
            "slide_number": slide_number,
            "dedupe_hash": dedupe_hash(question),
        }

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def list_questions(
        self,
        profile: Profile,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> PracticeQuestionListOut:
        document = self.documents.require_owned(profile.id, document_id)
        limit = max(1, min(limit, MAX_LIST_LIMIT))
        offset = max(0, offset)
        total = int(
            self.db.scalar(
                select(func.count(PracticeQuestion.id)).where(
                    PracticeQuestion.document_id == document.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(PracticeQuestion)
                .where(PracticeQuestion.document_id == document.id)
                .order_by(PracticeQuestion.created_at.asc(), PracticeQuestion.id.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        # PracticeQuestionOut deliberately excludes correct_answer and explanation.
        return PracticeQuestionListOut(
            items=[PracticeQuestionOut.model_validate(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_question(
        self, profile: Profile, document_id: str, question_id: str
    ) -> PracticeQuestionOut:
        document = self.documents.require_owned(profile.id, document_id)
        question = self._require_owned_question(document.id, question_id)
        return PracticeQuestionOut.model_validate(question)

    # ------------------------------------------------------------------
    # Submission / grading
    # ------------------------------------------------------------------

    def submit(
        self,
        profile: Profile,
        document_id: str,
        payload: PracticeSubmitRequest,
    ) -> PracticeSubmitResponse:
        document = self.documents.require_owned(profile.id, document_id)
        wanted_ids = [answer.question_id for answer in payload.answers]
        rows = list(
            self.db.scalars(
                select(PracticeQuestion).where(
                    PracticeQuestion.document_id == document.id,
                    PracticeQuestion.id.in_(wanted_ids),
                )
            ).all()
        )
        by_id = {row.id: row for row in rows}
        if len(by_id) != len(wanted_ids):
            raise NotFoundError(
                "Practice question not found.", code="practice_question_not_found"
            )

        results: list[PracticeQuestionResult] = []
        auto_total = 0
        auto_correct = 0
        self_review_total = 0
        for answer in payload.answers:
            question = by_id[answer.question_id]
            submitted = " ".join(answer.answer.split()).strip()
            if question.question_type == "mcq":
                auto_total += 1
                is_correct = submitted == question.correct_answer
                if is_correct:
                    auto_correct += 1
                results.append(
                    PracticeQuestionResult(
                        question_id=question.id,
                        question_type=question.question_type,  # type: ignore[arg-type]
                        submitted_answer=submitted,
                        is_correct=is_correct,
                        grading="auto",
                        correct_answer=question.correct_answer,
                        explanation=question.explanation,
                    )
                )
            else:
                self_review_total += 1
                results.append(
                    PracticeQuestionResult(
                        question_id=question.id,
                        question_type=question.question_type,  # type: ignore[arg-type]
                        submitted_answer=submitted,
                        is_correct=None,
                        grading="self_review",
                        correct_answer=question.correct_answer,
                        explanation=question.explanation,
                    )
                )

        return PracticeSubmitResponse(
            total_submitted=len(results),
            auto_graded_total=auto_total,
            auto_graded_correct=auto_correct,
            self_review_total=self_review_total,
            results=results,
        )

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

    def _require_owned_question(
        self, document_id: str, question_id: str
    ) -> PracticeQuestion:
        question = self.db.scalar(
            select(PracticeQuestion).where(
                PracticeQuestion.id == question_id,
                PracticeQuestion.document_id == document_id,
            )
        )
        if question is None:
            raise NotFoundError(
                "Practice question not found.", code="practice_question_not_found"
            )
        return question
