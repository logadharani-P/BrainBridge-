"""Assessment generation, attempt lifecycle, grading, results and history.

Security invariants:
- every query is scoped through the authenticated profile id; foreign or
  missing ids return 404 without revealing whether they exist;
- correct answers, rubrics and explanations are never returned before submit;
- grading and scoring happen only here on the server;
- submission atomically claims the attempt, stores answers/totals and awards
  XP/achievements in one transaction; retries return the stored result.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    AIInvalidResponseError,
    AIProviderError,
    AssessmentNotSubmittedError,
    ConflictError,
    DocumentNotReadyError,
    InvalidAssessmentAnswerError,
    InvalidDocumentError,
    NotFoundError,
)
from app.database.base import new_uuid
from app.models.assessment import (
    Assessment,
    AssessmentAttempt,
    AssessmentQuestion,
    AttemptAnswer,
)
from app.models.document import Document, DocumentChunk
from app.models.gamification import XpTransaction
from app.models.profile import Profile
from app.schemas.assessment import (
    AIQuestionBatch,
    AIQuestionItem,
    AIMistakeExplanation,
    AssessmentDashboardOut,
    AssessmentDetailOut,
    AssessmentListOut,
    AssessmentOut,
    AssessmentQuestionPublicOut,
    AssessmentStatsOut,
    AttemptAnswerReviewOut,
    AttemptHistoryItemOut,
    AttemptHistoryOut,
    AttemptResultOut,
    AttemptTakeOut,
    DocumentChoiceOut,
    MistakeExplanationResponse,
    SourceReferenceOut,
    TopicPerformanceOut,
)
from app.services.ai.base import AIProvider
from app.services.assessments.grading import (
    GradedAnswer,
    build_topic_performance,
    grade_answer,
    normalise_text,
    prepare_answer,
)
from app.services.assessments.prompts import (
    build_assessment_generation_request,
    build_mistake_explanation_request,
)
from app.services.documents.service import DocumentService
from app.services.gamification.service import GamificationService, as_utc, utc_now
from app.services.personalization.insights import LearningIntelligenceService
from app.services.study.grounding import (
    dedupe_hash,
    pack_chunks,
    spread_segments,
    validate_source_reference,
)

logger = logging.getLogger("brainbridge.assessments")

MAX_DOCUMENT_SEGMENTS = 2
MAX_DOCUMENT_EXCERPT_CHARS = 9000
MAX_HISTORY_LIMIT = 50
DEFAULT_HISTORY_LIMIT = 20
NO_TOPIC_LABEL = "General"


class AssessmentService:
    def __init__(
        self,
        db: Session,
        settings: Settings | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self._clock = clock or utc_now
        self.documents = DocumentService(db, self.settings)
        self.gamification = GamificationService(db, clock=self._clock)

    def now(self) -> datetime:
        return as_utc(self._clock())

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    def generate(
        self,
        profile: Profile,
        payload: Any,
        provider: AIProvider,
    ) -> AssessmentDetailOut:
        language = payload.language or profile.preferred_language or "en"
        requested_types = list(payload.resolved_question_types)
        allowed_types = set(requested_types)
        count = int(payload.question_count)
        document: Document | None = None
        supporting_chunks: list[DocumentChunk] = []
        excerpt_text: str | None = None
        selected_segments: list[Any] = []

        if payload.document_id:
            document = self.documents.require_owned(profile.id, payload.document_id)
            if document.status != "ready":
                raise DocumentNotReadyError()
            chunks = list(
                self.db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == document.id)
                    .order_by(DocumentChunk.chunk_index.asc())
                ).all()
            )
            if not chunks:
                raise InvalidDocumentError("This document has no extracted text.")
            segments = pack_chunks(
                chunks,
                document,
                max_chars=self.settings.summary_segment_chars,
                max_segments=self.settings.summary_max_segments,
            )
            if not segments:
                raise InvalidDocumentError("This document has no extracted text.")
            selected_segments = spread_segments(segments, MAX_DOCUMENT_SEGMENTS)
            supporting_chunks = [
                chunk for segment in selected_segments for chunk in segment.chunks
            ]
            excerpt_text = "\n\n".join(segment.text for segment in selected_segments)[
                :MAX_DOCUMENT_EXCERPT_CHARS
            ]

        prompt_topics = list(payload.topics)
        if document is not None and not prompt_topics:
            prompt_topics = [Path(document.filename).stem[:80] or "Study material"]
        prior_notes = self._prior_gap_notes(profile)

        request = build_assessment_generation_request(
            language=language,
            topics=prompt_topics,
            programme=payload.programme or profile.programme,
            difficulty=payload.difficulty,
            count=count,
            question_types=requested_types,
            prior_gap_notes=prior_notes,
            study_material=payload.study_material if document is None else None,
            document_excerpts=excerpt_text,
            document_file_type=document.file_type if document is not None else None,
        )
        structured = provider.generate_structured(request, AIQuestionBatch)
        provider_name = str(structured.response.provider or provider.name)[:32]
        model_name = str(structured.response.model or provider.model)[:64]

        fallback_topic: str | None = None
        if len(prompt_topics) == 1:
            fallback_topic = prompt_topics[0]
        elif document is not None and not payload.topics:
            fallback_topic = Path(document.filename).stem[:80] or "Study material"

        seen_hashes: set[str] = set()
        chosen: list[dict[str, Any]] = []
        for item in structured.data.questions:
            validated = self._validate_ai_question(
                item,
                allowed_types=allowed_types,
                fallback_topic=fallback_topic,
                document=document,
                supporting_chunks=supporting_chunks,
            )
            if validated["dedupe_hash"] in seen_hashes:
                continue
            seen_hashes.add(validated["dedupe_hash"])
            chosen.append(validated)
            if len(chosen) >= count:
                break
        if len(chosen) < count:
            raise AIInvalidResponseError(
                "The AI service returned too few valid, unique questions for this "
                "assessment. Please try generating again."
            )
        for index, candidate in enumerate(chosen):
            candidate["position"] = index

        title = payload.title
        if not title:
            if payload.topics:
                title = f"{', '.join(payload.topics[:2])} assessment"
            elif document is not None:
                title = f"{Path(document.filename).stem[:120]} assessment"
            else:
                title = "Practice assessment"
        title = " ".join(title.split())[:160] or "Practice assessment"

        topics = list(payload.topics)
        if not topics:
            derived: list[str] = []
            for candidate in chosen:
                topic = candidate.get("topic")
                if topic and topic.casefold() not in {item.casefold() for item in derived}:
                    derived.append(topic)
            topics = derived or prompt_topics or ["Study material"]
        if len(topics) > 6:
            topics = topics[:6]

        description_parts = [f"{payload.difficulty.capitalize()} {len(chosen)}-question assessment"]
        programme = payload.programme or profile.programme
        if programme:
            description_parts.append(f"for {programme}")
        description = " ".join(description_parts) + "."
        instructions = (
            f"This assessment has {len(chosen)} question"
            f"{'s' if len(chosen) != 1 else ''}. Answer at your own pace, use Previous "
            "and Next to move between questions, and review unanswered questions "
            "before submitting. Correct answers and explanations are shown only after "
            "you submit. Answers are graded on the server and you can submit this "
            "attempt once."
        )

        assessment = Assessment(
            profile_id=profile.id,
            title=title,
            description=description,
            instructions=instructions,
            source_type="document" if document is not None else "ai",
            document_id=document.id if document is not None else None,
            programme=programme,
            topics=topics,
            difficulty=payload.difficulty,
            language=language,
            question_count=len(chosen),
            provider=provider_name,
            model=model_name,
        )
        self.db.add(assessment)
        self.db.flush()
        for candidate in chosen:
            self.db.add(
                AssessmentQuestion(
                    assessment_id=assessment.id,
                    position=candidate["position"],
                    question_type=candidate["question_type"],
                    prompt=candidate["prompt"],
                    options=candidate["options"],
                    correct_answer=candidate["correct_answer"],
                    rubric=candidate["rubric"],
                    explanation=candidate["explanation"],
                    topic=candidate["topic"],
                    difficulty=candidate["difficulty"],
                    points=1,
                    source_reference=candidate["source_reference"],
                )
            )
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise ConflictError(
                "The assessment could not be saved because related data changed. "
                "Please try again."
            ) from None
        self.db.refresh(assessment)
        questions = self._questions_for(assessment.id)
        return self._detail_out(assessment, questions)

    def _prior_gap_notes(self, profile: Profile) -> list[str]:
        """Real prior gaps only, derived from submitted answers."""
        try:
            insights = LearningIntelligenceService(self.db).build_insights(
                profile, now=self.now()
            )
        except Exception:  # analysis must never block generation
            logger.exception("Could not derive prior-gap notes for assessment generation")
            return []
        notes: list[str] = []
        for mistake in insights.repeated_mistakes[:3]:
            notes.append(
                f"{mistake.topic} ({mistake.incorrect_count} incorrect answers across "
                f"{mistake.assessments_count} assessments)"
            )
        for topic_row in insights.focus_topics[:2]:
            if any(note.startswith(topic_row.topic) for note in notes):
                continue
            notes.append(
                f"{topic_row.topic} ({(topic_row.accuracy or 0):.0%} accuracy across "
                f"{topic_row.graded} graded answers)"
            )
        return notes

    def _validate_ai_question(
        self,
        item: AIQuestionItem,
        *,
        allowed_types: set[str],
        fallback_topic: str | None,
        document: Document | None,
        supporting_chunks: list[DocumentChunk],
    ) -> dict[str, Any]:
        if item.question_type not in allowed_types:
            raise AIInvalidResponseError(
                "The AI service returned a question type that was not requested."
            )
        qtype = item.question_type
        prompt = self._required_text(item.prompt, "a question prompt", 1000)
        explanation = self._required_text(
            item.explanation, "a question explanation", 800
        )
        topic = self._optional_text(item.topic, 80) or fallback_topic
        options: list[str] | None
        correct_answer: Any
        rubric: list[str] | None

        if qtype == "mcq":
            options = self._validated_options(item.options, exact_count=4)
            if not isinstance(item.correct_answer, str):
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-choice question without a "
                    "single correct option."
                )
            matched = self._match_option(options, item.correct_answer)
            if matched is None:
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-choice answer that does not "
                    "match any option."
                )
            correct_answer = matched
            rubric = None
        elif qtype == "true_false":
            if item.options not in (None, []):
                raw_options = item.options
                if not isinstance(raw_options, list) or len(raw_options) != 2:
                    raise AIInvalidResponseError(
                        "The AI service returned invalid true/false options."
                    )
                normalised = sorted(normalise_text(str(opt)) for opt in raw_options)
                if normalised != ["false", "true"]:
                    raise AIInvalidResponseError(
                        "The AI service returned invalid true/false options."
                    )
            if not isinstance(item.correct_answer, str) or normalise_text(
                item.correct_answer
            ) not in ("true", "false"):
                raise AIInvalidResponseError(
                    "The AI service returned an invalid true/false answer."
                )
            options = ["True", "False"]
            correct_answer = (
                "True" if normalise_text(item.correct_answer) == "true" else "False"
            )
            rubric = None
        elif qtype == "multiple_select":
            options = self._validated_options(item.options, exact_count=None)
            if len(options) < 4 or len(options) > 6:
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-select question without 4 to "
                    "6 options."
                )
            raw_answer = item.correct_answer
            if not isinstance(raw_answer, list) or len(raw_answer) < 2:
                raise AIInvalidResponseError(
                    "The AI service returned a multiple-select question without at "
                    "least two correct options."
                )
            chosen_indexes: set[int] = set()
            for answer_item in raw_answer:
                if not isinstance(answer_item, str):
                    raise AIInvalidResponseError(
                        "The AI service returned an invalid multiple-select answer."
                    )
                index = next(
                    (
                        idx
                        for idx, option in enumerate(options)
                        if normalise_text(option) == normalise_text(answer_item)
                    ),
                    None,
                )
                if index is None:
                    raise AIInvalidResponseError(
                        "The AI service returned a multiple-select answer that does "
                        "not match any option."
                    )
                chosen_indexes.add(index)
            if len(chosen_indexes) < 2:
                raise AIInvalidResponseError(
                    "The AI service returned duplicate multiple-select answers."
                )
            correct_answer = [
                options[idx] for idx in range(len(options)) if idx in chosen_indexes
            ]
            rubric = None
        else:  # short_answer
            if item.options not in (None, []):
                raise AIInvalidResponseError(
                    "The AI service returned options for a short-answer question."
                )
            if not isinstance(item.correct_answer, str):
                raise AIInvalidResponseError(
                    "The AI service returned a short-answer question without a model answer."
                )
            options = None
            correct_answer = self._required_text(
                item.correct_answer, "a short-answer model answer", 600
            )
            raw_rubric = item.rubric
            if raw_rubric is None:
                rubric = []
            elif not isinstance(raw_rubric, list):
                raise AIInvalidResponseError(
                    "The AI service returned an invalid short-answer rubric."
                )
            else:
                cleaned_rubric: list[str] = []
                seen: set[str] = set()
                for point in raw_rubric:
                    if not isinstance(point, str):
                        raise AIInvalidResponseError(
                            "The AI service returned an invalid short-answer rubric."
                        )
                    text = self._required_text(point, "a short-answer rubric point", 240)
                    if text.casefold() not in seen:
                        seen.add(text.casefold())
                        cleaned_rubric.append(text)
                if len(cleaned_rubric) < 1 or len(cleaned_rubric) > 6:
                    raise AIInvalidResponseError(
                        "The AI service returned a short-answer rubric with an invalid "
                        "number of key points."
                    )
                rubric = cleaned_rubric

        source_reference: dict[str, Any] | None = None
        if document is not None:
            page_number, slide_number = validate_source_reference(
                document,
                page_number=item.page_number,
                slide_number=item.slide_number,
            )
            matching = [
                chunk
                for chunk in supporting_chunks
                if (
                    document.file_type == "pdf"
                    and chunk.page_number == page_number
                )
                or (
                    document.file_type == "pptx"
                    and chunk.slide_number == slide_number
                )
            ]
            if not matching:
                raise AIInvalidResponseError(
                    "The AI service returned a source reference that is not present in "
                    "the supplied document excerpts."
                )
            label = (
                f"Page {page_number}"
                if document.file_type == "pdf"
                else f"Slide {slide_number}"
            )
            excerpt = " ".join(matching[0].content.split())[:600]
            source_reference = {
                "document_id": document.id,
                "filename": document.filename,
                "page_number": page_number,
                "slide_number": slide_number,
                "label": label,
                "excerpt": excerpt,
            }

        return {
            "question_type": qtype,
            "prompt": prompt,
            "options": options,
            "correct_answer": correct_answer,
            "rubric": rubric,
            "explanation": explanation,
            "topic": topic,
            "difficulty": item.difficulty,
            "source_reference": source_reference,
            "dedupe_hash": dedupe_hash(prompt),
        }

    @staticmethod
    def _required_text(value: Any, label: str, max_chars: int) -> str:
        if not isinstance(value, str):
            raise AIInvalidResponseError(
                f"The AI service returned {label} that is empty or invalid."
            )
        cleaned = " ".join(value.split()).strip()
        if not cleaned or len(cleaned) > max_chars:
            raise AIInvalidResponseError(
                f"The AI service returned {label} that is empty or too long."
            )
        return cleaned

    @staticmethod
    def _optional_text(value: Any, max_chars: int) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise AIInvalidResponseError(
                "The AI service returned an invalid optional text field."
            )
        cleaned = " ".join(value.split()).strip()
        return cleaned[:max_chars] or None

    @staticmethod
    def _validated_options(value: Any, *, exact_count: int | None) -> list[str]:
        if not isinstance(value, list):
            raise AIInvalidResponseError(
                "The AI service returned a question without options."
            )
        if exact_count is not None and len(value) != exact_count:
            raise AIInvalidResponseError(
                f"The AI service returned a question without exactly {exact_count} options."
            )
        options: list[str] = []
        seen: set[str] = set()
        for option in value:
            if not isinstance(option, str):
                raise AIInvalidResponseError(
                    "The AI service returned an invalid question option."
                )
            cleaned = " ".join(option.split()).strip()
            if not cleaned or len(cleaned) > 300:
                raise AIInvalidResponseError(
                    "The AI service returned an empty or overlong question option."
                )
            key = normalise_text(cleaned)
            if key in seen:
                raise AIInvalidResponseError(
                    "The AI service returned duplicate question options."
                )
            seen.add(key)
            options.append(cleaned)
        return options

    @staticmethod
    def _match_option(options: list[str], candidate: str) -> str | None:
        target = normalise_text(candidate)
        for option in options:
            if normalise_text(option) == target:
                return option
        return None

    # ------------------------------------------------------------------
    # Queries and ownership
    # ------------------------------------------------------------------

    def _require_owned_assessment(
        self, profile_id: str, assessment_id: str
    ) -> Assessment:
        assessment = self.db.scalar(
            select(Assessment).where(
                Assessment.id == assessment_id,
                Assessment.profile_id == profile_id,
            )
        )
        if assessment is None:
            raise NotFoundError("Assessment not found.", code="assessment_not_found")
        return assessment

    def _require_owned_attempt(
        self, profile: Profile, assessment_id: str, attempt_id: str
    ) -> tuple[AssessmentAttempt, Assessment]:
        row = self.db.execute(
            select(AssessmentAttempt, Assessment)
            .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
            .where(
                AssessmentAttempt.id == attempt_id,
                AssessmentAttempt.assessment_id == assessment_id,
                AssessmentAttempt.profile_id == profile.id,
                Assessment.profile_id == profile.id,
            )
        ).first()
        if row is None:
            raise NotFoundError(
                "Assessment attempt not found.", code="assessment_attempt_not_found"
            )
        return row[0], row[1]

    def _questions_for(self, assessment_id: str) -> list[AssessmentQuestion]:
        return list(
            self.db.scalars(
                select(AssessmentQuestion)
                .where(AssessmentQuestion.assessment_id == assessment_id)
                .order_by(AssessmentQuestion.position.asc(), AssessmentQuestion.id.asc())
            ).all()
        )

    def _document_filename(self, document_id: str | None) -> str | None:
        if not document_id:
            return None
        document = self.db.get(Document, document_id)
        return document.filename if document is not None else None

    @staticmethod
    def _source_reference_out(
        raw: dict[str, Any] | None, *, include_excerpt: bool
    ) -> SourceReferenceOut | None:
        if not isinstance(raw, dict):
            return None
        label = str(raw.get("label") or "Source")
        page = raw.get("page_number")
        slide = raw.get("slide_number")
        return SourceReferenceOut(
            document_id=raw.get("document_id"),
            filename=raw.get("filename"),
            page_number=page if isinstance(page, int) and not isinstance(page, bool) else None,
            slide_number=slide if isinstance(slide, int) and not isinstance(slide, bool) else None,
            label=label,
            excerpt=str(raw.get("excerpt")) if include_excerpt and raw.get("excerpt") else None,
        )

    def _question_public(
        self, question: AssessmentQuestion
    ) -> AssessmentQuestionPublicOut:
        return AssessmentQuestionPublicOut(
            id=question.id,
            position=question.position,
            question_type=question.question_type,  # type: ignore[arg-type]
            prompt=question.prompt,
            options=list(question.options) if isinstance(question.options, list) else None,
            topic=question.topic,
            difficulty=question.difficulty,  # type: ignore[arg-type]
            points=question.points,
            source_reference=self._source_reference_out(
                question.source_reference, include_excerpt=False
            ),
        )

    def _assessment_out(
        self, assessment: Assessment, *, document_filename: str | None = None
    ) -> AssessmentOut:
        return AssessmentOut(
            id=assessment.id,
            title=assessment.title,
            description=assessment.description,
            instructions=assessment.instructions,
            source_type=assessment.source_type,  # type: ignore[arg-type]
            document_id=assessment.document_id,
            document_filename=(
                document_filename
                if document_filename is not None
                else self._document_filename(assessment.document_id)
            ),
            programme=assessment.programme,
            topics=list(assessment.topics or []),
            difficulty=assessment.difficulty,  # type: ignore[arg-type]
            language=assessment.language,  # type: ignore[arg-type]
            question_count=assessment.question_count,
            provider=assessment.provider,
            model=assessment.model,
            created_at=assessment.created_at,
            updated_at=assessment.updated_at,
        )

    def _detail_out(
        self, assessment: Assessment, questions: list[AssessmentQuestion]
    ) -> AssessmentDetailOut:
        base = self._assessment_out(assessment)
        return AssessmentDetailOut(
            **base.model_dump(),
            questions=[self._question_public(question) for question in questions],
        )

    def get_assessment(self, profile: Profile, assessment_id: str) -> AssessmentDetailOut:
        assessment = self._require_owned_assessment(profile.id, assessment_id)
        return self._detail_out(assessment, self._questions_for(assessment.id))

    def list_assessments(
        self,
        profile: Profile,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> AssessmentListOut:
        limit = max(1, min(limit, MAX_HISTORY_LIMIT))
        offset = max(0, offset)
        total = int(
            self.db.scalar(
                select(func.count(Assessment.id)).where(
                    Assessment.profile_id == profile.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(Assessment)
                .where(Assessment.profile_id == profile.id)
                .order_by(Assessment.created_at.desc(), Assessment.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return AssessmentListOut(
            items=[self._assessment_out(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    # ------------------------------------------------------------------
    # Attempt lifecycle
    # ------------------------------------------------------------------

    def start_attempt(
        self, profile: Profile, assessment_id: str
    ) -> AttemptTakeOut:
        assessment = self._require_owned_assessment(profile.id, assessment_id)
        questions = self._questions_for(assessment.id)
        if not questions:
            raise ConflictError("This assessment has no questions.")
        existing = self.db.scalar(
            select(AssessmentAttempt)
            .where(
                AssessmentAttempt.profile_id == profile.id,
                AssessmentAttempt.assessment_id == assessment.id,
                AssessmentAttempt.status == "in_progress",
            )
            .order_by(AssessmentAttempt.started_at.desc(), AssessmentAttempt.id.desc())
        )
        if existing is not None:
            return self._take_out(assessment, existing, questions)
        attempt = AssessmentAttempt(
            assessment_id=assessment.id,
            profile_id=profile.id,
            status="in_progress",
            started_at=self.now(),
            total_questions=len(questions),
            max_points=float(sum(question.points for question in questions)),
        )
        self.db.add(attempt)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise ConflictError("Could not start this assessment attempt. Please try again.") from None
        self.db.refresh(attempt)
        return self._take_out(assessment, attempt, questions)

    def get_attempt(
        self, profile: Profile, assessment_id: str, attempt_id: str
    ) -> AttemptTakeOut:
        attempt, assessment = self._require_owned_attempt(
            profile, assessment_id, attempt_id
        )
        return self._take_out(assessment, attempt, self._questions_for(assessment.id))

    def _take_out(
        self,
        assessment: Assessment,
        attempt: AssessmentAttempt,
        questions: list[AssessmentQuestion],
    ) -> AttemptTakeOut:
        return AttemptTakeOut(
            id=attempt.id,
            assessment_id=assessment.id,
            status=attempt.status,  # type: ignore[arg-type]
            started_at=attempt.started_at,
            submitted_at=attempt.submitted_at,
            total_questions=len(questions),
            title=assessment.title,
            instructions=assessment.instructions,
            difficulty=assessment.difficulty,  # type: ignore[arg-type]
            topics=list(assessment.topics or []),
            source_type=assessment.source_type,  # type: ignore[arg-type]
            document_filename=self._document_filename(assessment.document_id),
            questions=[self._question_public(question) for question in questions],
        )

    def submit_attempt(
        self,
        profile: Profile,
        assessment_id: str,
        attempt_id: str,
        payload: Any,
        provider: AIProvider | None,
    ) -> AttemptResultOut:
        attempt, assessment = self._require_owned_attempt(
            profile, assessment_id, attempt_id
        )
        if attempt.status == "submitted":
            # Idempotent retry: never regrade and never award again.
            return self.build_result(profile, assessment_id, attempt_id)
        questions = self._questions_for(assessment.id)
        question_by_id = {question.id: question for question in questions}
        provided: dict[str, Any] = {}
        for answer in payload.answers:
            if answer.question_id not in question_by_id:
                raise InvalidAssessmentAnswerError(
                    "One or more answers do not belong to this assessment."
                )
            provided[answer.question_id] = answer.answer
        canonical: dict[str, Any] = {}
        for question in questions:
            canonical[question.id] = prepare_answer(
                question, provided.get(question.id)
            )

        now = self.now()
        graded: list[GradedAnswer] = []
        try:
            claim = self.db.execute(
                update(AssessmentAttempt)
                .where(
                    AssessmentAttempt.id == attempt.id,
                    AssessmentAttempt.profile_id == profile.id,
                    AssessmentAttempt.assessment_id == assessment.id,
                    AssessmentAttempt.status == "in_progress",
                )
                .values(status="submitted", submitted_at=now)
            )
            if claim.rowcount != 1:
                self.db.rollback()
                refreshed = self.db.get(AssessmentAttempt, attempt.id)
                if (
                    refreshed is not None
                    and refreshed.profile_id == profile.id
                    and refreshed.status == "submitted"
                ):
                    return self.build_result(profile, assessment_id, attempt_id)
                raise ConflictError(
                    "This assessment attempt changed while submitting. Please try again."
                )

            attempt.status = "submitted"
            attempt.submitted_at = now
            graded = [
                grade_answer(
                    question,
                    canonical[question.id],
                    provider,
                    language=assessment.language,
                )
                for question in questions
            ]
            correct_count = sum(1 for item in graded if item.grading_status == "correct")
            incorrect_count = sum(
                1 for item in graded if item.grading_status == "incorrect"
            )
            unanswered_count = sum(
                1 for item in graded if item.grading_status == "unanswered"
            )
            needs_review_count = sum(
                1 for item in graded if item.grading_status == "needs_review"
            )
            answered_count = len(graded) - unanswered_count
            score_points = round(sum(item.awarded_points for item in graded), 4)
            max_points = float(sum(question.points for question in questions))
            percentage = (
                round((score_points / max_points) * 100.0, 2) if max_points > 0 else 0.0
            )
            # If any answer could not be graded reliably, the overall percentage
            # is provisional: expose null rather than presenting a misleading score.
            if needs_review_count > 0:
                percentage = None
            topic_performance = build_topic_performance(graded)

            for item in graded:
                self.db.add(
                    AttemptAnswer(
                        attempt_id=attempt.id,
                        question_id=item.question.id,
                        submitted_answer=item.submitted_answer,
                        grading_status=item.grading_status,
                        is_correct=item.is_correct,
                        awarded_points=float(item.awarded_points),
                        grading_method=item.grading_method,
                        feedback=item.feedback,
                    )
                )
            attempt.total_questions = len(questions)
            attempt.answered_count = answered_count
            attempt.correct_count = correct_count
            attempt.incorrect_count = incorrect_count
            attempt.unanswered_count = unanswered_count
            attempt.needs_review_count = needs_review_count
            attempt.score_points = score_points
            attempt.max_points = max_points
            attempt.percentage = percentage
            attempt.completion_time_seconds = max(
                0, int((now - as_utc(attempt.started_at)).total_seconds())
            )
            attempt.topic_performance = [
                row.model_dump(mode="json") for row in topic_performance
            ]
            self.db.flush()
            # XP, activity and achievements live in the same transaction.
            self.gamification.record_assessment_rewards(profile, attempt)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.build_result(profile, assessment_id, attempt_id)

    # ------------------------------------------------------------------
    # Results and history
    # ------------------------------------------------------------------

    def build_result(
        self, profile: Profile, assessment_id: str, attempt_id: str
    ) -> AttemptResultOut:
        attempt, assessment = self._require_owned_attempt(
            profile, assessment_id, attempt_id
        )
        if attempt.status != "submitted" or attempt.submitted_at is None:
            raise AssessmentNotSubmittedError()
        questions = self._questions_for(assessment.id)
        answer_rows = list(
            self.db.scalars(
                select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id)
            ).all()
        )
        answer_by_question = {row.question_id: row for row in answer_rows}

        topic_performance: list[TopicPerformanceOut] = []
        if isinstance(attempt.topic_performance, list):
            for item in attempt.topic_performance:
                try:
                    topic_performance.append(TopicPerformanceOut.model_validate(item))
                except Exception:
                    continue

        reviews: list[AttemptAnswerReviewOut] = []
        for question in questions:
            row = answer_by_question.get(question.id)
            if row is None:
                grading_status = "unanswered"
                is_correct = None
                awarded_points = 0.0
                grading_method = "none"
                submitted_answer = None
                feedback = None
            else:
                grading_status = row.grading_status
                is_correct = row.is_correct
                awarded_points = float(row.awarded_points)
                grading_method = row.grading_method
                submitted_answer = row.submitted_answer
                feedback = row.feedback
            reviews.append(
                AttemptAnswerReviewOut(
                    question_id=question.id,
                    position=question.position,
                    question_type=question.question_type,  # type: ignore[arg-type]
                    prompt=question.prompt,
                    options=(
                        list(question.options)
                        if isinstance(question.options, list)
                        else None
                    ),
                    topic=question.topic,
                    points=question.points,
                    submitted_answer=submitted_answer,
                    grading_status=grading_status,  # type: ignore[arg-type]
                    is_correct=is_correct,
                    awarded_points=awarded_points,
                    grading_method=grading_method,  # type: ignore[arg-type]
                    correct_answer=question.correct_answer,
                    explanation=question.explanation,
                    feedback=feedback,
                    source_reference=self._source_reference_out(
                        question.source_reference, include_excerpt=True
                    ),
                )
            )

        return AttemptResultOut(
            attempt_id=attempt.id,
            assessment_id=assessment.id,
            assessment_title=assessment.title,
            title=assessment.title,
            source_type=assessment.source_type,  # type: ignore[arg-type]
            topics=list(assessment.topics or []),
            status="submitted",
            started_at=attempt.started_at,
            submitted_at=attempt.submitted_at,
            completion_time_seconds=attempt.completion_time_seconds or 0,
            total_questions=attempt.total_questions,
            answered_count=attempt.answered_count,
            correct_count=attempt.correct_count,
            incorrect_count=attempt.incorrect_count,
            unanswered_count=attempt.unanswered_count,
            needs_review_count=attempt.needs_review_count,
            score_points=attempt.score_points,
            max_points=attempt.max_points,
            percentage=attempt.percentage,
            topic_performance=topic_performance,
            answers=reviews,
            gamification=self.gamification.attempt_reward_summary(attempt.id),
        )

    def explain_mistake(
        self,
        profile: Profile,
        assessment_id: str,
        attempt_id: str,
        question_id: str,
        provider: AIProvider,
    ) -> MistakeExplanationResponse:
        attempt, assessment = self._require_owned_attempt(
            profile, assessment_id, attempt_id
        )
        if attempt.status != "submitted" or attempt.submitted_at is None:
            raise AssessmentNotSubmittedError()
        question = self.db.scalar(
            select(AssessmentQuestion).where(
                AssessmentQuestion.id == question_id,
                AssessmentQuestion.assessment_id == assessment.id,
            )
        )
        if question is None:
            raise NotFoundError(
                "Assessment question not found.", code="assessment_question_not_found"
            )
        answer = self.db.scalar(
            select(AttemptAnswer).where(
                AttemptAnswer.attempt_id == attempt.id,
                AttemptAnswer.question_id == question.id,
            )
        )
        if answer is not None and answer.grading_status == "correct":
            raise InvalidAssessmentAnswerError(
                "Mistake explanations are only available for incorrect, unanswered "
                "or review-flagged answers."
            )
        submitted = answer.submitted_answer if answer is not None else None
        if isinstance(submitted, list):
            submitted_text = ", ".join(str(item) for item in submitted) or "(unanswered)"
        elif submitted is None:
            submitted_text = "(unanswered)"
        else:
            submitted_text = str(submitted)
        if isinstance(question.correct_answer, list):
            correct_text = ", ".join(str(item) for item in question.correct_answer)
        else:
            correct_text = str(question.correct_answer)
        raw_ref = question.source_reference if isinstance(question.source_reference, dict) else None
        excerpt = str(raw_ref.get("excerpt")) if raw_ref and raw_ref.get("excerpt") else None

        request = build_mistake_explanation_request(
            language=assessment.language,
            prompt=question.prompt,
            options=list(question.options) if isinstance(question.options, list) else None,
            submitted_answer=submitted_text,
            correct_answer=correct_text,
            explanation=question.explanation,
            topic=question.topic,
            material_excerpt=excerpt,
        )
        structured = provider.generate_structured(request, AIMistakeExplanation)
        explanation = self._required_text(
            structured.data.explanation, "a mistake explanation", 1600
        )
        next_step = self._required_text(
            structured.data.next_step, "a next step", 400
        )
        return MistakeExplanationResponse(
            question_id=question.id,
            explanation=explanation,
            next_step=next_step,
            provider=str(structured.response.provider or provider.name)[:64],
            model=str(structured.response.model or provider.model)[:128],
            grounded_in_source=bool(excerpt),
        )

    # ------------------------------------------------------------------
    # History, stats and dashboard
    # ------------------------------------------------------------------

    def history(
        self,
        profile: Profile,
        *,
        limit: int = DEFAULT_HISTORY_LIMIT,
        offset: int = 0,
        status: str | None = None,
        assessment_id: str | None = None,
    ) -> AttemptHistoryOut:
        limit = max(1, min(limit, MAX_HISTORY_LIMIT))
        offset = max(0, offset)
        filters = [
            AssessmentAttempt.profile_id == profile.id,
            Assessment.profile_id == profile.id,
        ]
        if status:
            filters.append(AssessmentAttempt.status == status)
        if assessment_id:
            filters.append(AssessmentAttempt.assessment_id == assessment_id)
        total = int(
            self.db.scalar(
                select(func.count(AssessmentAttempt.id))
                .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
                .where(*filters)
            )
            or 0
        )
        rows = list(
            self.db.execute(
                select(AssessmentAttempt, Assessment)
                .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
                .where(*filters)
                .order_by(
                    AssessmentAttempt.started_at.desc(), AssessmentAttempt.id.desc()
                )
                .limit(limit)
                .offset(offset)
            ).all()
        )
        attempt_ids = [attempt.id for attempt, _ in rows]
        xp_by_attempt: dict[str, int] = {}
        if attempt_ids:
            ledger_rows = self.db.execute(
                select(
                    XpTransaction.source_id,
                    func.coalesce(func.sum(XpTransaction.amount), 0),
                )
                .where(
                    XpTransaction.profile_id == profile.id,
                    XpTransaction.source_type == "assessment_attempt",
                    XpTransaction.source_id.in_(attempt_ids),
                )
                .group_by(XpTransaction.source_id)
            ).all()
            xp_by_attempt = {
                str(source_id): int(total_xp or 0)
                for source_id, total_xp in ledger_rows
                if source_id is not None
            }
        items = [
            self._history_item(attempt, assessment, xp_by_attempt.get(attempt.id, 0))
            for attempt, assessment in rows
        ]
        return AttemptHistoryOut(items=items, total=total, limit=limit, offset=offset)

    @staticmethod
    def _history_item(
        attempt: AssessmentAttempt,
        assessment: Assessment,
        xp_awarded: int = 0,
    ) -> AttemptHistoryItemOut:
        return AttemptHistoryItemOut(
            attempt_id=attempt.id,
            assessment_id=assessment.id,
            assessment_title=assessment.title,
            source_type=assessment.source_type,  # type: ignore[arg-type]
            difficulty=assessment.difficulty,  # type: ignore[arg-type]
            topics=list(assessment.topics or []),
            status=attempt.status,  # type: ignore[arg-type]
            question_count=attempt.total_questions or assessment.question_count,
            answered_count=attempt.answered_count,
            correct_count=attempt.correct_count,
            incorrect_count=attempt.incorrect_count,
            needs_review_count=attempt.needs_review_count,
            score_points=attempt.score_points,
            max_points=attempt.max_points,
            percentage=attempt.percentage,
            started_at=attempt.started_at,
            submitted_at=attempt.submitted_at,
            completion_time_seconds=attempt.completion_time_seconds,
            xp_awarded=xp_awarded,
        )

    def stats(self, profile: Profile) -> AssessmentStatsOut:
        total_assessments = int(
            self.db.scalar(
                select(func.count(Assessment.id)).where(
                    Assessment.profile_id == profile.id
                )
            )
            or 0
        )
        attempts = list(
            self.db.scalars(
                select(AssessmentAttempt).where(
                    AssessmentAttempt.profile_id == profile.id
                )
            ).all()
        )
        submitted = [row for row in attempts if row.status == "submitted"]
        in_progress = [row for row in attempts if row.status == "in_progress"]
        percentages = [
            float(row.percentage) for row in submitted if row.percentage is not None
        ]
        return AssessmentStatsOut(
            total_assessments=total_assessments,
            total_attempts=len(attempts),
            completed_attempts=len(submitted),
            in_progress_attempts=len(in_progress),
            average_percentage=(
                round(sum(percentages) / len(percentages), 2) if percentages else None
            ),
            best_percentage=max(percentages) if percentages else None,
            total_questions_answered=sum(row.answered_count for row in submitted),
            total_correct=sum(row.correct_count for row in submitted),
            needs_review_count=sum(row.needs_review_count for row in submitted),
        )

    def dashboard(self, profile: Profile) -> AssessmentDashboardOut:
        stats = self.stats(profile)
        insights = LearningIntelligenceService(self.db).build_insights(
            profile, now=self.now()
        )
        recommended: list[str] = []
        seen: set[str] = set()
        for topic in [row.topic for row in insights.focus_topics] + [
            interest.category for interest in profile.interests
        ]:
            label = topic.strip()
            if label and label.casefold() not in seen:
                seen.add(label.casefold())
                recommended.append(label)
            if len(recommended) >= 8:
                break
        ready_docs = list(
            self.db.scalars(
                select(Document)
                .where(Document.profile_id == profile.id, Document.status == "ready")
                .order_by(Document.created_at.desc(), Document.id.desc())
                .limit(20)
            ).all()
        )
        recent = self.history(profile, limit=5, offset=0)
        in_progress = self.history(profile, limit=5, offset=0, status="in_progress")
        ai_configured = bool(self.settings.ai_is_configured)
        if stats.completed_attempts == 0:
            note = (
                "No submitted assessment attempts yet. Generate a topic-based or "
                "document-grounded assessment to start collecting real performance data."
            )
        else:
            note = (
                f"Performance is based on {stats.completed_attempts} submitted "
                f"attempt{'s' if stats.completed_attempts != 1 else ''}. Topic-level "
                "analysis requires at least three graded answers per topic."
            )
        return AssessmentDashboardOut(
            stats=stats,
            recommended_topics=recommended,
            ready_documents=[
                DocumentChoiceOut(
                    id=doc.id,
                    filename=doc.filename,
                    file_type=doc.file_type,  # type: ignore[arg-type]
                    page_count=doc.page_count,
                    slide_count=doc.slide_count,
                    created_at=doc.created_at,
                )
                for doc in ready_docs
            ],
            recent_attempts=recent.items,
            in_progress_attempts=in_progress.items,
            can_generate=ai_configured,
            ai_configured=ai_configured,
            insights_note=note,
        )
