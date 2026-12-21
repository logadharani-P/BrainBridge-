"""Schemas for the XP ledger, levels, streaks, badges and gamification dashboard."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import UtcDatetime


class AchievementOut(BaseModel):
    id: str
    name: str
    description: str
    icon: str
    condition_type: str
    condition_value: float
    earned: bool
    unlocked_at: UtcDatetime | None = None
    progress_current: float = 0.0
    progress_target: float
    progress_percent: int = Field(ge=0, le=100)


class LevelInfoOut(BaseModel):
    level: int = Field(ge=1)
    title: str
    total_xp: int = Field(ge=0)
    current_level_xp: int = Field(ge=0)
    next_level_xp: int | None = None
    xp_to_next_level: int | None = None
    progress_percent: int = Field(ge=0, le=100)
    is_max_level: bool = False


class XpRuleOut(BaseModel):
    event_type: str
    label: str
    amount: int = Field(ge=0)


class XpTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    amount: int
    event_type: str
    source_type: str
    source_id: str | None
    description: str
    created_at: UtcDatetime


class LearningActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    activity_type: str
    activity_date: date
    occurred_at: UtcDatetime
    reference_type: str
    reference_id: str | None
    description: str


class GamificationStatsOut(BaseModel):
    assessments_completed: int = 0
    total_answered: int = 0
    total_correct: int = 0
    accuracy: float | None = None


class GamificationSummaryOut(BaseModel):
    total_xp: int
    level: LevelInfoOut
    current_streak: int
    best_streak: int
    last_activity_date: date | None = None
    active_today: bool = False
    badges_earned: int
    badges_total: int


class GamificationDashboardOut(BaseModel):
    summary: GamificationSummaryOut
    achievements: list[AchievementOut]
    xp_rules: list[XpRuleOut]
    recent_xp: list[XpTransactionOut]
    recent_activities: list[LearningActivityOut]
    stats: GamificationStatsOut
    streak_note: str
    generated_at: UtcDatetime


class GamificationActivityListOut(BaseModel):
    items: list[LearningActivityOut]
    total: int
    limit: int
    offset: int


class XpHistoryOut(BaseModel):
    items: list[XpTransactionOut]
    total: int
    limit: int
    offset: int
