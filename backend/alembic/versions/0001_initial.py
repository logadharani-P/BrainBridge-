"""initial profiles and interests

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "profiles",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("full_name", sa.String(length=120), nullable=True),
        sa.Column("academic_level", sa.String(length=32), nullable=True),
        sa.Column("programme", sa.String(length=160), nullable=True),
        sa.Column("current_year", sa.Integer(), nullable=True),
        sa.Column("current_semester", sa.Integer(), nullable=True),
        sa.Column(
            "preferred_language", sa.String(length=8), nullable=False, server_default="en"
        ),
        sa.Column("learning_style", sa.String(length=32), nullable=True),
        sa.Column(
            "onboarding_completed", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "academic_level IS NULL OR academic_level IN "
            "('undergraduate','postgraduate','diploma','doctorate')",
            name="ck_profiles_academic_level",
        ),
        sa.CheckConstraint(
            "learning_style IS NULL OR learning_style IN "
            "('visual','auditory','reading_writing','kinesthetic','mixed')",
            name="ck_profiles_learning_style",
        ),
        sa.CheckConstraint("preferred_language IN ('en','ta')", name="ck_profiles_language"),
        sa.CheckConstraint(
            "current_year IS NULL OR (current_year BETWEEN 1 AND 6)",
            name="ck_profiles_current_year",
        ),
        sa.CheckConstraint(
            "current_semester IS NULL OR (current_semester BETWEEN 1 AND 12)",
            name="ck_profiles_current_semester",
        ),
    )
    op.create_index("ix_profiles_user_id", "profiles", ["user_id"], unique=True)
    op.create_index(
        "ix_profiles_onboarding_completed", "profiles", ["onboarding_completed"], unique=False
    )

    op.create_table(
        "student_interests",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("profile_id", "category", name="uq_student_interests_profile_category"),
        sa.CheckConstraint(
            "category IN ('Programming','Computer Science','Mathematics','Data Science',"
            "'Artificial Intelligence','Business','Communication Skills','Science',"
            "'General Knowledge')",
            name="ck_student_interests_category",
        ),
    )
    op.create_index("ix_student_interests_profile_id", "student_interests", ["profile_id"])


def downgrade() -> None:
    op.drop_index("ix_student_interests_profile_id", table_name="student_interests")
    op.drop_table("student_interests")
    op.drop_index("ix_profiles_onboarding_completed", table_name="profiles")
    op.drop_index("ix_profiles_user_id", table_name="profiles")
    op.drop_table("profiles")
