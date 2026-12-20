"""Dashboard endpoint backed by real profile data only."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import CurrentProfile, get_dashboard_service
from app.schemas.profile import DashboardOut
from app.services.dashboard_service import DashboardService

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardOut, summary="Student dashboard summary")
def read_dashboard(
    profile: CurrentProfile,
    service: DashboardService = Depends(get_dashboard_service),
) -> DashboardOut:
    return service.build(profile)
