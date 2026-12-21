"""Pydantic schemas for profiles and dashboard payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import UtcDatetime

from app.schemas.gamification import GamificationSummaryOut
from app.schemas.personalization import (
    OverallPerformanceOut,
    RecommendationOut,
    TopicInsightOut,
)

AcademicLevel = Literal["undergraduate", "postgraduate", "diploma", "doctorate"]
LearningStyle = Literal["visual", "auditory", "reading_writing", "kinesthetic", "mixed"]
Language = Literal["en", "ta"]
InterestCategory = Literal[
    "Programming",
    "Computer Science",
    "Mathematics",
    "Data Science",
    "Artificial Intelligence",
    "Business",
    "Communication Skills",
    "Science",
    "General Knowledge",
]


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    return cleaned or None


class InterestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    category: InterestCategory
    created_at: datetime


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str | None
    full_name: str | None
    academic_level: AcademicLevel | None
    programme: str | None
    current_year: int | None
    current_semester: int | None
    preferred_language: Language
    learning_style: LearningStyle | None
    onboarding_completed: bool
    created_at: datetime
    updated_at: datetime
    interests: list[InterestOut] = Field(default_factory=list)


class ProfileUpdate(BaseModel):
    """Partial profile edit. Every field is optional."""

    full_name: str | None = Field(default=None, max_length=120)
    academic_level: AcademicLevel | None = None
    programme: str | None = Field(default=None, max_length=160)
    current_year: int | None = Field(default=None, ge=1, le=6)
    current_semester: int | None = Field(default=None, ge=1, le=12)
    preferred_language: Language | None = None
    learning_style: LearningStyle | None = None

    @field_validator("full_name", "programme")
    @classmethod
    def _normalise_text(cls, value: str | None) -> str | None:
        cleaned = _clean(value)
        if cleaned is not None and len(cleaned) < 2:
            raise ValueError("must be at least 2 characters")
        return cleaned


class OnboardingPayload(BaseModel):
    """Complete onboarding submission. All fields are required."""

    full_name: str = Field(min_length=2, max_length=120)
    academic_level: AcademicLevel
    programme: str = Field(min_length=2, max_length=160)
    current_year: int = Field(ge=1, le=6)
    current_semester: int = Field(ge=1, le=12)
    preferred_language: Language
    learning_style: LearningStyle
    interests: list[InterestCategory] = Field(min_length=1, max_length=9)

    @field_validator("full_name", "programme")
    @classmethod
    def _normalise_required_text(cls, value: str) -> str:
        cleaned = _clean(value)
        if not cleaned:
            raise ValueError("cannot be empty")
        return cleaned

    @field_validator("interests")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        if not seen:
            raise ValueError("select at least one interest")
        return seen


class InterestsPayload(BaseModel):
    interests: list[InterestCategory] = Field(min_length=1, max_length=9)

    @field_validator("interests")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        return seen


class DashboardMetrics(BaseModel):
    """Only values that can be computed from real Phase 1 rows."""

    profile_completeness: int = Field(ge=0, le=100)
    interests_count: int = Field(ge=0)
    member_since_days: int = Field(ge=0)


class DashboardRecentAttemptOut(BaseModel):
    attempt_id: str
    assessment_id: str
    assessment_title: str
    status: Literal["in_progress", "submitted"]
    percentage: float | None = None
    submitted_at: UtcDatetime | None = None


class DashboardInsightsOut(BaseModel):
    """Compact, real-data summary used by the dashboard."""

    overall: OverallPerformanceOut
    strongest_topics: list[TopicInsightOut] = Field(default_factory=list)
    topics_to_revisit: list[TopicInsightOut] = Field(default_factory=list)
    repeated_mistakes_count: int = 0
    suggested_next_activity: RecommendationOut | None = None
    recent_attempts: list[DashboardRecentAttemptOut] = Field(default_factory=list)
    insufficient_data: list[str] = Field(default_factory=list)


class DashboardOut(BaseModel):
    profile: ProfileOut
    metrics: DashboardMetrics
    gamification: GamificationSummaryOut | None = None
    insights: DashboardInsightsOut | None = None


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    database: Literal["connected", "unavailable"]
    auth_configured: bool
    ai_configured: bool = False
