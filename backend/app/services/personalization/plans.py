"""Weekly study plan grounded in real assessment, interest and material signals.

Only tasks with a server-verifiable completion rule can ever become complete.
Informational suggestions (for example reviewing an uploaded document) remain
open and reject client completion attempts honestly.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import (
    NotFoundError,
    UnsupportedPlanCompletionError,
    VerifiedActivityRequiredError,
)
from app.models.assessment import AssessmentAttempt, AssessmentQuestion, AttemptAnswer
from app.models.document import Document
from app.models.gamification import StudyPlan, StudyPlanItem
from app.models.profile import Profile
from app.schemas.personalization import (
    StudyPlanItemOut,
    StudyPlanOut,
    StudyPlanResponse,
)
from app.services.gamification.service import as_utc
from app.services.personalization.insights import LearningIntelligenceService

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def week_bounds(now: datetime) -> tuple[date, date]:
    current = as_utc(now)
    today = current.date()
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


class StudyPlanService:
    def __init__(self, db: Session, clock: Clock | None = None) -> None:
        self.db = db
        self._clock = clock or _utc_now

    def now(self) -> datetime:
        return as_utc(self._clock())

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_plan(
        self, profile: Profile, *, now: datetime | None = None
    ) -> StudyPlanResponse:
        current_time = as_utc(now or self.now())
        week_start, week_end = week_bounds(current_time)
        plan = self.db.scalar(
            select(StudyPlan).where(
                StudyPlan.profile_id == profile.id,
                StudyPlan.week_start == week_start,
            )
        )
        if plan is None:
            return StudyPlanResponse(
                plan=None,
                week_start=week_start,
                week_end=week_end,
                can_generate=True,
                note=(
                    "No study plan has been generated for this week yet. Generate one "
                    "from your real assessment results, interests and uploaded materials."
                ),
            )
        changed = self._sync_completions(profile, plan, current_time)
        if changed:
            self.db.commit()
        return StudyPlanResponse(
            plan=self._build_out(profile, plan),
            week_start=week_start,
            week_end=week_end,
            can_generate=False,
            note=(
                "This plan was created from your real activity at the start of the "
                "week. The weekly workload is intentionally light and does not "
                "guarantee score improvement."
            ),
        )

    def generate_plan(
        self, profile: Profile, *, now: datetime | None = None
    ) -> StudyPlanOut:
        current_time = as_utc(now or self.now())
        week_start, week_end = week_bounds(current_time)
        existing = self.db.scalar(
            select(StudyPlan).where(
                StudyPlan.profile_id == profile.id,
                StudyPlan.week_start == week_start,
            )
        )
        if existing is not None:
            if self._sync_completions(profile, existing, current_time):
                self.db.commit()
            return self._build_out(profile, existing)

        insights = LearningIntelligenceService(self.db).build_insights(
            profile, now=current_time
        )
        ready_docs = list(
            self.db.scalars(
                select(Document)
                .where(Document.profile_id == profile.id, Document.status == "ready")
                .order_by(Document.created_at.desc(), Document.id.desc())
                .limit(5)
            ).all()
        )
        specs = self._build_item_specs(profile, insights, ready_docs)
        plan = StudyPlan(
            profile_id=profile.id,
            week_start=week_start,
            week_end=week_end,
            created_at=current_time,
            updated_at=current_time,
            signals={
                "completed_attempts": insights.overall.completed_attempts,
                "focus_topics": [row.topic for row in insights.focus_topics],
                "repeated_mistake_topics": [
                    row.topic for row in insights.repeated_mistakes
                ],
                "ready_documents": len(ready_docs),
                "interests": [interest.category for interest in profile.interests],
                "average_percentage": insights.overall.average_percentage,
            },
        )
        self.db.add(plan)
        self.db.flush()
        for index, spec in enumerate(specs):
            self.db.add(
                StudyPlanItem(
                    plan_id=plan.id,
                    position=index,
                    title=spec["title"][:200],
                    reason=spec["reason"][:1200],
                    topic=(spec.get("topic") or None),
                    activity_type=spec["activity_type"],
                    priority=spec["priority"],
                    target_type=spec["target_type"],
                    target_id=spec.get("target_id"),
                    completion_rule=spec["completion_rule"],
                )
            )
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raced = self.db.scalar(
                select(StudyPlan).where(
                    StudyPlan.profile_id == profile.id,
                    StudyPlan.week_start == week_start,
                )
            )
            if raced is None:
                raise
            if self._sync_completions(profile, raced, current_time):
                self.db.commit()
            return self._build_out(profile, raced)
        self.db.refresh(plan)
        return self._build_out(profile, plan)

    def complete_item(
        self, profile: Profile, item_id: str, *, now: datetime | None = None
    ) -> StudyPlanItemOut:
        current_time = as_utc(now or self.now())
        item = self.db.scalar(
            select(StudyPlanItem)
            .join(StudyPlan, StudyPlan.id == StudyPlanItem.plan_id)
            .where(
                StudyPlanItem.id == item_id,
                StudyPlan.profile_id == profile.id,
            )
        )
        if item is None:
            raise NotFoundError(
                "Study plan item not found.", code="study_plan_item_not_found"
            )
        if item.completion_rule == "none":
            raise UnsupportedPlanCompletionError()
        plan = self.db.get(StudyPlan, item.plan_id)
        if plan is None:
            raise NotFoundError(
                "Study plan item not found.", code="study_plan_item_not_found"
            )
        if item.completed_at is None:
            self._sync_completions(profile, plan, current_time)
        if item.completed_at is None:
            self.db.rollback()
            raise VerifiedActivityRequiredError()
        self.db.commit()
        self.db.refresh(item)
        return self._build_item_out(item)

    # ------------------------------------------------------------------
    # Plan construction
    # ------------------------------------------------------------------

    def _build_item_specs(
        self, profile: Profile, insights: Any, ready_docs: list[Document]
    ) -> list[dict[str, Any]]:
        specs: list[dict[str, Any]] = []
        used_topics: set[str] = set()

        for mistake in insights.repeated_mistakes[:2]:
            topic = mistake.topic
            used_topics.add(topic.casefold())
            specs.append(
                {
                    "title": f"Revisit repeated mistakes in {topic}",
                    "reason": (
                        f"{mistake.incorrect_count} incorrect answers across "
                        f"{mistake.assessments_count} assessments"
                        + (
                            f" ({mistake.accuracy:.0%} accuracy)."
                            if mistake.accuracy is not None
                            else "."
                        )
                    ),
                    "topic": topic,
                    "activity_type": "assessment",
                    "priority": "high",
                    "target_type": "assessment_topic",
                    "completion_rule": "assessment_completed_on_topic",
                }
            )

        for topic_row in insights.focus_topics:
            if len(specs) >= 4:
                break
            if topic_row.topic.casefold() in used_topics:
                continue
            used_topics.add(topic_row.topic.casefold())
            specs.append(
                {
                    "title": f"Practise {topic_row.topic} with a focused assessment",
                    "reason": (
                        f"Accuracy of {(topic_row.accuracy or 0):.0%} across "
                        f"{topic_row.graded} graded answers. " + topic_row.evidence_note
                    )[:1200],
                    "topic": topic_row.topic,
                    "activity_type": "assessment",
                    "priority": "high",
                    "target_type": "assessment_topic",
                    "completion_rule": "assessment_completed_on_topic",
                }
            )

        if insights.overall.completed_attempts == 0 and len(specs) < 5:
            if insights.overall.in_progress_attempts > 0:
                title = "Complete your in-progress assessment"
                reason = (
                    "You have an assessment attempt in progress. Submitting it will "
                    "establish your first real performance baseline."
                )
            else:
                title = "Take a short baseline assessment"
                reason = (
                    "No submitted assessment exists yet. A short 5-question assessment "
                    "will establish a starting point for topic-level feedback."
                )
            specs.append(
                {
                    "title": title,
                    "reason": reason,
                    "topic": None,
                    "activity_type": "assessment",
                    "priority": "high",
                    "target_type": "assessment",
                    "completion_rule": "assessment_completed_any",
                }
            )

        if ready_docs and len(specs) < 5:
            latest_doc = ready_docs[0]
            specs.append(
                {
                    "title": f"Review uploaded material: {latest_doc.filename[:120]}",
                    "reason": (
                        f"You have {len(ready_docs)} ready uploaded document"
                        f"{'s' if len(ready_docs) != 1 else ''}. Re-read the sections "
                        "relevant to this week's practice before your next assessment. "
                        "This is a suggestion only and is not auto-marked complete."
                    ),
                    "topic": None,
                    "activity_type": "review",
                    "priority": "medium",
                    "target_type": "document",
                    "target_id": latest_doc.id,
                    "completion_rule": "none",
                }
            )

        if profile.interests and len(specs) < 5:
            interest = profile.interests[0].category
            specs.append(
                {
                    "title": f"Explore a book or video on {interest}",
                    "reason": (
                        f"{interest} is one of your saved learning interests. Find one "
                        "resource that fits this week's study session. This is a "
                        "suggestion only and is not auto-marked complete."
                    ),
                    "topic": None,
                    "activity_type": "resource",
                    "priority": "low",
                    "target_type": "interest",
                    "target_id": None,
                    "completion_rule": "none",
                }
            )

        if (
            insights.overall.completed_attempts > 0
            and not insights.focus_topics
            and not insights.repeated_mistakes
            and len(specs) < 5
        ):
            latest = insights.overall.latest_percentage
            specs.append(
                {
                    "title": "Keep your routine with a mixed assessment",
                    "reason": (
                        f"Your latest scored attempt was {latest:.0f}%. A short mixed "
                        "assessment helps you keep practising across topics."
                        if latest is not None
                        else "Complete another short mixed assessment to keep practising."
                    ),
                    "topic": None,
                    "activity_type": "assessment",
                    "priority": "medium",
                    "target_type": "assessment",
                    "completion_rule": "assessment_completed_any",
                }
            )

        if not specs:
            specs.append(
                {
                    "title": "Take a short baseline assessment",
                    "reason": (
                        "There are no assessment, material or interest signals yet. "
                        "A short baseline assessment starts your real learning history."
                    ),
                    "topic": None,
                    "activity_type": "assessment",
                    "priority": "medium",
                    "target_type": "assessment",
                    "completion_rule": "assessment_completed_any",
                }
            )
        return specs[:6]

    # ------------------------------------------------------------------
    # Verified completion
    # ------------------------------------------------------------------

    def _submitted_attempts_after(
        self, profile: Profile, plan: StudyPlan
    ) -> list[AssessmentAttempt]:
        created = as_utc(plan.created_at)
        attempts = list(
            self.db.scalars(
                select(AssessmentAttempt)
                .where(
                    AssessmentAttempt.profile_id == profile.id,
                    AssessmentAttempt.status == "submitted",
                )
                .order_by(AssessmentAttempt.submitted_at.asc(), AssessmentAttempt.id.asc())
            ).all()
        )
        return [
            attempt
            for attempt in attempts
            if attempt.submitted_at is not None
            and as_utc(attempt.submitted_at) >= created
        ]

    def _attempt_has_topic(self, attempt_id: str, topic: str) -> bool:
        target = topic.strip().casefold()
        if not target:
            return False
        topics = self.db.scalars(
            select(AssessmentQuestion.topic)
            .join(AttemptAnswer, AttemptAnswer.question_id == AssessmentQuestion.id)
            .where(
                AttemptAnswer.attempt_id == attempt_id,
                AttemptAnswer.grading_status.in_(["correct", "incorrect", "needs_review"]),
            )
        ).all()
        return any((item or "").strip().casefold() == target for item in topics)

    def _sync_completions(
        self, profile: Profile, plan: StudyPlan, now: datetime
    ) -> bool:
        items = list(
            self.db.scalars(
                select(StudyPlanItem)
                .where(
                    StudyPlanItem.plan_id == plan.id,
                    StudyPlanItem.completed_at.is_(None),
                    StudyPlanItem.completion_rule != "none",
                )
                .order_by(StudyPlanItem.position.asc())
            ).all()
        )
        if not items:
            return False
        candidates = self._submitted_attempts_after(profile, plan)
        if not candidates:
            return False
        changed = False
        for item in items:
            verified: AssessmentAttempt | None = None
            for attempt in candidates:
                if item.completion_rule == "assessment_completed_any":
                    verified = attempt
                    break
                if item.completion_rule == "assessment_completed_on_topic" and item.topic:
                    if self._attempt_has_topic(attempt.id, item.topic):
                        verified = attempt
                        break
            if verified is not None:
                item.completed_at = now
                item.completion_reference_id = verified.id
                changed = True
        return changed

    # ------------------------------------------------------------------
    # Read models
    # ------------------------------------------------------------------

    def _build_item_out(self, item: StudyPlanItem) -> StudyPlanItemOut:
        target_label: str | None = None
        if item.target_type == "document" and item.target_id:
            document = self.db.get(Document, item.target_id)
            target_label = document.filename if document is not None else None
        return StudyPlanItemOut(
            id=item.id,
            position=item.position,
            title=item.title,
            reason=item.reason,
            topic=item.topic,
            activity_type=item.activity_type,  # type: ignore[arg-type]
            priority=item.priority,  # type: ignore[arg-type]
            target_type=item.target_type,
            target_id=item.target_id,
            target_label=target_label,
            completion_rule=item.completion_rule,  # type: ignore[arg-type]
            can_mark_complete=item.completion_rule != "none",
            completed=item.completed_at is not None,
            completed_at=item.completed_at,
            completion_reference_id=item.completion_reference_id,
        )

    def _build_out(self, profile: Profile, plan: StudyPlan) -> StudyPlanOut:
        items = list(
            self.db.scalars(
                select(StudyPlanItem)
                .where(StudyPlanItem.plan_id == plan.id)
                .order_by(StudyPlanItem.position.asc())
            ).all()
        )
        built = [self._build_item_out(item) for item in items]
        completed = sum(1 for item in built if item.completed)
        total = len(built)
        percent = int((completed * 100) // total) if total else 0
        return StudyPlanOut(
            id=plan.id,
            week_start=plan.week_start,
            week_end=plan.week_end,
            signals=plan.signals,
            items=built,
            completed_count=completed,
            total_count=total,
            completion_percent=percent,
            created_at=plan.created_at,
            updated_at=plan.updated_at,
        )
