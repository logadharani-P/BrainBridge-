"""AI provider status endpoint.

Configuration visibility only. Feature endpoints (assistant, summaries,
assessments) arrive in later Phase 2 tasks and will depend on ``AIProviderDep``.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser
from app.core.config import Settings, get_settings
from app.schemas.ai import AIStatusOut
from app.services.ai import describe_ai_configuration

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get(
    "/status",
    response_model=AIStatusOut,
    summary="AI provider configuration status",
)
def ai_status(
    _user: CurrentUser,
    settings: Settings = Depends(get_settings),
) -> AIStatusOut:
    """Report which provider is selected and whether the server can reach it.

    Requires authentication and never returns credentials. A ``configured:
    false`` result means AI features will return HTTP 503 until the backend
    environment provides the provider's API key.
    """
    return describe_ai_configuration(settings)
