"""AI assistant conversation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import (
    AIProviderDep,
    CurrentProfile,
    CurrentUser,
    OptionalEmbeddingProviderDep,
    SettingsDep,
    get_assistant_service,
)
from app.core.config import get_settings
from app.core.rate_limit import limiter, rate_limit
from app.schemas.assistant import (
    ConversationCreate,
    ConversationDetailOut,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    SendMessageResponse,
)
from app.services.assistant_service import AssistantService

router = APIRouter(prefix="/assistant", tags=["assistant"])

# Per-student limit on AI-backed message sends. Kept in-process alongside the
# general limiter; see docs/ARCHITECTURE.md for the single-instance caveat.
MESSAGE_RATE_LIMIT = 20
MESSAGE_RATE_WINDOW_SECONDS = 60


def _enforce_message_rate_limit(user: CurrentUser) -> None:
    if not get_settings().rate_limit_enabled:
        return
    limiter.check(
        f"assistant-message:{user.id}",
        limit=MESSAGE_RATE_LIMIT,
        window_seconds=MESSAGE_RATE_WINDOW_SECONDS,
    )


@router.get(
    "/conversations",
    response_model=list[ConversationOut],
    summary="List the student's conversations",
)
def list_conversations(
    profile: CurrentProfile,
    service: AssistantService = Depends(get_assistant_service),
) -> list[ConversationOut]:
    return service.list_conversations(profile)


@router.post(
    "/conversations",
    response_model=ConversationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Start a new conversation",
    dependencies=[
        Depends(rate_limit(limit=30, window_seconds=60, scope="assistant-conversation-create"))
    ],
)
def create_conversation(
    profile: CurrentProfile,
    payload: ConversationCreate | None = None,
    service: AssistantService = Depends(get_assistant_service),
) -> ConversationOut:
    return service.create_conversation(profile, payload)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailOut,
    summary="Read one conversation with its messages",
)
def get_conversation(
    conversation_id: str,
    profile: CurrentProfile,
    service: AssistantService = Depends(get_assistant_service),
) -> ConversationDetailOut:
    return service.get_conversation(profile, conversation_id)


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationOut,
    summary="Rename a conversation or change its response language",
    dependencies=[
        Depends(rate_limit(limit=60, window_seconds=60, scope="assistant-conversation-update"))
    ],
)
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    profile: CurrentProfile,
    service: AssistantService = Depends(get_assistant_service),
) -> ConversationOut:
    return service.update_conversation(profile, conversation_id, payload)


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a conversation and its messages",
    dependencies=[
        Depends(rate_limit(limit=60, window_seconds=60, scope="assistant-conversation-delete"))
    ],
)
def delete_conversation(
    conversation_id: str,
    profile: CurrentProfile,
    service: AssistantService = Depends(get_assistant_service),
) -> Response:
    service.delete_conversation(profile, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=SendMessageResponse,
    summary="Send a message and receive an AI reply",
    dependencies=[Depends(_enforce_message_rate_limit)],
)
def send_message(
    conversation_id: str,
    payload: MessageCreate,
    profile: CurrentProfile,
    provider: AIProviderDep,
    embedding_provider: OptionalEmbeddingProviderDep,
    settings: SettingsDep,
    service: AssistantService = Depends(get_assistant_service),
) -> SendMessageResponse:
    """Generate a reply with the configured AI provider and persist the exchange.

    When the message (or the conversation) has selected ready documents, the
    reply is grounded in retrieved excerpts with verified citations. If the
    provider or embedding call fails, the request returns a safe error
    (503/502/504/429) and neither message is stored, so the conversation is
    never left with a misleading assistant turn.
    """
    return service.send_message(
        profile,
        conversation_id,
        payload,
        provider,
        embedding_provider=embedding_provider,
        settings=settings,
    )
