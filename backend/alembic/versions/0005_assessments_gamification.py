"""assessments, attempts, XP ledger, achievements, activities and study plans

Revision ID: 0005_assessments_gamification
Revises: 0004_resources
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_assessments_gamification"
down_revision: str | None = "0004_resources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Assessments
    # ------------------------------------------------------------------
    op.create_table(
        "assessments",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("programme", sa.String(length=160), nullable=True),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("difficulty", sa.String(length=8), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.CheckConstraint(
            "source_type IN ('ai','document')", name="ck_assessments_source_type"
        ),
        sa.CheckConstraint(
            "difficulty IN ('easy','medium','hard')", name="ck_assessments_difficulty"
        ),
        sa.CheckConstraint("language IN ('en','ta')", name="ck_assessments_language"),
        sa.CheckConstraint("question_count >= 1", name="ck_assessments_question_count"),
        sa.CheckConstraint("length(title) > 0", name="ck_assessments_title"),
        sa.CheckConstraint(
            "length(instructions) > 0", name="ck_assessments_instructions"
        ),
    )
    op.create_index(
        "ix_assessments_profile_created", "assessments", ["profile_id", "created_at"]
    )

    op.create_table(
        "assessment_questions",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("assessment_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("question_type", sa.String(length=24), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=True),
        sa.Column("correct_answer", sa.JSON(), nullable=False),
        sa.Column("rubric", sa.JSON(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("topic", sa.String(length=120), nullable=True),
        sa.Column("difficulty", sa.String(length=8), nullable=False),
        sa.Column(
            "points",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
        sa.Column("source_reference", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id"], ["assessments.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint(
            "assessment_id", "position", name="uq_assessment_questions_position"
        ),
        sa.CheckConstraint("position >= 0", name="ck_assessment_questions_position"),
        sa.CheckConstraint(
            "question_type IN ('mcq','multiple_select','true_false','short_answer')",
            name="ck_assessment_questions_type",
        ),
        sa.CheckConstraint(
            "difficulty IN ('easy','medium','hard')", name="ck_aq_difficulty"
        ),
        sa.CheckConstraint("points >= 1", name="ck_assessment_questions_points"),
        sa.CheckConstraint("length(prompt) > 0", name="ck_assessment_questions_prompt"),
        sa.CheckConstraint("length(explanation) > 0", name="ck_aq_explanation"),
    )
    op.create_index(
        "ix_assessment_questions_assessment", "assessment_questions", ["assessment_id"]
    )

    op.create_table(
        "assessment_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("assessment_id", sa.String(length=36), nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="in_progress",
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completion_time_seconds", sa.Integer(), nullable=True),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("answered_count", sa.Integer(), nullable=False),
        sa.Column("correct_count", sa.Integer(), nullable=False),
        sa.Column("incorrect_count", sa.Integer(), nullable=False),
        sa.Column("unanswered_count", sa.Integer(), nullable=False),
        sa.Column("needs_review_count", sa.Integer(), nullable=False),
        sa.Column("score_points", sa.Float(), nullable=False),
        sa.Column("max_points", sa.Float(), nullable=False),
        sa.Column("percentage", sa.Float(), nullable=True),
        sa.Column("topic_performance", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["assessment_id"], ["assessments.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "status IN ('in_progress','submitted')", name="ck_attempts_status"
        ),
        sa.CheckConstraint("total_questions >= 0", name="ck_attempts_total"),
        sa.CheckConstraint("answered_count >= 0", name="ck_attempts_answered"),
        sa.CheckConstraint("correct_count >= 0", name="ck_attempts_correct"),
        sa.CheckConstraint("incorrect_count >= 0", name="ck_attempts_incorrect"),
        sa.CheckConstraint("unanswered_count >= 0", name="ck_attempts_unanswered"),
        sa.CheckConstraint("needs_review_count >= 0", name="ck_attempts_review"),
        sa.CheckConstraint("score_points >= 0", name="ck_attempts_score"),
        sa.CheckConstraint("max_points >= 0", name="ck_attempts_max"),
        sa.CheckConstraint(
            "percentage IS NULL OR (percentage >= 0 AND percentage <= 100)",
            name="ck_attempts_percentage",
        ),
        sa.CheckConstraint(
            "completion_time_seconds IS NULL OR completion_time_seconds >= 0",
            name="ck_attempts_completion_time",
        ),
    )
    op.create_index(
        "ix_attempts_profile_submitted",
        "assessment_attempts",
        ["profile_id", "submitted_at"],
    )
    op.create_index(
        "ix_attempts_profile_assessment_status",
        "assessment_attempts",
        ["profile_id", "assessment_id", "status"],
    )
    op.create_index(
        "ix_attempts_assessment_status",
        "assessment_attempts",
        ["assessment_id", "status"],
    )

    op.create_table(
        "attempt_answers",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("attempt_id", sa.String(length=36), nullable=False),
        sa.Column("question_id", sa.String(length=36), nullable=False),
        sa.Column("submitted_answer", sa.JSON(), nullable=True),
        sa.Column("grading_status", sa.String(length=16), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("awarded_points", sa.Float(), nullable=False),
        sa.Column("grading_method", sa.String(length=16), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["assessment_attempts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["question_id"], ["assessment_questions.id"], ondelete="CASCADE"
        ),
        sa.UniqueConstraint(
            "attempt_id", "question_id", name="uq_attempt_answers_question"
        ),
        sa.CheckConstraint(
            "grading_status IN ('correct','incorrect','unanswered','needs_review')",
            name="ck_attempt_answers_status",
        ),
        sa.CheckConstraint(
            "grading_method IN ('auto','ai','review','none')",
            name="ck_attempt_answers_method",
        ),
        sa.CheckConstraint("awarded_points >= 0", name="ck_attempt_answers_points"),
    )
    op.create_index("ix_attempt_answers_attempt", "attempt_answers", ["attempt_id"])
    op.create_index("ix_attempt_answers_question", "attempt_answers", ["question_id"])

    # ------------------------------------------------------------------
    # Gamification
    # ------------------------------------------------------------------
    op.create_table(
        "achievement_definitions",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("icon", sa.String(length=64), nullable=False),
        sa.Column("condition_type", sa.String(length=48), nullable=False),
        sa.Column("condition_value", sa.Float(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.CheckConstraint("length(name) > 0", name="ck_achievement_defs_name"),
        sa.CheckConstraint("condition_value >= 0", name="ck_achievement_defs_value"),
    )

    op.create_table(
        "student_achievements",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("achievement_id", sa.String(length=64), nullable=False),
        sa.Column("source_attempt_id", sa.String(length=36), nullable=True),
        sa.Column(
            "unlocked_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["achievement_id"], ["achievement_definitions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["source_attempt_id"], ["assessment_attempts.id"], ondelete="SET NULL"
        ),
        sa.UniqueConstraint(
            "profile_id", "achievement_id", name="uq_student_achievements_profile_badge"
        ),
    )
    op.create_index(
        "ix_student_achievements_profile_unlocked",
        "student_achievements",
        ["profile_id", "unlocked_at"],
    )

    op.create_table(
        "xp_transactions",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "profile_id", "idempotency_key", name="uq_xp_profile_idempotency"
        ),
        sa.CheckConstraint("amount > 0", name="ck_xp_amount_positive"),
        sa.CheckConstraint("length(idempotency_key) > 0", name="ck_xp_idempotency"),
    )
    op.create_index("ix_xp_profile_created", "xp_transactions", ["profile_id", "created_at"])
    op.create_index("ix_xp_source", "xp_transactions", ["source_type", "source_id"])

    op.create_table(
        "learning_activities",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("activity_type", sa.String(length=48), nullable=False),
        sa.Column("activity_date", sa.Date(), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("reference_type", sa.String(length=32), nullable=False),
        sa.Column("reference_id", sa.String(length=36), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "profile_id", "idempotency_key", name="uq_learning_activity_idempotency"
        ),
        sa.CheckConstraint(
            "activity_type IN ('assessment_completed')",
            name="ck_learning_activity_type",
        ),
    )
    op.create_index(
        "ix_learning_activity_profile_date",
        "learning_activities",
        ["profile_id", "activity_date"],
    )

    # ------------------------------------------------------------------
    # Weekly study plans
    # ------------------------------------------------------------------
    op.create_table(
        "study_plans",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("week_end", sa.Date(), nullable=False),
        sa.Column("signals", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "profile_id", "week_start", name="uq_study_plans_profile_week"
        ),
        sa.CheckConstraint("week_end >= week_start", name="ck_study_plans_week"),
    )
    op.create_index(
        "ix_study_plans_profile_week", "study_plans", ["profile_id", "week_start"]
    )

    op.create_table(
        "study_plan_items",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("plan_id", sa.String(length=36), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("topic", sa.String(length=120), nullable=True),
        sa.Column("activity_type", sa.String(length=24), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.String(length=36), nullable=True),
        sa.Column(
            "completion_rule",
            sa.String(length=40),
            nullable=False,
            server_default="none",
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completion_reference_id", sa.String(length=36), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["study_plans.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "plan_id", "position", name="uq_study_plan_items_position"
        ),
        sa.CheckConstraint(
            "activity_type IN ('assessment','review','resource')",
            name="ck_study_plan_items_activity",
        ),
        sa.CheckConstraint(
            "priority IN ('high','medium','low')", name="ck_study_plan_items_priority"
        ),
        sa.CheckConstraint(
            "completion_rule IN ('assessment_completed_on_topic',"
            "'assessment_completed_any','none')",
            name="ck_study_plan_items_completion_rule",
        ),
        sa.CheckConstraint("length(title) > 0", name="ck_study_plan_items_title"),
        sa.CheckConstraint("length(reason) > 0", name="ck_study_plan_items_reason"),
    )
    op.create_index("ix_study_plan_items_plan", "study_plan_items", ["plan_id"])


def downgrade() -> None:
    op.drop_index("ix_study_plan_items_plan", table_name="study_plan_items")
    op.drop_table("study_plan_items")
    op.drop_index("ix_study_plans_profile_week", table_name="study_plans")
    op.drop_table("study_plans")

    op.drop_index(
        "ix_learning_activity_profile_date", table_name="learning_activities"
    )
    op.drop_table("learning_activities")

    op.drop_index("ix_xp_source", table_name="xp_transactions")
    op.drop_index("ix_xp_profile_created", table_name="xp_transactions")
    op.drop_table("xp_transactions")

    op.drop_index(
        "ix_student_achievements_profile_unlocked", table_name="student_achievements"
    )
    op.drop_table("student_achievements")
    op.drop_table("achievement_definitions")

    op.drop_index("ix_attempt_answers_question", table_name="attempt_answers")
    op.drop_index("ix_attempt_answers_attempt", table_name="attempt_answers")
    op.drop_table("attempt_answers")

    op.drop_index("ix_attempts_assessment_status", table_name="assessment_attempts")
    op.drop_index(
        "ix_attempts_profile_assessment_status", table_name="assessment_attempts"
    )
    op.drop_index("ix_attempts_profile_submitted", table_name="assessment_attempts")
    op.drop_table("assessment_attempts")

    op.drop_index(
        "ix_assessment_questions_assessment", table_name="assessment_questions"
    )
    op.drop_table("assessment_questions")

    op.drop_index("ix_assessments_profile_created", table_name="assessments")
    op.drop_table("assessments")
