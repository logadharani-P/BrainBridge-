"""Student profile and interest models.

Phase 1 owns these two tables. Later phases add their own models and migrations.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, new_uuid

ACADEMIC_LEVELS = ("undergraduate", "postgraduate", "diploma", "doctorate")
LEARNING_STYLES = ("visual", "auditory", "reading_writing", "kinesthetic", "mixed")
LANGUAGES = ("en", "ta")
INTEREST_CATEGORIES = (
    "Programming",
    "Computer Science",
    "Mathematics",
    "Data Science",
    "Artificial Intelligence",
    "Business",
    "Communication Skills",
    "Science",
    "General Knowledge",
)


class Profile(Base, TimestampMixin):
    __tablename__ = "profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)

    full_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    academic_level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    programme: Mapped[str | None] = mapped_column(String(160), nullable=True)
    current_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_semester: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    learning_style: Mapped[str | None] = mapped_column(String(32), nullable=True)
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    interests: Mapped[list["StudentInterest"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", lazy="selectin"
    )

    __table_args__ = (
        CheckConstraint(
            "academic_level IS NULL OR academic_level IN "
            "('undergraduate','postgraduate','diploma','doctorate')",
            name="ck_profiles_academic_level",
        ),
        CheckConstraint(
            "learning_style IS NULL OR learning_style IN "
            "('visual','auditory','reading_writing','kinesthetic','mixed')",
            name="ck_profiles_learning_style",
        ),
        CheckConstraint("preferred_language IN ('en','ta')", name="ck_profiles_language"),
        CheckConstraint(
            "current_year IS NULL OR (current_year BETWEEN 1 AND 6)",
            name="ck_profiles_current_year",
        ),
        CheckConstraint(
            "current_semester IS NULL OR (current_semester BETWEEN 1 AND 12)",
            name="ck_profiles_current_semester",
        ),
        Index("ix_profiles_onboarding_completed", "onboarding_completed"),
    )


class StudentInterest(Base):
    __tablename__ = "student_interests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    profile: Mapped[Profile] = relationship(back_populates="interests")

    __table_args__ = (
        UniqueConstraint("profile_id", "category", name="uq_student_interests_profile_category"),
        CheckConstraint(
            "category IN ('Programming','Computer Science','Mathematics','Data Science',"
            "'Artificial Intelligence','Business','Communication Skills','Science',"
            "'General Knowledge')",
            name="ck_student_interests_category",
        ),
    )
