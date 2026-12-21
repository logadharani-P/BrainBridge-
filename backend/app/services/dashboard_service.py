"""Dashboard summary computed exclusively from persisted profile and learning data."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assessment import Assessment, AssessmentAttempt
from app.models.profile import Profile
from app.schemas.profile import (
    DashboardInsightsOut,
    DashboardMetrics,
    DashboardOut,
    DashboardRecentAttemptOut,
    ProfileOut,
)
from app.services.gamification.service import GamificationService
from app.services.personalization.insights import LearningIntelligenceService
from app.services.profile_service import ProfileService


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def build(self, profile: Profile) -> DashboardOut:
        created = profile.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        age_days = max(0, (now - created).days)

        metrics = DashboardMetrics(
            profile_completeness=ProfileService.completeness_percentage(profile),
            interests_count=len(profile.interests),
            member_since_days=age_days,
        )

        insights = LearningIntelligenceService(self.db).build_insights(
            profile, now=now
        )
        gamification = GamificationService(self.db).build_summary(
            profile.id, now=now
        )

        recent_rows = self.db.execute(
            select(AssessmentAttempt, Assessment)
            .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
            .where(
                AssessmentAttempt.profile_id == profile.id,
                Assessment.profile_id == profile.id,
            )
            .order_by(
                AssessmentAttempt.started_at.desc(), AssessmentAttempt.id.desc()
            )
            .limit(5)
        ).all()
        recent_attempts = [
            DashboardRecentAttemptOut(
                attempt_id=attempt.id,
                assessment_id=assessment.id,
                assessment_title=assessment.title,
                status=attempt.status,  # type: ignore[arg-type]
                percentage=attempt.percentage,
                submitted_at=attempt.submitted_at,
            )
            for attempt, assessment in recent_rows
        ]
        suggested = (
            insights.recommendations[0] if insights.recommendations else None
        )
        dashboard_insights = DashboardInsightsOut(
            overall=insights.overall,
            strongest_topics=insights.strengths[:3],
            topics_to_revisit=insights.focus_topics[:3],
            repeated_mistakes_count=len(insights.repeated_mistakes),
            suggested_next_activity=suggested,
            recent_attempts=recent_attempts,
            insufficient_data=insights.insufficient_data,
        )

        return DashboardOut(
            profile=ProfileOut.model_validate(profile),
            metrics=metrics,
            gamification=gamification,
            insights=dashboard_insights,
        )
