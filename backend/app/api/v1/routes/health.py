"""Health endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.database.session import check_database_connection
from app.schemas.profile import HealthOut

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut, summary="Service health")
def health(settings: Settings = Depends(get_settings)) -> HealthOut:
    db_ok = check_database_connection()
    return HealthOut(
        status="ok" if db_ok else "degraded",
        version=settings.app_version,
        environment=settings.environment,
        database="connected" if db_ok else "unavailable",
        auth_configured=settings.auth_is_configured,
        ai_configured=settings.ai_is_configured,
    )
