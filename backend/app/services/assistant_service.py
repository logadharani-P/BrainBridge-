"""AI assistant conversation and message business logic.

Every query is scoped through the authenticated student's profile, so one
student can never list, read, update, delete, or post into another student's
conversation. A conversation owned by someone else is reported as 404 rather
than 403 so its existence is not disclosed.

Message persistence is atomic: the user message and the assistant reply are
written in the same transaction, and only after the AI provider has returned a
usable response. If the provider fails (timeout, rate limit, outage, invalid
response, missing credentials) nothing is written, so a failed request can never
leave behind a misleading assistant message or an orphaned user message.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, NotFoundError
from app.models.assistant import DEFAULT_CONVERSATION_TITLE, Conversation, Message
from app.models.profile import Profile
from app.schemas.ai import AIMessage, AIRequest, AIResponse
from app.schemas.assistant import (
    ConversationCreate,
    ConversationDetailOut,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    MessageOut,
    SendMessageResponse,
)
from app.services.ai.base import AIProvider
from app.services.assistant_prompt import build_system_prompt
from app.services.documents.qa import answer_with_documents
from app.services.documents.service import DocumentService
from app.services.embeddings.base import EmbeddingProvider

# Context sent to the provider is bounded by both turn count and characters.
# The newest messages are kept; the system prompt and the current user message
# are always included.
MAX_HISTORY_MESSAGES = 20  # including the new user message
MAX_HISTORY_CHARS = 24_000  # including the new user message
CHAT_TEMPERATURE = 0.4
CHAT_MAX_OUTPUT_TOKENS = 2048
AUTO_TITLE_MAX_CHARS = 60


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _derive_title(content: str) -> str:
    """Build a short conversation title from the first user message."""
    collapsed = " ".join(content.split())
    if len(collapsed) <= AUTO_TITLE_MAX_CHARS:
        return collapsed
    return f"{collapsed[: AUTO_TITLE_MAX_CHARS - 1].rstrip()}…"


def _needs_auto_title(title: str | None) -> bool:
    return not title or not title.strip() or title == DEFAULT_CONVERSATION_TITLE


def select_recent_history(history: Sequence[Message], new_content: str) -> list[AIMessage]:
    """Return a bounded slice of recent turns plus the new user message.

    Walks backwards from the newest stored message so the most relevant context
    is kept. Stops at the first message that would exceed either limit (rather
    than skipping it, which could produce misleading gaps), then drops any
    leading assistant turn so the transcript starts with a user message.
    """
    if len(new_content) > MAX_HISTORY_CHARS:
        # Cannot happen through the API (message max is 4,000 chars), but keep
        # the invariant explicit for direct service callers.
        return [AIMessage(role="user", content=new_content[: MAX_HISTORY_CHARS - 1])]

    message_budget = MAX_HISTORY_MESSAGES - 1
    char_budget = MAX_HISTORY_CHARS - len(new_content)
    picked: list[Message] = []
    used_chars = 0

    for message in reversed(history):
        if len(picked) >= message_budget:
            break
        if not message.content.strip():
            continue
        if used_chars + len(message.content) > char_budget:
            break
        picked.append(message)
        used_chars += len(message.content)

    picked.reverse()
    while picked and picked[0].role != "user":
        picked.pop(0)

    turns = [AIMessage(role=message.role, content=message.content) for message in picked]
    turns.append(AIMessage(role="user", content=new_content))
    return turns


class AssistantService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Conversations
    # ------------------------------------------------------------------

    def list_conversations(self, profile: Profile) -> list[ConversationOut]:
        rows = self.db.execute(
            select(Conversation, func.count(Message.id))
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .where(Conversation.profile_id == profile.id)
            .group_by(Conversation.id)
            .order_by(
                Conversation.updated_at.desc(),
                Conversation.created_at.desc(),
                Conversation.id.desc(),
            )
        ).all()
        return [self._to_out(conversation, count) for conversation, count in rows]

    def create_conversation(
        self, profile: Profile, payload: ConversationCreate | None
    ) -> ConversationOut:
        payload = payload or ConversationCreate()
        language = payload.language or profile.preferred_language or "en"
        conversation = Conversation(
            profile_id=profile.id,
            title=payload.title or DEFAULT_CONVERSATION_TITLE,
            language=language,
        )
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        return self._to_out(conversation, 0)

    def get_conversation(self, profile: Profile, conversation_id: str) -> ConversationDetailOut:
        conversation = self._require_owned(profile, conversation_id, with_messages=True)
        messages = list(conversation.messages)
        base = self._to_out(conversation, len(messages))
        return ConversationDetailOut(
            **base.model_dump(),
            messages=[MessageOut.model_validate(message) for message in messages],
        )

    def update_conversation(
        self, profile: Profile, conversation_id: str, payload: ConversationUpdate
    ) -> ConversationOut:
        conversation = self._require_owned(profile, conversation_id)
        data = payload.model_dump(exclude_unset=True)
        if "title" in data:
            conversation.title = data["title"]
        if "language" in data:
            conversation.language = data["language"]
        conversation.updated_at = _now()
        self.db.commit()
        self.db.refresh(conversation)
        return self._to_out(conversation, self._message_count(conversation.id))

    def delete_conversation(self, profile: Profile, conversation_id: str) -> None:
        conversation = self._require_owned(profile, conversation_id)
        # Delete children explicitly so behaviour does not depend on the
        # database enforcing ON DELETE CASCADE (SQLite leaves FKs off by default).
        self.db.execute(delete(Message).where(Message.conversation_id == conversation.id))
        self.db.delete(conversation)
        self.db.commit()

    # ------------------------------------------------------------------
    # Messages
    # ------------------------------------------------------------------

    def send_message(
        self,
        profile: Profile,
        conversation_id: str,
        payload: MessageCreate,
        provider: AIProvider,
        *,
        embedding_provider: EmbeddingProvider | None = None,
        settings: Settings | None = None,
    ) -> SendMessageResponse:
        conversation = self._require_owned(profile, conversation_id, with_messages=True)
        history = list(conversation.messages)
        resolved_settings = settings or get_settings()

        selection_specified = payload.document_ids is not None
        if selection_specified:
            selected_ids = list(payload.document_ids or [])
        else:
            selected_ids = list(conversation.active_document_ids or [])

        # Ownership and readiness are checked before any AI/embedding call so a
        # foreign or unfinished document never causes provider usage or writes.
        documents = []
        if selected_ids:
            documents = DocumentService(self.db, resolved_settings).require_owned_ready_documents(
                profile.id, selected_ids
            )

        turns = select_recent_history(history, payload.content)

        if documents:
            grounded = answer_with_documents(
                db=self.db,
                profile=profile,
                documents=documents,
                conversation_messages=turns,
                query=payload.content,
                language=conversation.language,
                ai_provider=provider,
                embedding_provider=embedding_provider,
                settings=resolved_settings,
            )
            return self._persist_exchange(
                profile,
                conversation_id,
                payload.content,
                grounded.raw_response,
                assistant_text=grounded.text,
                citations=grounded.citations,
                sources=grounded.sources,
                active_document_ids=selected_ids,
                update_selection=True,
            )

        request = AIRequest(
            messages=turns,
            system_instruction=build_system_prompt(profile, conversation.language),
            temperature=CHAT_TEMPERATURE,
            max_output_tokens=CHAT_MAX_OUTPUT_TOKENS,
        )
        # Any provider failure raises an AIProvider* AppError from here. Nothing
        # has been written to the session yet, so the database stays unchanged.
        response = provider.generate(request)

        return self._persist_exchange(
            profile,
            conversation_id,
            payload.content,
            response,
            active_document_ids=selected_ids if selection_specified else None,
            update_selection=selection_specified,
        )

    def _persist_exchange(
        self,
        profile: Profile,
        conversation_id: str,
        user_content: str,
        response: AIResponse,
        *,
        assistant_text: str | None = None,
        citations: list[dict[str, Any]] | None = None,
        sources: list[dict[str, Any]] | None = None,
        active_document_ids: list[str] | None = None,
        update_selection: bool = False,
    ) -> SendMessageResponse:
        """Store the user message and assistant reply atomically.

        ``assistant_text`` overrides the provider's raw text when the reply was
        post-processed (for example verified citations stripped from a grounded
        document answer).
        """
        assistant_text = (
            response.text if assistant_text is None else assistant_text
        ).strip()
        usage = response.usage

        for attempt in range(2):
            conversation = self._require_owned(profile, conversation_id)
            last_position = (
                self.db.scalar(
                    select(func.max(Message.position)).where(
                        Message.conversation_id == conversation.id
                    )
                )
                or 0
            )
            now = _now()
            user_message = Message(
                conversation_id=conversation.id,
                role="user",
                content=user_content,
                position=last_position + 1,
            )
            assistant_message = Message(
                conversation_id=conversation.id,
                role="assistant",
                content=assistant_text,
                position=last_position + 2,
                provider=response.provider,
                model=response.model,
                prompt_tokens=usage.prompt_tokens if usage else None,
                completion_tokens=usage.completion_tokens if usage else None,
                total_tokens=usage.total_tokens if usage else None,
                citations=citations or None,
                sources=sources or None,
            )
            if update_selection:
                conversation.active_document_ids = list(active_document_ids or []) or None
            if _needs_auto_title(conversation.title):
                conversation.title = _derive_title(user_content)
            conversation.updated_at = now
            self.db.add_all([user_message, assistant_message])
            try:
                self.db.commit()
            except IntegrityError:
                # A concurrent request inserted messages at the same positions.
                # Re-read and try once more with fresh positions.
                self.db.rollback()
                if attempt == 1:
                    raise ConflictError(
                        "Another message was saved at the same time. Please send again."
                    ) from None
                continue

            self.db.refresh(user_message)
            self.db.refresh(assistant_message)
            self.db.refresh(conversation)
            message_count = self._message_count(conversation.id)
            return SendMessageResponse(
                conversation=self._to_out(conversation, message_count),
                user_message=MessageOut.model_validate(user_message),
                assistant_message=MessageOut.model_validate(assistant_message),
            )

        raise ConflictError("Could not save the message. Please try again.")  # pragma: no cover

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _require_owned(
        self, profile: Profile, conversation_id: str, *, with_messages: bool = False
    ) -> Conversation:
        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.profile_id == profile.id,
        )
        if with_messages:
            statement = statement.options(selectinload(Conversation.messages))
        conversation = self.db.scalar(statement)
        if conversation is None:
            # Same response whether the id does not exist or belongs to another
            # student: the caller learns nothing about other students' data.
            raise NotFoundError("Conversation not found.", code="conversation_not_found")
        return conversation

    def _message_count(self, conversation_id: str) -> int:
        count = self.db.scalar(
            select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
        )
        return int(count or 0)

    @staticmethod
    def _to_out(conversation: Conversation, message_count: int) -> ConversationOut:
        return ConversationOut(
            id=conversation.id,
            title=conversation.title,
            language=conversation.language,  # type: ignore[arg-type]
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            message_count=message_count,
            active_document_ids=list(conversation.active_document_ids or []),
        )
