"""Assessment models: generated assessments, questions, attempts and answers.

Assessments are always owned by a single profile. Questions and attempts are
reachable only through the owning assessment, and correctness data is never
exposed until an attempt has been submitted and graded server-side.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, new_uuid

ASSESSMENT_SOURCE_TYPES = ("ai", "document")
ASSESSMENT_QUESTION_TYPES = ("mcq", "multiple_select", "true_false", "short_answer")
ASSESSMENT_DIFFICULTIES = ("easy", "medium", "hard")
ASSESSMENT_ATTEMPT_STATUSES = ("in_progress", "submitted")
GRADING_STATUSES = ("correct", "incorrect", "unanswered", "needs_review")
GRADING_METHODS = ("auto", "ai", "review", "none")


class Assessment(Base, TimestampMixin):
    __tablename__ = "assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False, default="ai")
    document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    programme: Mapped[str | None] = mapped_column(String(160), nullable=True)
    topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    difficulty: Mapped[str] = mapped_column(String(8), nullable=False, default="medium")
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    question_count: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(64), nullable=False)

    questions: Mapped[list["AssessmentQuestion"]] = relationship(
        back_populates="assessment",
        cascade="all, delete-orphan",
        order_by="AssessmentQuestion.position",
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint(
            "source_type IN ('ai','document')", name="ck_assessments_source_type"
        ),
        CheckConstraint(
            "difficulty IN ('easy','medium','hard')", name="ck_assessments_difficulty"
        ),
        CheckConstraint("language IN ('en','ta')", name="ck_assessments_language"),
        CheckConstraint("question_count >= 1", name="ck_assessments_question_count"),
        CheckConstraint("length(title) > 0", name="ck_assessments_title"),
        CheckConstraint("length(instructions) > 0", name="ck_assessments_instructions"),
        Index("ix_assessments_profile_created", "profile_id", "created_at"),
    )


class AssessmentQuestion(Base):
    __tablename__ = "assessment_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    assessment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    question_type: Mapped[str] = mapped_column(String(24), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    # MCQ / true_false / multiple_select options. NULL for short-answer questions.
    options: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    # Objective: string or sorted list of strings. Short answer: reference answer text.
    correct_answer: Mapped[Any] = mapped_column(JSON, nullable=False)
    # Short-answer grading guidance (key points / rubric), never exposed before submission.
    rubric: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True)
    difficulty: Mapped[str] = mapped_column(String(8), nullable=False, default="medium")
    points: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    source_reference: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    assessment: Mapped[Assessment] = relationship(back_populates="questions")

    __table_args__ = (
        UniqueConstraint(
            "assessment_id", "position", name="uq_assessment_questions_position"
        ),
        CheckConstraint("position >= 0", name="ck_assessment_questions_position"),
        CheckConstraint(
            "question_type IN ('mcq','multiple_select','true_false','short_answer')",
            name="ck_assessment_questions_type",
        ),
        CheckConstraint("difficulty IN ('easy','medium','hard')", name="ck_aq_difficulty"),
        CheckConstraint("points >= 1", name="ck_assessment_questions_points"),
        CheckConstraint("length(prompt) > 0", name="ck_assessment_questions_prompt"),
        CheckConstraint("length(explanation) > 0", name="ck_aq_explanation"),
        Index("ix_assessment_questions_assessment", "assessment_id"),
    )


class AssessmentAttempt(Base):
    __tablename__ = "assessment_attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    assessment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("assessments.id", ondelete="CASCADE"), nullable=False
    )
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="in_progress", server_default="in_progress"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completion_time_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    answered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incorrect_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unanswered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    needs_review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score_points: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    max_points: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    topic_performance: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)

    answers: Mapped[list["AttemptAnswer"]] = relationship(
        back_populates="attempt",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('in_progress','submitted')", name="ck_attempts_status"
        ),
        CheckConstraint("total_questions >= 0", name="ck_attempts_total"),
        CheckConstraint("answered_count >= 0", name="ck_attempts_answered"),
        CheckConstraint("correct_count >= 0", name="ck_attempts_correct"),
        CheckConstraint("incorrect_count >= 0", name="ck_attempts_incorrect"),
        CheckConstraint("unanswered_count >= 0", name="ck_attempts_unanswered"),
        CheckConstraint("needs_review_count >= 0", name="ck_attempts_review"),
        CheckConstraint("score_points >= 0", name="ck_attempts_score"),
        CheckConstraint("max_points >= 0", name="ck_attempts_max"),
        CheckConstraint(
            "percentage IS NULL OR (percentage >= 0 AND percentage <= 100)",
            name="ck_attempts_percentage",
        ),
        CheckConstraint(
            "completion_time_seconds IS NULL OR completion_time_seconds >= 0",
            name="ck_attempts_completion_time",
        ),
        Index("ix_attempts_profile_submitted", "profile_id", "submitted_at"),
        Index(
            "ix_attempts_profile_assessment_status",
            "profile_id",
            "assessment_id",
            "status",
        ),
        Index("ix_attempts_assessment_status", "assessment_id", "status"),
    )


class AttemptAnswer(Base):
    __tablename__ = "attempt_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    attempt_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("assessment_attempts.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("assessment_questions.id", ondelete="CASCADE"), nullable=False
    )
    submitted_answer: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    grading_status: Mapped[str] = mapped_column(String(16), nullable=False)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    awarded_points: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    grading_method: Mapped[str] = mapped_column(String(16), nullable=False, default="auto")
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)

    attempt: Mapped[AssessmentAttempt] = relationship(back_populates="answers")

    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id", name="uq_attempt_answers_question"),
        CheckConstraint(
            "grading_status IN ('correct','incorrect','unanswered','needs_review')",
            name="ck_attempt_answers_status",
        ),
        CheckConstraint(
            "grading_method IN ('auto','ai','review','none')",
            name="ck_attempt_answers_method",
        ),
        CheckConstraint("awarded_points >= 0", name="ck_attempt_answers_points"),
        Index("ix_attempt_answers_attempt", "attempt_id"),
        Index("ix_attempt_answers_question", "question_id"),
    )
