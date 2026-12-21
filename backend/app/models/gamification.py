"""Gamification and weekly study plan models.

XP is an append-only ledger: clients never submit XP values. Every write has a
unique idempotency key per profile so retries or duplicate submissions cannot
award the same event twice. Achievements are awarded only after server-side
condition checks against persisted activity. Streaks are derived from verified
learning activity dates (UTC).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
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

ACTIVITY_TYPES = ("assessment_completed",)
STUDY_PLAN_PRIORITIES = ("high", "medium", "low")
STUDY_PLAN_ACTIVITY_TYPES = ("assessment", "review", "resource")
STUDY_PLAN_COMPLETION_RULES = (
    "assessment_completed_on_topic",
    "assessment_completed_any",
    "none",
)


class AchievementDefinition(Base):
    """Persisted catalogue mirror of the central achievement rules in code."""

    __tablename__ = "achievement_definitions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    icon: Mapped[str] = mapped_column(String(64), nullable=False)
    condition_type: Mapped[str] = mapped_column(String(48), nullable=False)
    condition_value: Mapped[float] = mapped_column(Float, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        CheckConstraint("length(name) > 0", name="ck_achievement_defs_name"),
        CheckConstraint("condition_value >= 0", name="ck_achievement_defs_value"),
    )


class StudentAchievement(Base):
    __tablename__ = "student_achievements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    achievement_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("achievement_definitions.id", ondelete="RESTRICT"), nullable=False
    )
    source_attempt_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("assessment_attempts.id", ondelete="SET NULL"), nullable=True
    )
    unlocked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "profile_id", "achievement_id", name="uq_student_achievements_profile_badge"
        ),
        Index("ix_student_achievements_profile_unlocked", "profile_id", "unlocked_at"),
    )


class XpTransaction(Base):
    __tablename__ = "xp_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("profile_id", "idempotency_key", name="uq_xp_profile_idempotency"),
        CheckConstraint("amount > 0", name="ck_xp_amount_positive"),
        CheckConstraint("length(idempotency_key) > 0", name="ck_xp_idempotency"),
        Index("ix_xp_profile_created", "profile_id", "created_at"),
        Index("ix_xp_source", "source_type", "source_id"),
    )


class LearningActivity(Base):
    __tablename__ = "learning_activities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    activity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    activity_date: Mapped[date] = mapped_column(Date, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    reference_type: Mapped[str] = mapped_column(String(32), nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "profile_id", "idempotency_key", name="uq_learning_activity_idempotency"
        ),
        CheckConstraint(
            "activity_type IN ('assessment_completed')",
            name="ck_learning_activity_type",
        ),
        Index("ix_learning_activity_profile_date", "profile_id", "activity_date"),
    )


class StudyPlan(Base, TimestampMixin):
    __tablename__ = "study_plans"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    week_start: Mapped[date] = mapped_column(Date, nullable=False)
    week_end: Mapped[date] = mapped_column(Date, nullable=False)
    # Compact snapshot of the real signals used when the plan was built.
    signals: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    items: Mapped[list["StudyPlanItem"]] = relationship(
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="StudyPlanItem.position",
        passive_deletes=True,
    )

    __table_args__ = (
        UniqueConstraint("profile_id", "week_start", name="uq_study_plans_profile_week"),
        CheckConstraint("week_end >= week_start", name="ck_study_plans_week"),
        Index("ix_study_plans_profile_week", "profile_id", "week_start"),
    )


class StudyPlanItem(Base):
    __tablename__ = "study_plan_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    plan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True)
    activity_type: Mapped[str] = mapped_column(String(24), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    completion_rule: Mapped[str] = mapped_column(
        String(40), nullable=False, default="none", server_default="none"
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completion_reference_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    plan: Mapped[StudyPlan] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("plan_id", "position", name="uq_study_plan_items_position"),
        CheckConstraint(
            "activity_type IN ('assessment','review','resource')",
            name="ck_study_plan_items_activity",
        ),
        CheckConstraint(
            "priority IN ('high','medium','low')", name="ck_study_plan_items_priority"
        ),
        CheckConstraint(
            "completion_rule IN ('assessment_completed_on_topic',"
            "'assessment_completed_any','none')",
            name="ck_study_plan_items_completion_rule",
        ),
        CheckConstraint("length(title) > 0", name="ck_study_plan_items_title"),
        CheckConstraint("length(reason) > 0", name="ck_study_plan_items_reason"),
        Index("ix_study_plan_items_plan", "plan_id"),
    )
