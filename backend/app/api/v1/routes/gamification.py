"""Gamification dashboard, XP ledger history and verified learning activity."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    CurrentProfile,
    GamificationServiceDep,
)
from app.core.rate_limit import rate_limit
from app.schemas.gamification import (
    GamificationActivityListOut,
    GamificationDashboardOut,
    GamificationSummaryOut,
    XpHistoryOut,
)

router = APIRouter(prefix="/gamification", tags=["gamification"])

READ_RATE_LIMIT = 120


@router.get(
    "/dashboard",
    response_model=GamificationDashboardOut,
    summary="XP, level, streaks, badges and verified learning activity",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="gamification-dashboard"))
    ],
)
def gamification_dashboard(
    profile: CurrentProfile, service: GamificationServiceDep
) -> GamificationDashboardOut:
    return service.build_dashboard(profile)


@router.get(
    "/summary",
    response_model=GamificationSummaryOut,
    summary="Compact XP, level and streak summary",
)
def gamification_summary(
    profile: CurrentProfile, service: GamificationServiceDep
) -> GamificationSummaryOut:
    return service.build_summary(profile.id)


@router.get(
    "/xp",
    response_model=XpHistoryOut,
    summary="Paginated XP ledger entries (auditable, append-only)",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="gamification-xp"))
    ],
)
def xp_history(
    profile: CurrentProfile,
    service: GamificationServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> XpHistoryOut:
    items, total = service.list_xp_history(profile, limit=limit, offset=offset)
    return XpHistoryOut(items=items, total=total, limit=limit, offset=offset)


@router.get(
    "/activity",
    response_model=GamificationActivityListOut,
    summary="Paginated verified learning activity history",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="gamification-activity"))
    ],
)
def activity_history(
    profile: CurrentProfile,
    service: GamificationServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> GamificationActivityListOut:
    items, total = service.list_activities(profile, limit=limit, offset=offset)
    return GamificationActivityListOut(
        items=items, total=total, limit=limit, offset=offset
    )
