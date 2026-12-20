"""Shared FastAPI dependencies: authentication, profile, services."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, ConfigurationError
from app.core.security import AuthenticatedUser, decode_access_token
from app.database.session import get_db
from app.models.profile import Profile
from app.services.ai import AIProvider, create_ai_provider
from app.services.assistant_service import AssistantService
from app.services.dashboard_service import DashboardService
from app.services.documents.service import DocumentService
from app.services.embeddings import EmbeddingProvider, create_embedding_provider
from app.services.profile_service import ProfileService
from app.services.storage import DocumentStorage, create_document_storage
from app.services.study import FlashcardService, PracticeQuestionService, SummaryService

_bearer = HTTPBearer(auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthenticatedUser:
    """Verify the Supabase access token sent as a Bearer credential."""
    token = credentials.credentials if credentials else None
    if not token:
        raise AuthenticationError("Authentication required. Please sign in.")
    return decode_access_token(token)


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def get_current_profile(user: CurrentUser, db: DbSession) -> Profile:
    """Load (or lazily provision) the profile owned by the authenticated user.

    Scoping is by ``user.id`` taken from the verified token. The client never
    supplies an identifier, so one student cannot address another's record.
    """
    return ProfileService(db).get_or_create(user_id=user.id, email=user.email)


CurrentProfile = Annotated[Profile, Depends(get_current_profile)]


def get_profile_service(db: DbSession) -> ProfileService:
    return ProfileService(db)


def get_dashboard_service(db: DbSession) -> DashboardService:
    return DashboardService(db)


def get_assistant_service(db: DbSession) -> AssistantService:
    return AssistantService(db)


def get_ai_provider(settings: SettingsDep) -> AIProvider:
    """Resolve the configured AI provider for the current request.

    Raises ``AIProviderNotConfiguredError`` (HTTP 503) when the provider's
    credentials are missing, so features fail with a clear configuration
    message instead of returning fabricated output.
    """
    return create_ai_provider(settings)


AIProviderDep = Annotated[AIProvider, Depends(get_ai_provider)]


# ---------------------------------------------------------------------------
# Phase 2.3 dependencies: embeddings, storage, document services
# ---------------------------------------------------------------------------


def get_embedding_provider(settings: SettingsDep) -> EmbeddingProvider:
    """Required embedding provider; raises 503 when embeddings are not configured."""
    return create_embedding_provider(settings)


EmbeddingProviderDep = Annotated[EmbeddingProvider, Depends(get_embedding_provider)]


def get_optional_embedding_provider(settings: SettingsDep) -> EmbeddingProvider | None:
    """Embedding provider for the assistant route, where ordinary chat must still
    work without embeddings configured. Document-grounded messages raise the
    normal 503 ``embeddings_not_configured`` error when this returns ``None``.
    """
    try:
        return create_embedding_provider(settings)
    except ConfigurationError:
        return None


OptionalEmbeddingProviderDep = Annotated[
    EmbeddingProvider | None, Depends(get_optional_embedding_provider)
]


def get_document_storage(settings: SettingsDep) -> DocumentStorage:
    return create_document_storage(settings)


DocumentStorageDep = Annotated[DocumentStorage, Depends(get_document_storage)]


def get_document_service(db: DbSession, settings: SettingsDep) -> DocumentService:
    return DocumentService(db, settings)


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]


def get_summary_service(db: DbSession, settings: SettingsDep) -> SummaryService:
    return SummaryService(db, settings)


SummaryServiceDep = Annotated[SummaryService, Depends(get_summary_service)]


def get_flashcard_service(db: DbSession, settings: SettingsDep) -> FlashcardService:
    return FlashcardService(db, settings)


FlashcardServiceDep = Annotated[FlashcardService, Depends(get_flashcard_service)]


def get_practice_service(db: DbSession, settings: SettingsDep) -> PracticeQuestionService:
    return PracticeQuestionService(db, settings)


PracticeServiceDep = Annotated[PracticeQuestionService, Depends(get_practice_service)]
