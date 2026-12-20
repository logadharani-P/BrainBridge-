"""Dashboard metrics computed exclusively from persisted Phase 1 data."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.profile import Profile
from app.schemas.profile import DashboardMetrics, DashboardOut, ProfileOut
from app.services.profile_service import ProfileService


class DashboardService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def build(self, profile: Profile) -> DashboardOut:
        created = profile.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        age_days = max(0, (datetime.now(timezone.utc) - created).days)

        metrics = DashboardMetrics(
            profile_completeness=ProfileService.completeness_percentage(profile),
            interests_count=len(profile.interests),
            member_since_days=age_days,
        )
        return DashboardOut(
            profile=ProfileOut.model_validate(profile),
            metrics=metrics,
        )
