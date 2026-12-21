"""Schemas for assessments, AI generation, attempts, grading and review."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import UtcDatetime

QuestionType = Literal["mcq", "multiple_select", "true_false", "short_answer"]
Difficulty = Literal["easy", "medium", "hard"]
LanguageCode = Literal["en", "ta"]
SourceType = Literal["ai", "document"]
AttemptStatus = Literal["in_progress", "submitted"]
GradingStatus = Literal["correct", "incorrect", "unanswered", "needs_review"]
GradingMethod = Literal["auto", "ai", "review", "none"]

ALL_QUESTION_TYPES: tuple[QuestionType, ...] = (
    "mcq",
    "multiple_select",
    "true_false",
    "short_answer",
)


def _clean_text(value: str, *, max_chars: int) -> str:
    cleaned = " ".join(value.split()).strip()
    if not cleaned:
        raise ValueError("must not be blank")
    if len(cleaned) > max_chars:
        raise ValueError(f"must be at most {max_chars} characters")
    return cleaned


# ---------------------------------------------------------------------------
# AI structured-output schemas
# ---------------------------------------------------------------------------


class AIQuestionBatch(BaseModel):
    """Structured AI output for assessment question generation."""

    model_config = ConfigDict(extra="forbid")

    questions: list["AIQuestionItem"] = Field(min_length=1, max_length=20)


class AIQuestionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_type: QuestionType
    prompt: str = Field(min_length=3, max_length=1200)
    options: list[str] | None = Field(default=None, max_length=8)
    correct_answer: str | list[str] = Field(min_length=1)
    rubric: list[str] | None = Field(default=None, max_length=8)
    explanation: str = Field(min_length=3, max_length=1200)
    topic: str | None = Field(default=None, max_length=120)
    difficulty: Difficulty = "medium"
    page_number: int | None = Field(default=None, ge=1, le=100000)
    slide_number: int | None = Field(default=None, ge=1, le=100000)


class ShortAnswerEvaluation(BaseModel):
    """Structured semantic grading result for one short answer."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["correct", "incorrect", "uncertain"]
    confidence: Literal["low", "medium", "high"]
    feedback: str = Field(min_length=1, max_length=800)


class AIMistakeExplanation(BaseModel):
    """Structured mistake explanation grounded in the question and material."""

    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(min_length=1, max_length=1600)
    next_step: str = Field(min_length=1, max_length=400)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


class AssessmentGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=160)
    topics: list[str] = Field(default_factory=list, max_length=6)
    programme: str | None = Field(default=None, max_length=160)
    difficulty: Difficulty = "medium"
    question_count: int = Field(default=5, ge=1, le=15)
    question_types: list[QuestionType] | None = None
    language: LanguageCode | None = None
    document_id: str | None = Field(default=None, min_length=1, max_length=64)
    study_material: str | None = Field(default=None, max_length=6000)

    @field_validator("study_material", mode="before")
    @classmethod
    def _clean_material(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("title", "programme", mode="before")
    @classmethod
    def _clean_optional(cls, value: Any, info: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            return None
        max_chars = 160
        if len(cleaned) > max_chars:
            raise ValueError(f"must be at most {max_chars} characters")
        return cleaned

    @field_validator("topics")
    @classmethod
    def _clean_topics(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                raise ValueError("topics must be strings")
            topic = _clean_text(item, max_chars=80)
            key = topic.casefold()
            if key not in seen:
                seen.add(key)
                cleaned.append(topic)
        return cleaned

    @field_validator("document_id", mode="before")
    @classmethod
    def _clean_document_id(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("question_types")
    @classmethod
    def _dedupe_types(cls, value: list[QuestionType] | None) -> list[QuestionType] | None:
        if value is None:
            return None
        result: list[QuestionType] = []
        for item in value:
            if item not in result:
                result.append(item)
        if not result:
            raise ValueError("select at least one question type")
        return result

    @model_validator(mode="after")
    def _require_topic_or_document(self) -> "AssessmentGenerateRequest":
        if not self.document_id and not self.topics:
            raise ValueError("provide at least one topic or a study document")
        return self

    @property
    def resolved_question_types(self) -> list[QuestionType]:
        return list(self.question_types or ALL_QUESTION_TYPES)


class AttemptSubmitAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=64)
    answer: str | list[str] | None = None

    @field_validator("question_id", mode="before")
    @classmethod
    def _clean_question_id(cls, value: Any) -> Any:
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be blank")
        return cleaned

    @field_validator("answer", mode="before")
    @classmethod
    def _validate_answer_shape(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            if len(value) > 4000:
                raise ValueError("answer must be at most 4000 characters")
            return value
        if isinstance(value, list):
            if len(value) > 12:
                raise ValueError("too many selected options")
            for item in value:
                if not isinstance(item, str) or len(item) > 500:
                    raise ValueError("each selected option must be a short string")
            return value
        raise ValueError("answer must be a string, a list of strings, or null")


class AttemptSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[AttemptSubmitAnswer] = Field(default_factory=list, max_length=50)
    idempotency_key: str | None = Field(default=None, max_length=80)

    @field_validator("answers")
    @classmethod
    def _unique_questions(cls, value: list[AttemptSubmitAnswer]) -> list[AttemptSubmitAnswer]:
        ids = [item.question_id for item in value]
        if len(set(ids)) != len(ids):
            raise ValueError("each question may be answered only once")
        return value

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def _clean_key(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        return cleaned[:80] or None


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class SourceReferenceOut(BaseModel):
    document_id: str | None = None
    filename: str | None = None
    page_number: int | None = None
    slide_number: int | None = None
    label: str
    excerpt: str | None = None


class AssessmentQuestionPublicOut(BaseModel):
    id: str
    position: int
    question_type: QuestionType
    prompt: str
    options: list[str] | None
    topic: str | None
    difficulty: Difficulty
    points: int
    source_reference: SourceReferenceOut | None = None


class AssessmentOut(BaseModel):
    id: str
    title: str
    description: str | None
    instructions: str
    source_type: SourceType
    document_id: str | None
    document_filename: str | None = None
    programme: str | None
    topics: list[str]
    difficulty: Difficulty
    language: LanguageCode
    question_count: int
    provider: str
    model: str
    created_at: UtcDatetime
    updated_at: UtcDatetime


class AssessmentDetailOut(AssessmentOut):
    questions: list[AssessmentQuestionPublicOut]


class AssessmentListOut(BaseModel):
    items: list[AssessmentOut]
    total: int
    limit: int
    offset: int


class AttemptTakeOut(BaseModel):
    id: str
    assessment_id: str
    status: AttemptStatus
    started_at: UtcDatetime
    submitted_at: UtcDatetime | None
    total_questions: int
    title: str
    instructions: str
    difficulty: Difficulty
    topics: list[str]
    source_type: SourceType
    document_filename: str | None = None
    questions: list[AssessmentQuestionPublicOut]


class TopicPerformanceOut(BaseModel):
    topic: str
    total_questions: int
    answered: int
    correct: int
    incorrect: int
    needs_review: int
    unanswered: int
    graded: int
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)


class AttemptRewardOut(BaseModel):
    xp_awarded: int = 0
    total_xp: int = 0
    previous_level: int = 1
    level: int = 1
    level_title: str = "Curious Starter"
    leveled_up: bool = False
    new_achievements: list["AchievementBriefOut"] = Field(default_factory=list)


class AchievementBriefOut(BaseModel):
    id: str
    name: str
    description: str
    icon: str


class AttemptAnswerReviewOut(BaseModel):
    question_id: str
    position: int
    question_type: QuestionType
    prompt: str
    options: list[str] | None
    topic: str | None
    points: int
    submitted_answer: Any | None
    grading_status: GradingStatus
    is_correct: bool | None
    awarded_points: float
    grading_method: GradingMethod
    correct_answer: Any
    explanation: str
    feedback: str | None
    source_reference: SourceReferenceOut | None = None


class AttemptResultOut(BaseModel):
    attempt_id: str
    assessment_id: str
    assessment_title: str
    title: str
    source_type: SourceType
    topics: list[str]
    status: Literal["submitted"]
    started_at: UtcDatetime
    submitted_at: UtcDatetime
    completion_time_seconds: int
    total_questions: int
    answered_count: int
    correct_count: int
    incorrect_count: int
    unanswered_count: int
    needs_review_count: int
    score_points: float
    max_points: float
    percentage: float | None
    topic_performance: list[TopicPerformanceOut]
    answers: list[AttemptAnswerReviewOut]
    gamification: AttemptRewardOut


class AttemptHistoryItemOut(BaseModel):
    attempt_id: str
    assessment_id: str
    assessment_title: str
    source_type: SourceType
    difficulty: Difficulty
    topics: list[str]
    status: AttemptStatus
    question_count: int
    answered_count: int
    correct_count: int
    incorrect_count: int
    needs_review_count: int
    score_points: float
    max_points: float
    percentage: float | None
    started_at: UtcDatetime
    submitted_at: UtcDatetime | None
    completion_time_seconds: int | None
    xp_awarded: int = 0


class AttemptHistoryOut(BaseModel):
    items: list[AttemptHistoryItemOut]
    total: int
    limit: int
    offset: int


class AssessmentStatsOut(BaseModel):
    total_assessments: int
    total_attempts: int
    completed_attempts: int
    in_progress_attempts: int
    average_percentage: float | None = None
    best_percentage: float | None = None
    total_questions_answered: int = 0
    total_correct: int = 0
    needs_review_count: int = 0


class DocumentChoiceOut(BaseModel):
    id: str
    filename: str
    file_type: Literal["pdf", "pptx"]
    page_count: int | None = None
    slide_count: int | None = None
    created_at: UtcDatetime


class AssessmentDashboardOut(BaseModel):
    stats: AssessmentStatsOut
    recommended_topics: list[str]
    ready_documents: list[DocumentChoiceOut]
    recent_attempts: list[AttemptHistoryItemOut]
    in_progress_attempts: list[AttemptHistoryItemOut]
    can_generate: bool
    ai_configured: bool
    insights_note: str


class MistakeExplanationRequest(BaseModel):
    """No client text is trusted; the backend reloads the stored attempt/answer."""

    model_config = ConfigDict(extra="forbid")


class MistakeExplanationResponse(BaseModel):
    question_id: str
    explanation: str
    next_step: str
    provider: str
    model: str
    grounded_in_source: bool


AIQuestionBatch.model_rebuild()
AttemptRewardOut.model_rebuild()
