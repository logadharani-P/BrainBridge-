"""Server-side XP ledger, streaks, levels and achievement awarding.

All writes are idempotent per profile and event key. Assessment submission
calls the ``record_assessment_rewards`` helpers inside its own transaction so
answers, attempt totals, XP and achievements commit or roll back together.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.assessment import (
    Assessment,
    AssessmentAttempt,
    AssessmentQuestion,
    AttemptAnswer,
)
from app.models.gamification import (
    AchievementDefinition,
    LearningActivity,
    StudentAchievement,
    XpTransaction,
)
from app.models.profile import Profile
from app.schemas.assessment import AchievementBriefOut, AttemptRewardOut
from app.schemas.gamification import (
    AchievementOut,
    GamificationDashboardOut,
    GamificationStatsOut,
    GamificationSummaryOut,
    LearningActivityOut,
    LevelInfoOut,
    XpRuleOut,
    XpTransactionOut,
)
from app.services.gamification.rules import (
    ACHIEVEMENT_BY_ID,
    ACHIEVEMENT_RULES,
    TOPIC_MASTERY_MIN_ACCURACY,
    TOPIC_MASTERY_MIN_GRADED,
    XP_ASSESSMENT_COMPLETED,
    XP_PER_CORRECT_ANSWER,
    XP_PERFECT_SCORE_BONUS,
    XP_RULES,
    AchievementRule,
    LevelInfo,
    level_info,
)

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class StreakInfo:
    current_streak: int
    best_streak: int
    last_activity_date: date | None
    active_today: bool
    total_active_days: int


def compute_streaks(activity_dates: set[date], today: date) -> StreakInfo:
    """Compute current and best streaks from distinct verified activity days.

    A current streak remains alive when the latest activity was today or
    yesterday (the student still has the rest of today to continue it). It
    resets to zero after a full missed UTC day. Multiple activities on the same
    day are already collapsed into ``activity_dates``.
    """
    if not activity_dates:
        return StreakInfo(0, 0, None, False, 0)
    ordered = sorted(activity_dates)
    best = 0
    run = 1
    for previous, current in zip(ordered, ordered[1:]):
        if current - previous == timedelta(days=1):
            run += 1
        else:
            best = max(best, run)
            run = 1
    best = max(best, run)

    latest = ordered[-1]
    active_today = latest == today
    if latest not in (today, today - timedelta(days=1)):
        current_streak = 0
    else:
        current_streak = 1
        cursor = latest
        for candidate in reversed(ordered[:-1]):
            if candidate == cursor - timedelta(days=1):
                current_streak += 1
                cursor = candidate
            else:
                break
    return StreakInfo(
        current_streak=current_streak,
        best_streak=best,
        last_activity_date=latest,
        active_today=active_today,
        total_active_days=len(ordered),
    )


class GamificationService:
    def __init__(self, db: Session, clock: Clock | None = None) -> None:
        self.db = db
        self._clock = clock or utc_now

    def now(self) -> datetime:
        return as_utc(self._clock())

    # ------------------------------------------------------------------
    # Catalogue sync
    # ------------------------------------------------------------------

    def sync_achievement_definitions(self, *, commit: bool = True) -> None:
        """Mirror the central code catalogue into ``achievement_definitions``."""
        changed = False
        for rule in ACHIEVEMENT_RULES:
            row = self.db.get(AchievementDefinition, rule.id)
            if row is None:
                self.db.add(
                    AchievementDefinition(
                        id=rule.id,
                        name=rule.name,
                        description=rule.description,
                        icon=rule.icon,
                        condition_type=rule.condition_type,
                        condition_value=float(rule.condition_value),
                        sort_order=rule.sort_order,
                    )
                )
                changed = True
            else:
                if (
                    row.name != rule.name
                    or row.description != rule.description
                    or row.icon != rule.icon
                    or row.condition_type != rule.condition_type
                    or float(row.condition_value) != float(rule.condition_value)
                    or row.sort_order != rule.sort_order
                ):
                    row.name = rule.name
                    row.description = rule.description
                    row.icon = rule.icon
                    row.condition_type = rule.condition_type
                    row.condition_value = float(rule.condition_value)
                    row.sort_order = rule.sort_order
                    changed = True
        if changed:
            self.db.flush()
            if commit:
                self.db.commit()

    # ------------------------------------------------------------------
    # Ledger writes (transaction-safe, idempotent)
    # ------------------------------------------------------------------

    def total_xp(self, profile_id: str) -> int:
        value = self.db.scalar(
            select(func.coalesce(func.sum(XpTransaction.amount), 0)).where(
                XpTransaction.profile_id == profile_id
            )
        )
        return int(value or 0)

    def award_xp(
        self,
        profile_id: str,
        *,
        amount: int,
        event_type: str,
        source_type: str,
        source_id: str | None,
        idempotency_key: str,
        description: str,
        created_at: datetime | None = None,
    ) -> XpTransaction:
        """Append one ledger entry, returning the existing row on retry."""
        if amount <= 0:
            raise ValueError("XP award amount must be positive")
        existing = self.db.scalar(
            select(XpTransaction).where(
                XpTransaction.profile_id == profile_id,
                XpTransaction.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return existing
        transaction = XpTransaction(
            profile_id=profile_id,
            amount=int(amount),
            event_type=event_type,
            source_type=source_type,
            source_id=source_id,
            idempotency_key=idempotency_key,
            description=description[:255],
            created_at=created_at or self.now(),
        )
        try:
            with self.db.begin_nested():
                self.db.add(transaction)
                self.db.flush()
        except IntegrityError:
            existing = self.db.scalar(
                select(XpTransaction).where(
                    XpTransaction.profile_id == profile_id,
                    XpTransaction.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing
            raise
        return transaction

    def record_activity(
        self,
        profile_id: str,
        *,
        activity_type: str,
        occurred_at: datetime,
        reference_type: str,
        reference_id: str | None,
        idempotency_key: str,
        details: dict[str, Any] | None = None,
    ) -> LearningActivity:
        existing = self.db.scalar(
            select(LearningActivity).where(
                LearningActivity.profile_id == profile_id,
                LearningActivity.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            return existing
        event_time = as_utc(occurred_at)
        activity = LearningActivity(
            profile_id=profile_id,
            activity_type=activity_type,
            activity_date=event_time.date(),
            occurred_at=event_time,
            reference_type=reference_type,
            reference_id=reference_id,
            idempotency_key=idempotency_key,
            details=details,
        )
        try:
            with self.db.begin_nested():
                self.db.add(activity)
                self.db.flush()
        except IntegrityError:
            existing = self.db.scalar(
                select(LearningActivity).where(
                    LearningActivity.profile_id == profile_id,
                    LearningActivity.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing
            raise
        return activity

    def unlock_achievement(
        self,
        profile_id: str,
        achievement_id: str,
        *,
        source_attempt_id: str | None = None,
        unlocked_at: datetime | None = None,
    ) -> tuple[StudentAchievement, bool]:
        """Unlock once; returns ``(row, newly_unlocked)``."""
        if achievement_id not in ACHIEVEMENT_BY_ID:
            raise ValueError("unknown achievement")
        self.sync_achievement_definitions(commit=False)
        existing = self.db.scalar(
            select(StudentAchievement).where(
                StudentAchievement.profile_id == profile_id,
                StudentAchievement.achievement_id == achievement_id,
            )
        )
        if existing is not None:
            return existing, False
        row = StudentAchievement(
            profile_id=profile_id,
            achievement_id=achievement_id,
            source_attempt_id=source_attempt_id,
            unlocked_at=unlocked_at or self.now(),
        )
        try:
            with self.db.begin_nested():
                self.db.add(row)
                self.db.flush()
        except IntegrityError:
            existing = self.db.scalar(
                select(StudentAchievement).where(
                    StudentAchievement.profile_id == profile_id,
                    StudentAchievement.achievement_id == achievement_id,
                )
            )
            if existing is not None:
                return existing, False
            raise
        return row, True

    # ------------------------------------------------------------------
    # Assessment rewards
    # ------------------------------------------------------------------

    def record_assessment_rewards(
        self, profile: Profile, attempt: AssessmentAttempt
    ) -> None:
        """Award XP, activity and achievements inside the submit transaction.

        The caller owns commit/rollback. Every key is derived from the attempt
        id, so a retry or concurrent duplicate can never award twice.
        """
        submitted_at = as_utc(attempt.submitted_at or self.now())
        prefix = f"assessment_attempt:{attempt.id}"
        assessment = self.db.get(Assessment, attempt.assessment_id)
        title = assessment.title if assessment is not None else "assessment"

        self.award_xp(
            profile.id,
            amount=XP_ASSESSMENT_COMPLETED,
            event_type="assessment_completed",
            source_type="assessment_attempt",
            source_id=attempt.id,
            idempotency_key=f"{prefix}:completion",
            description=f"Completed assessment: {title}",
            created_at=submitted_at,
        )
        if attempt.correct_count > 0:
            self.award_xp(
                profile.id,
                amount=attempt.correct_count * XP_PER_CORRECT_ANSWER,
                event_type="correct_answer",
                source_type="assessment_attempt",
                source_id=attempt.id,
                idempotency_key=f"{prefix}:correct_answers",
                description=(
                    f"{attempt.correct_count} correct answer"
                    f"{'' if attempt.correct_count == 1 else 's'}: {title}"
                ),
                created_at=submitted_at,
            )
        is_perfect = (
            attempt.total_questions > 0
            and attempt.needs_review_count == 0
            and attempt.unanswered_count == 0
            and attempt.percentage is not None
            and abs(attempt.percentage - 100.0) < 1e-9
        )
        if is_perfect:
            self.award_xp(
                profile.id,
                amount=XP_PERFECT_SCORE_BONUS,
                event_type="perfect_score",
                source_type="assessment_attempt",
                source_id=attempt.id,
                idempotency_key=f"{prefix}:perfect",
                description=f"Perfect score bonus: {title}",
                created_at=submitted_at,
            )

        self.record_activity(
            profile.id,
            activity_type="assessment_completed",
            occurred_at=submitted_at,
            reference_type="assessment_attempt",
            reference_id=attempt.id,
            idempotency_key=f"{prefix}:activity",
            details={
                "assessment_id": attempt.assessment_id,
                "assessment_title": title,
                "percentage": attempt.percentage,
                "description": f"Completed assessment: {title}",
            },
        )
        self.evaluate_achievements(profile.id, source_attempt_id=attempt.id)

    def evaluate_achievements(
        self,
        profile_id: str,
        *,
        source_attempt_id: str | None = None,
        now: datetime | None = None,
    ) -> list[AchievementRule]:
        current_time = as_utc(now or self.now())
        metrics = self._achievement_metrics(profile_id, current_time)
        newly: list[AchievementRule] = []
        for rule in ACHIEVEMENT_RULES:
            value = metrics.get(rule.condition_type, 0.0)
            if value >= rule.condition_value:
                _, created = self.unlock_achievement(
                    profile_id,
                    rule.id,
                    source_attempt_id=source_attempt_id,
                    unlocked_at=current_time,
                )
                if created:
                    newly.append(rule)
        return newly

    def attempt_reward_summary(self, attempt_id: str) -> AttemptRewardOut:
        xp_ledger_rows = self.db.scalars(
            select(XpTransaction).where(
                XpTransaction.source_type == "assessment_attempt",
                XpTransaction.source_id == attempt_id,
            )
        ).all()
        xp = sum(int(row.amount) for row in xp_ledger_rows)
        profile_ids = {row.profile_id for row in xp_ledger_rows}
        total_after = 0
        total_before = 0
        if profile_ids:
            profile_id = next(iter(profile_ids))
            total_after = self.total_xp(profile_id)
            total_before = max(0, total_after - xp)
        before_level = level_info(total_before)
        after_level = level_info(total_after)
        rows = self.db.execute(
            select(StudentAchievement, AchievementDefinition)
            .join(
                AchievementDefinition,
                AchievementDefinition.id == StudentAchievement.achievement_id,
            )
            .where(StudentAchievement.source_attempt_id == attempt_id)
            .order_by(AchievementDefinition.sort_order.asc())
        ).all()
        return AttemptRewardOut(
            xp_awarded=int(xp or 0),
            total_xp=total_after,
            previous_level=before_level.level,
            level=after_level.level,
            level_title=after_level.title,
            leveled_up=after_level.level > before_level.level,
            new_achievements=[
                AchievementBriefOut(
                    id=definition.id,
                    name=definition.name,
                    description=definition.description,
                    icon=definition.icon,
                )
                for _, definition in rows
            ],
        )

    # ------------------------------------------------------------------
    # Streaks and metrics
    # ------------------------------------------------------------------

    def activity_dates(self, profile_id: str) -> set[date]:
        rows = self.db.scalars(
            select(LearningActivity.activity_date)
            .where(LearningActivity.profile_id == profile_id)
            .distinct()
        ).all()
        return {row for row in rows if row is not None}

    def streaks(self, profile_id: str, now: datetime | None = None) -> StreakInfo:
        current_time = as_utc(now or self.now())
        return compute_streaks(self.activity_dates(profile_id), current_time.date())

    def _achievement_metrics(
        self, profile_id: str, now: datetime
    ) -> dict[str, float]:
        attempts_submitted = int(
            self.db.scalar(
                select(func.count(AssessmentAttempt.id)).where(
                    AssessmentAttempt.profile_id == profile_id,
                    AssessmentAttempt.status == "submitted",
                )
            )
            or 0
        )
        perfect_scores = int(
            self.db.scalar(
                select(func.count(AssessmentAttempt.id)).where(
                    AssessmentAttempt.profile_id == profile_id,
                    AssessmentAttempt.status == "submitted",
                    AssessmentAttempt.total_questions > 0,
                    AssessmentAttempt.needs_review_count == 0,
                    AssessmentAttempt.unanswered_count == 0,
                    AssessmentAttempt.percentage >= 99.999999,
                )
            )
            or 0
        )
        streak = self.streaks(profile_id, now)
        return {
            "assessments_completed": float(attempts_submitted),
            "perfect_scores": float(perfect_scores),
            "streak_best": float(streak.best_streak),
            "learning_days": float(streak.total_active_days),
            "mastered_topics": float(self._mastered_topic_count(profile_id)),
        }

    def _mastered_topic_count(self, profile_id: str) -> int:
        rows = self.db.execute(
            select(
                AssessmentQuestion.topic,
                AttemptAnswer.grading_status,
            )
            .join(AttemptAnswer, AttemptAnswer.question_id == AssessmentQuestion.id)
            .join(
                AssessmentAttempt,
                AssessmentAttempt.id == AttemptAnswer.attempt_id,
            )
            .where(
                AssessmentAttempt.profile_id == profile_id,
                AssessmentAttempt.status == "submitted",
                AssessmentQuestion.topic.is_not(None),
                AttemptAnswer.grading_status.in_(["correct", "incorrect"]),
            )
        ).all()
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for topic, status in rows:
            key = (topic or "").strip()
            if not key:
                continue
            counts[key][1] += 1
            if status == "correct":
                counts[key][0] += 1
        mastered = 0
        for correct, graded in counts.values():
            if graded >= TOPIC_MASTERY_MIN_GRADED and (correct / graded) >= TOPIC_MASTERY_MIN_ACCURACY:
                mastered += 1
        return mastered

    # ------------------------------------------------------------------
    # Read models
    # ------------------------------------------------------------------

    def build_summary(
        self, profile_id: str, *, now: datetime | None = None
    ) -> GamificationSummaryOut:
        current_time = as_utc(now or self.now())
        total_xp = self.total_xp(profile_id)
        level = level_info(total_xp)
        streak = self.streaks(profile_id, current_time)
        earned = int(
            self.db.scalar(
                select(func.count(StudentAchievement.id)).where(
                    StudentAchievement.profile_id == profile_id
                )
            )
            or 0
        )
        return GamificationSummaryOut(
            total_xp=total_xp,
            level=LevelInfoOut(**level.__dict__),
            current_streak=streak.current_streak,
            best_streak=streak.best_streak,
            last_activity_date=streak.last_activity_date,
            active_today=streak.active_today,
            badges_earned=earned,
            badges_total=len(ACHIEVEMENT_RULES),
        )

    def _achievement_brief(self, rows: list[StudentAchievement]) -> dict[str, StudentAchievement]:
        return {row.achievement_id: row for row in rows}

    def build_dashboard(
        self,
        profile: Profile,
        *,
        now: datetime | None = None,
        history_limit: int = 20,
    ) -> GamificationDashboardOut:
        current_time = as_utc(now or self.now())
        self.sync_achievement_definitions(commit=True)
        total_xp = self.total_xp(profile.id)
        level = level_info(total_xp)
        streak = self.streaks(profile.id, current_time)
        earned_rows = list(
            self.db.scalars(
                select(StudentAchievement).where(
                    StudentAchievement.profile_id == profile.id
                )
            ).all()
        )
        earned_map = self._achievement_brief(earned_rows)
        metrics = self._achievement_metrics(profile.id, current_time)

        achievements: list[AchievementOut] = []
        for rule in sorted(ACHIEVEMENT_RULES, key=lambda item: item.sort_order):
            unlocked = earned_map.get(rule.id)
            current_value = metrics.get(rule.condition_type, 0.0)
            target = float(rule.condition_value)
            percent = 100 if target <= 0 else min(100, int((current_value * 100) // target))
            if unlocked is not None:
                percent = 100
                current_value = max(current_value, target)
            achievements.append(
                AchievementOut(
                    id=rule.id,
                    name=rule.name,
                    description=rule.description,
                    icon=rule.icon,
                    condition_type=rule.condition_type,
                    condition_value=target,
                    earned=unlocked is not None,
                    unlocked_at=unlocked.unlocked_at if unlocked is not None else None,
                    progress_current=round(current_value, 2),
                    progress_target=target,
                    progress_percent=percent,
                )
            )

        recent_xp = list(
            self.db.scalars(
                select(XpTransaction)
                .where(XpTransaction.profile_id == profile.id)
                .order_by(XpTransaction.created_at.desc(), XpTransaction.id.desc())
                .limit(10)
            ).all()
        )
        activity_rows = list(
            self.db.scalars(
                select(LearningActivity)
                .where(LearningActivity.profile_id == profile.id)
                .order_by(
                    LearningActivity.occurred_at.desc(), LearningActivity.id.desc()
                )
                .limit(10)
            ).all()
        )
        recent_activities = [
            LearningActivityOut(
                id=row.id,
                activity_type=row.activity_type,
                activity_date=row.activity_date,
                occurred_at=row.occurred_at,
                reference_type=row.reference_type,
                reference_id=row.reference_id,
                description=str(
                    (row.details or {}).get("description")
                    or "Completed a verified learning activity"
                )[:255],
            )
            for row in activity_rows
        ]

        submitted = list(
            self.db.scalars(
                select(AssessmentAttempt).where(
                    AssessmentAttempt.profile_id == profile.id,
                    AssessmentAttempt.status == "submitted",
                )
            ).all()
        )
        total_correct = sum(row.correct_count for row in submitted)
        total_incorrect = sum(row.incorrect_count for row in submitted)
        graded = total_correct + total_incorrect
        total_answered = sum(row.answered_count for row in submitted)
        accuracy = (total_correct / graded) if graded > 0 else None

        summary = GamificationSummaryOut(
            total_xp=total_xp,
            level=LevelInfoOut(**level.__dict__),
            current_streak=streak.current_streak,
            best_streak=streak.best_streak,
            last_activity_date=streak.last_activity_date,
            active_today=streak.active_today,
            badges_earned=len(earned_map),
            badges_total=len(ACHIEVEMENT_RULES),
        )
        if streak.total_active_days == 0:
            note = (
                "No verified learning activity has been recorded yet. Complete an "
                "assessment to start a streak. Streak days use UTC consistently and "
                "multiple activities on one day count once."
            )
        elif streak.current_streak == 0:
            note = (
                "Your current streak reset after at least one full missed UTC day. "
                "Complete an assessment today to start a new streak. Best streak "
                "and active-day counts remain in your history."
            )
        else:
            note = (
                "Current streak counts consecutive UTC days with at least one "
                "verified assessment completion. Multiple activities on the same "
                "day count once; a current streak stays alive through the end of "
                "the day after your latest activity."
            )

        return GamificationDashboardOut(
            summary=summary,
            achievements=achievements,
            xp_rules=[
                XpRuleOut(event_type=event_type, label=label, amount=amount)
                for event_type, label, amount in XP_RULES
            ],
            recent_xp=[XpTransactionOut.model_validate(row) for row in recent_xp],
            recent_activities=recent_activities,
            stats=GamificationStatsOut(
                assessments_completed=len(submitted),
                total_answered=total_answered,
                total_correct=total_correct,
                accuracy=accuracy,
            ),
            streak_note=note,
            generated_at=current_time,
        )

    def list_xp_history(
        self, profile: Profile, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[XpTransactionOut], int]:
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        total = int(
            self.db.scalar(
                select(func.count(XpTransaction.id)).where(
                    XpTransaction.profile_id == profile.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(XpTransaction)
                .where(XpTransaction.profile_id == profile.id)
                .order_by(XpTransaction.created_at.desc(), XpTransaction.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return [XpTransactionOut.model_validate(row) for row in rows], total

    def list_activities(
        self, profile: Profile, *, limit: int = 20, offset: int = 0
    ) -> tuple[list[LearningActivityOut], int]:
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        total = int(
            self.db.scalar(
                select(func.count(LearningActivity.id)).where(
                    LearningActivity.profile_id == profile.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(LearningActivity)
                .where(LearningActivity.profile_id == profile.id)
                .order_by(
                    LearningActivity.occurred_at.desc(), LearningActivity.id.desc()
                )
                .limit(limit)
                .offset(offset)
            ).all()
        )
        items = [
            LearningActivityOut(
                id=row.id,
                activity_type=row.activity_type,
                activity_date=row.activity_date,
                occurred_at=row.occurred_at,
                reference_type=row.reference_type,
                reference_id=row.reference_id,
                description=str(
                    (row.details or {}).get("description")
                    or "Completed a verified learning activity"
                )[:255],
            )
            for row in rows
        ]
        return items, total
