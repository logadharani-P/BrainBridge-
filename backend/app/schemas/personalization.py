"""Schemas for learning intelligence, evidence-based recommendations and study plans."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import UtcDatetime

TopicStatus = Literal["strength", "developing", "needs_improvement"]
TrendLabel = Literal["improving", "stable", "declining", "not_enough_data"]
RecommendationKind = Literal[
    "revisit_mistakes",
    "practice_weak_topic",
    "review_material",
    "try_assessment",
    "explore_resource",
    "continue_routine",
    "resume_attempt",
]
PlanPriority = Literal["high", "medium", "low"]
PlanActivityType = Literal["assessment", "review", "resource"]
PlanCompletionRule = Literal[
    "assessment_completed_on_topic", "assessment_completed_any", "none"
]


class TopicInsightOut(BaseModel):
    topic: str
    total_questions: int = Field(ge=0)
    answered: int = Field(ge=0)
    correct: int = Field(ge=0)
    incorrect: int = Field(ge=0)
    needs_review: int = Field(ge=0)
    unanswered: int = Field(ge=0)
    graded: int = Field(ge=0)
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    assessments_count: int = Field(ge=0)
    status: TopicStatus
    evidence_note: str


class RepeatedMistakeOut(BaseModel):
    topic: str
    incorrect_count: int = Field(ge=1)
    assessments_count: int = Field(ge=1)
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    question_types: list[str]
    last_missed_at: UtcDatetime


class WeakQuestionTypeOut(BaseModel):
    question_type: str
    answered: int = Field(ge=1)
    correct: int = Field(ge=0)
    incorrect: int = Field(ge=0)
    needs_review: int = Field(ge=0)
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    status: Literal["developing", "needs_improvement"]
    evidence_note: str


class OverallPerformanceOut(BaseModel):
    total_attempts: int = Field(ge=0)
    completed_attempts: int = Field(ge=0)
    in_progress_attempts: int = Field(ge=0)
    average_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    best_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    latest_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    total_answered: int = Field(ge=0)
    total_correct: int = Field(ge=0)
    total_incorrect: int = Field(ge=0)
    total_needs_review: int = Field(ge=0)
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    trend: TrendLabel
    trend_delta_points: float | None = None


class RecommendationEvidenceOut(BaseModel):
    label: str
    value: str


class RecommendationOut(BaseModel):
    id: str
    kind: RecommendationKind
    title: str
    what: str
    why: str
    evidence: list[RecommendationEvidenceOut]
    action_label: str
    action_route: str
    topic: str | None = None
    priority: PlanPriority = "medium"


class TrendPointOut(BaseModel):
    attempt_id: str
    assessment_id: str
    assessment_title: str
    percentage: float | None
    submitted_at: UtcDatetime


class LearningInsightsOut(BaseModel):
    overall: OverallPerformanceOut
    topics: list[TopicInsightOut]
    strengths: list[TopicInsightOut]
    focus_topics: list[TopicInsightOut]
    repeated_mistakes: list[RepeatedMistakeOut]
    weak_question_types: list[WeakQuestionTypeOut]
    trend_points: list[TrendPointOut]
    recommendations: list[RecommendationOut]
    insufficient_data: list[str]
    has_assessment_data: bool
    generated_at: UtcDatetime


class StudyPlanItemOut(BaseModel):
    id: str
    position: int
    title: str
    reason: str
    topic: str | None
    activity_type: PlanActivityType
    priority: PlanPriority
    target_type: str
    target_id: str | None = None
    target_label: str | None = None
    completion_rule: PlanCompletionRule
    can_mark_complete: bool
    completed: bool
    completed_at: UtcDatetime | None = None
    completion_reference_id: str | None = None


class StudyPlanOut(BaseModel):
    id: str
    week_start: date
    week_end: date
    signals: dict[str, Any] | None = None
    items: list[StudyPlanItemOut]
    completed_count: int
    total_count: int
    completion_percent: int = Field(ge=0, le=100)
    created_at: UtcDatetime
    updated_at: UtcDatetime


class StudyPlanResponse(BaseModel):
    plan: StudyPlanOut | None
    week_start: date
    week_end: date
    can_generate: bool
    note: str
