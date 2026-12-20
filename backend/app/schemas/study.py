"""Schemas for generated study material (summaries, flashcards, practice questions).

Two groups live here:

* AI output schemas (``ShortSummaryContent``, ``FlashcardBatch`` ...). The AI
  provider parses and validates model output against these Pydantic models, so
  malformed structured output is rejected with ``AIInvalidResponseError`` before
  anything is saved.
* Public API request/response schemas. Practice questions returned to students
  never include ``correct_answer`` or ``explanation`` until an answer is
  submitted.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LanguageCode = Literal["en", "ta"]
SummaryType = Literal["short", "detailed", "section", "key_points", "definitions", "revision_notes"]
QuestionType = Literal["mcq", "short_answer", "conceptual", "revision"]
Difficulty = Literal["easy", "medium", "hard"]

SUMMARY_TYPES: tuple[str, ...] = (
    "short",
    "detailed",
    "section",
    "key_points",
    "definitions",
    "revision_notes",
)
QUESTION_TYPES: tuple[str, ...] = ("mcq", "short_answer", "conceptual", "revision")

# ---------------------------------------------------------------------------
# AI structured output schemas (validated before saving)
# ---------------------------------------------------------------------------


class ShortSummaryContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    overview: str = Field(min_length=1, max_length=2000)
    key_points: list[str] = Field(min_length=1, max_length=8)


class SummarySection(BaseModel):
    heading: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=1500)
    key_points: list[str] = Field(max_length=6)


class DetailedSummaryContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    overview: str = Field(min_length=1, max_length=2000)
    sections: list[SummarySection] = Field(min_length=1, max_length=12)


class SectionSummaryContent(BaseModel):
    sections: list[SummarySection] = Field(min_length=1, max_length=20)


class SummarySourceItem(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    page_number: int | None = None
    slide_number: int | None = None


class KeyPointsContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    key_points: list[SummarySourceItem] = Field(min_length=1, max_length=15)


class DefinitionItem(BaseModel):
    term: str = Field(min_length=1, max_length=160)
    definition: str = Field(min_length=1, max_length=800)
    page_number: int | None = None
    slide_number: int | None = None


class DefinitionsContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    definitions: list[DefinitionItem] = Field(min_length=1, max_length=15)


class RevisionSection(BaseModel):
    heading: str = Field(min_length=1, max_length=160)
    notes: list[str] = Field(min_length=1, max_length=10)


class RevisionNotesContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    quick_review: list[str] = Field(min_length=1, max_length=8)
    sections: list[RevisionSection] = Field(min_length=1, max_length=10)


class SegmentNotes(BaseModel):
    """Intermediate notes produced by the map step for long documents."""

    notes: list[str] = Field(min_length=1, max_length=12)


class GeneratedFlashcard(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    answer: str = Field(min_length=1, max_length=600)
    explanation: str | None = Field(default=None, max_length=600)
    topic: str | None = Field(default=None, max_length=80)
    page_number: int | None = None
    slide_number: int | None = None


class FlashcardBatch(BaseModel):
    flashcards: list[GeneratedFlashcard] = Field(min_length=1, max_length=30)


class GeneratedPracticeQuestion(BaseModel):
    question_type: Literal["mcq", "short_answer", "conceptual", "revision"]
    question: str = Field(min_length=1, max_length=600)
    options: list[str] | None = None
    correct_answer: str = Field(min_length=1, max_length=600)
    explanation: str = Field(min_length=1, max_length=800)
    difficulty: Literal["easy", "medium", "hard"]
    topic: str | None = Field(default=None, max_length=80)
    page_number: int | None = None
    slide_number: int | None = None


class PracticeQuestionBatch(BaseModel):
    questions: list[GeneratedPracticeQuestion] = Field(min_length=1, max_length=30)


SUMMARY_SCHEMAS: dict[str, type[BaseModel]] = {
    "short": ShortSummaryContent,
    "detailed": DetailedSummaryContent,
    "section": SectionSummaryContent,
    "key_points": KeyPointsContent,
    "definitions": DefinitionsContent,
    "revision_notes": RevisionNotesContent,
}


# ---------------------------------------------------------------------------
# API schemas — summaries
# ---------------------------------------------------------------------------


class SummaryGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary_type: SummaryType
    language: LanguageCode | None = None
    regenerate: bool = False


class SummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    summary_type: SummaryType
    language: LanguageCode
    content: dict[str, Any]
    provider: str
    model: str
    created_at: datetime
    updated_at: datetime


class SummaryGenerateResponse(BaseModel):
    summary: SummaryOut
    cached: bool = False


class SummaryListOut(BaseModel):
    items: list[SummaryOut]
    total: int = Field(ge=0)


# ---------------------------------------------------------------------------
# API schemas — flashcards
# ---------------------------------------------------------------------------


class FlashcardGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=10, ge=1, le=30)
    language: LanguageCode | None = None


class FlashcardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    question: str
    answer: str
    explanation: str | None = None
    topic: str | None = None
    page_number: int | None = None
    slide_number: int | None = None
    language: LanguageCode
    created_at: datetime


class FlashcardListOut(BaseModel):
    items: list[FlashcardOut]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class FlashcardGenerateResponse(BaseModel):
    flashcards: list[FlashcardOut]
    created_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    total_count: int = Field(ge=0)


# ---------------------------------------------------------------------------
# API schemas — practice questions
# ---------------------------------------------------------------------------


class PracticeQuestionGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=10, ge=1, le=30)
    language: LanguageCode | None = None
    question_types: list[QuestionType] = Field(
        default_factory=lambda: ["mcq", "short_answer"], min_length=1, max_length=4
    )

    @field_validator("question_types")
    @classmethod
    def _unique_types(cls, value: list[str]) -> list[str]:
        deduped: list[str] = []
        for item in value:
            if item not in deduped:
                deduped.append(item)
        return deduped


class PracticeQuestionOut(BaseModel):
    """Student-facing question. Never contains the answer or explanation."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    question_type: QuestionType
    question: str
    options: list[str] | None = None
    difficulty: Difficulty
    topic: str | None = None
    page_number: int | None = None
    slide_number: int | None = None
    language: LanguageCode
    created_at: datetime


class PracticeQuestionListOut(BaseModel):
    items: list[PracticeQuestionOut]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class PracticeQuestionGenerateResponse(BaseModel):
    questions: list[PracticeQuestionOut]
    created_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    total_count: int = Field(ge=0)


class PracticeAnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str = Field(min_length=1, max_length=64)
    answer: str = Field(default="", max_length=4000)

    @field_validator("question_id")
    @classmethod
    def _clean_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question id cannot be blank")
        return cleaned


class PracticeSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[PracticeAnswerIn] = Field(min_length=1, max_length=50)

    @field_validator("answers")
    @classmethod
    def _unique_questions(cls, value: list[PracticeAnswerIn]) -> list[PracticeAnswerIn]:
        seen: set[str] = set()
        for item in value:
            if item.question_id in seen:
                raise ValueError("each practice question can only be submitted once")
            seen.add(item.question_id)
        return value


class PracticeQuestionResult(BaseModel):
    question_id: str
    question_type: QuestionType
    submitted_answer: str
    # True/False for auto-graded MCQs; None for open-ended answers that need
    # the student's own review once the model answer is revealed.
    is_correct: bool | None = None
    grading: Literal["auto", "self_review"]
    correct_answer: str
    explanation: str


class PracticeSubmitResponse(BaseModel):
    total_submitted: int = Field(ge=0)
    auto_graded_total: int = Field(ge=0)
    auto_graded_correct: int = Field(ge=0)
    self_review_total: int = Field(ge=0)
    results: list[PracticeQuestionResult]
