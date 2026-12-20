"""AI assistant conversation and message tests.

The AI provider is always replaced with an in-memory fake via the
``get_ai_provider`` dependency, so no test calls Gemini or needs an API key.
Messages are persisted only after a successful provider response, which these
tests verify explicitly on every failure mode.
"""

from __future__ import annotations

from typing import Any, TypeVar

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_ai_provider
from app.core.errors import (
    AIInvalidResponseError,
    AIProviderAuthenticationError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)
from app.models.assistant import Conversation, Message
from app.schemas.ai import AIRequest, AIResponse, AIStructuredResponse, AIUsage
from app.services.ai.base import AIProvider
from app.services.assistant_service import (
    MAX_HISTORY_CHARS,
    MAX_HISTORY_MESSAGES,
    _derive_title,
    select_recent_history,
)

StructuredT = TypeVar("StructuredT", bound=BaseModel)


class FakeProvider(AIProvider):
    name = "fake"

    def __init__(self, text: str = "A clear, helpful explanation.", error: Exception | None = None):
        self.text = text
        self.error = error
        self.calls: list[AIRequest] = []

    @property
    def model(self) -> str:
        return "fake-model"

    def generate(self, request: AIRequest) -> AIResponse:
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        return AIResponse(
            text=self.text,
            provider="fake",
            model="fake-model",
            usage=AIUsage(prompt_tokens=11, completion_tokens=22, total_tokens=33),
            finish_reason="STOP",
        )

    def generate_structured(
        self, request: AIRequest, schema: type[StructuredT]
    ) -> AIStructuredResponse[StructuredT]:  # pragma: no cover - not used by chat
        raise NotImplementedError


def use_provider(client: TestClient, provider: FakeProvider) -> FakeProvider:
    client.app.dependency_overrides[get_ai_provider] = lambda: provider  # type: ignore[attr-defined]
    return provider


def create_conversation(client: TestClient, **payload: Any) -> dict[str, Any]:
    response = client.post("/api/v1/assistant/conversations", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def message_count_in_db(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as db:
        return int(db.scalar(select(func.count(Message.id))) or 0)


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


class TestAssistantAuth:
    @pytest.mark.parametrize(
        ("method", "path", "body"),
        [
            ("GET", "/api/v1/assistant/conversations", None),
            ("POST", "/api/v1/assistant/conversations", {}),
            ("GET", "/api/v1/assistant/conversations/some-id", None),
            ("PATCH", "/api/v1/assistant/conversations/some-id", {"title": "Renamed"}),
            ("DELETE", "/api/v1/assistant/conversations/some-id", None),
            (
                "POST",
                "/api/v1/assistant/conversations/some-id/messages",
                {"content": "Hello"},
            ),
        ],
    )
    def test_every_assistant_endpoint_requires_authentication(
        self, anonymous_client: TestClient, method: str, path: str, body: dict[str, Any] | None
    ) -> None:
        response = anonymous_client.request(method, path, json=body)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "not_authenticated"


# ---------------------------------------------------------------------------
# Conversation CRUD and validation
# ---------------------------------------------------------------------------


class TestConversationCrud:
    def test_create_with_defaults(self, client_a: TestClient) -> None:
        response = client_a.post("/api/v1/assistant/conversations")
        assert response.status_code == 201
        body = response.json()
        assert body["title"] == "New conversation"
        assert body["language"] == "en"
        assert body["message_count"] == 0
        assert body["id"]

    def test_create_with_explicit_title_and_language(self, client_a: TestClient) -> None:
        body = create_conversation(client_a, title="  Thermodynamics doubts  ", language="ta")
        assert body["title"] == "Thermodynamics doubts"
        assert body["language"] == "ta"

    def test_create_defaults_language_to_profile_preference(self, client_a: TestClient) -> None:
        updated = client_a.patch("/api/v1/profile", json={"preferred_language": "ta"})
        assert updated.status_code == 200
        body = create_conversation(client_a)
        assert body["language"] == "ta"

    @pytest.mark.parametrize(
        "payload",
        [
            {"title": "   "},
            {"title": "x" * 121},
            {"language": "fr"},
            {"unknown": "field"},
        ],
    )
    def test_create_rejects_invalid_payloads(
        self, client_a: TestClient, payload: dict[str, Any]
    ) -> None:
        response = client_a.post("/api/v1/assistant/conversations", json=payload)
        assert response.status_code == 422

    def test_list_is_empty_for_new_student(self, client_a: TestClient) -> None:
        response = client_a.get("/api/v1/assistant/conversations")
        assert response.status_code == 200
        assert response.json() == []

    def test_list_orders_most_recently_updated_first(self, client_a: TestClient) -> None:
        first = create_conversation(client_a, title="First")
        second = create_conversation(client_a, title="Second")

        # Touching the older conversation moves it to the top.
        patched = client_a.patch(
            f"/api/v1/assistant/conversations/{first['id']}", json={"title": "First (edited)"}
        )
        assert patched.status_code == 200

        listed = client_a.get("/api/v1/assistant/conversations").json()
        assert [item["id"] for item in listed] == [first["id"], second["id"]]
        assert listed[0]["title"] == "First (edited)"

    def test_get_detail_returns_empty_messages_for_new_conversation(
        self, client_a: TestClient
    ) -> None:
        created = create_conversation(client_a)
        response = client_a.get(f"/api/v1/assistant/conversations/{created['id']}")
        assert response.status_code == 200
        body = response.json()
        assert body["id"] == created["id"]
        assert body["messages"] == []
        assert body["message_count"] == 0

    def test_patch_title_and_language(self, client_a: TestClient) -> None:
        created = create_conversation(client_a)
        response = client_a.patch(
            f"/api/v1/assistant/conversations/{created['id']}",
            json={"title": "  Renewed title  ", "language": "ta"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["title"] == "Renewed title"
        assert body["language"] == "ta"

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"title": None},
            {"language": None},
            {"title": "   "},
            {"language": "hi"},
            {"unknown": "x"},
        ],
    )
    def test_patch_rejects_invalid_payloads(
        self, client_a: TestClient, payload: dict[str, Any]
    ) -> None:
        created = create_conversation(client_a)
        response = client_a.patch(
            f"/api/v1/assistant/conversations/{created['id']}", json=payload
        )
        assert response.status_code == 422

    def test_delete_removes_conversation_and_its_messages(
        self, client_a: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        use_provider(client_a, FakeProvider())
        created = create_conversation(client_a)
        sent = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "Explain entropy."},
        )
        assert sent.status_code == 200
        assert message_count_in_db(session_factory) == 2

        deleted = client_a.delete(f"/api/v1/assistant/conversations/{created['id']}")
        assert deleted.status_code == 204
        assert deleted.content == b""

        assert client_a.get("/api/v1/assistant/conversations").json() == []
        missing = client_a.get(f"/api/v1/assistant/conversations/{created['id']}")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "conversation_not_found"
        assert message_count_in_db(session_factory) == 0

        with session_factory() as db:
            assert db.scalar(select(func.count(Conversation.id))) == 0

    def test_operations_on_unknown_conversation_return_not_found(
        self, client_a: TestClient
    ) -> None:
        missing_id = "00000000-0000-0000-0000-000000000000"
        assert client_a.get(f"/api/v1/assistant/conversations/{missing_id}").status_code == 404
        assert (
            client_a.patch(
                f"/api/v1/assistant/conversations/{missing_id}", json={"title": "Nope"}
            ).status_code
            == 404
        )
        assert (
            client_a.delete(f"/api/v1/assistant/conversations/{missing_id}").status_code == 404
        )


# ---------------------------------------------------------------------------
# Cross-student ownership isolation
# ---------------------------------------------------------------------------


class TestConversationOwnership:
    def test_other_student_cannot_list_or_read_conversation(
        self, client_a: TestClient, client_b: TestClient
    ) -> None:
        use_provider(client_a, FakeProvider())
        use_provider(client_b, FakeProvider())
        created = create_conversation(client_a, title="Private doubts")
        sent = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "My private question"},
        )
        assert sent.status_code == 200

        # Student B sees an empty list and cannot fetch A's conversation.
        assert client_b.get("/api/v1/assistant/conversations").json() == []
        detail = client_b.get(f"/api/v1/assistant/conversations/{created['id']}")
        assert detail.status_code == 404
        assert detail.json()["error"]["code"] == "conversation_not_found"
        assert "private" not in detail.text.lower()

    def test_other_student_cannot_modify_or_delete_conversation(
        self, client_a: TestClient, client_b: TestClient
    ) -> None:
        created = create_conversation(client_a, title="Mine")

        rename = client_b.patch(
            f"/api/v1/assistant/conversations/{created['id']}", json={"title": "Hijacked"}
        )
        assert rename.status_code == 404
        assert rename.json()["error"]["code"] == "conversation_not_found"

        delete = client_b.delete(f"/api/v1/assistant/conversations/{created['id']}")
        assert delete.status_code == 404
        assert delete.json()["error"]["code"] == "conversation_not_found"

        still_there = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        assert still_there["title"] == "Mine"

    def test_other_student_cannot_post_messages_into_conversation(
        self, client_a: TestClient, client_b: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        provider_a = use_provider(client_a, FakeProvider())
        provider_b = use_provider(client_b, FakeProvider())
        created = create_conversation(client_a)

        response = client_b.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "Injected message"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "conversation_not_found"
        # B's provider is never called and nothing is persisted.
        assert provider_b.calls == []
        assert provider_a.calls == []
        assert message_count_in_db(session_factory) == 0

    def test_each_student_only_lists_their_own_conversations(
        self, client_a: TestClient, client_b: TestClient
    ) -> None:
        a_conv = create_conversation(client_a, title="A only")
        b_conv = create_conversation(client_b, title="B only")

        a_list = client_a.get("/api/v1/assistant/conversations").json()
        b_list = client_b.get("/api/v1/assistant/conversations").json()
        assert [item["id"] for item in a_list] == [a_conv["id"]]
        assert [item["id"] for item in b_list] == [b_conv["id"]]


# ---------------------------------------------------------------------------
# Sending messages, persistence, ordering, language, history
# ---------------------------------------------------------------------------


class TestSendMessage:
    def test_successful_exchange_persists_user_and_assistant_messages(
        self, client_a: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        provider = use_provider(client_a, FakeProvider(text="  Recursion calls itself.  "))
        created = create_conversation(client_a)

        response = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "  Explain recursion.  "},
        )
        assert response.status_code == 200
        body = response.json()

        assert body["conversation"]["message_count"] == 2
        # Auto-generated title from real user content.
        assert body["conversation"]["title"] == "Explain recursion."

        user_message = body["user_message"]
        assistant_message = body["assistant_message"]
        assert user_message["role"] == "user"
        assert user_message["content"] == "Explain recursion."
        assert user_message["position"] == 1
        assert user_message["provider"] is None
        assert user_message["model"] is None

        assert assistant_message["role"] == "assistant"
        assert assistant_message["content"] == "Recursion calls itself."
        assert assistant_message["position"] == 2
        assert assistant_message["provider"] == "fake"
        assert assistant_message["model"] == "fake-model"
        assert assistant_message["prompt_tokens"] == 11
        assert assistant_message["completion_tokens"] == 22
        assert assistant_message["total_tokens"] == 33

        # Provider received the user message, profile context and English rule.
        assert len(provider.calls) == 1
        ai_request = provider.calls[0]
        assert [(m.role, m.content) for m in ai_request.messages] == [
            ("user", "Explain recursion.")
        ]
        assert ai_request.system_instruction is not None
        assert "BrainBridge" in ai_request.system_instruction
        assert "English" in ai_request.system_instruction

        # Reloaded from the API and from the database.
        detail = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        assert [m["position"] for m in detail["messages"]] == [1, 2]
        assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
        assert detail["message_count"] == 2
        assert message_count_in_db(session_factory) == 2

    def test_explicit_title_is_not_overwritten_by_first_message(
        self, client_a: TestClient
    ) -> None:
        use_provider(client_a, FakeProvider())
        created = create_conversation(client_a, title="Algorithms revision")
        sent = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "What is dynamic programming?"},
        )
        assert sent.status_code == 200
        assert sent.json()["conversation"]["title"] == "Algorithms revision"

    def test_long_first_message_is_truncated_for_auto_title(
        self, client_a: TestClient
    ) -> None:
        use_provider(client_a, FakeProvider())
        created = create_conversation(client_a)
        long_question = "Please explain " + "very " * 30 + "long question"
        sent = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": long_question},
        )
        title = sent.json()["conversation"]["title"]
        assert len(title) <= 60
        assert title.endswith("…")

    def test_second_message_includes_prior_turns_in_order_and_bumps_count(
        self, client_a: TestClient
    ) -> None:
        provider = use_provider(client_a, FakeProvider(text="Assistant reply"))
        created = create_conversation(client_a, title="Follow up")
        url = f"/api/v1/assistant/conversations/{created['id']}/messages"

        first = client_a.post(url, json={"content": "What is Big-O?"})
        assert first.status_code == 200
        second = client_a.post(url, json={"content": "Give an example."})
        assert second.status_code == 200

        body = second.json()
        assert body["user_message"]["position"] == 3
        assert body["assistant_message"]["position"] == 4
        assert body["conversation"]["message_count"] == 4

        assert len(provider.calls) == 2
        history = provider.calls[1].messages
        assert [(m.role, m.content) for m in history] == [
            ("user", "What is Big-O?"),
            ("assistant", "Assistant reply"),
            ("user", "Give an example."),
        ]

        detail = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        assert [m["position"] for m in detail["messages"]] == [1, 2, 3, 4]
        assert [m["role"] for m in detail["messages"]] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]

    def test_history_is_limited_to_recent_messages(
        self, client_a: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        provider = use_provider(client_a, FakeProvider())
        created = create_conversation(client_a)
        profile_id = client_a.get("/api/v1/profile").json()["id"]

        # Seed 30 small turns directly so we can exercise the context cap.
        with session_factory() as db:
            for index in range(1, 31):
                db.add(
                    Message(
                        conversation_id=created["id"],
                        role="user" if index % 2 == 1 else "assistant",
                        content=f"turn {index}",
                        position=index,
                    )
                )
            db.commit()

        response = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "newest question"},
        )
        assert response.status_code == 200

        sent_history = provider.calls[0].messages
        # 19 stored turns are kept; the oldest of them (turn 12) is an assistant
        # turn and is dropped so the transcript starts with a student turn.
        assert len(sent_history) == MAX_HISTORY_MESSAGES - 1
        assert sent_history[0].role == "user"
        assert sent_history[-1].content == "newest question"
        assert sent_history[0].content == "turn 13"
        assert sent_history[-2].content == "turn 30"

        detail = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        # All 32 messages (30 seeded + new exchange) remain persisted.
        assert detail["message_count"] == 32
        assert [m["position"] for m in detail["messages"]] == list(range(1, 33))
        assert detail["id"] == created["id"]
        assert profile_id

    def test_tamil_conversation_instructs_tamil_response(self, client_a: TestClient) -> None:
        provider = use_provider(client_a, FakeProvider(text="விளக்கம்"))
        created = create_conversation(client_a, language="ta")
        response = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "வரிசைமுறை என்றால் என்ன?"},
        )
        assert response.status_code == 200
        assert response.json()["assistant_message"]["content"] == "விளக்கம்"
        instruction = provider.calls[0].system_instruction
        assert instruction is not None
        assert "Tamil" in instruction
        assert "வரிசைமுறை" in provider.calls[0].messages[-1].content

    def test_patch_language_changes_language_of_next_reply(
        self, client_a: TestClient
    ) -> None:
        provider = use_provider(client_a, FakeProvider())
        created = create_conversation(client_a)
        client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "Hello"},
        )
        assert provider.calls[0].system_instruction is not None
        assert "English" in provider.calls[0].system_instruction

        client_a.patch(
            f"/api/v1/assistant/conversations/{created['id']}", json={"language": "ta"}
        )
        client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "வணக்கம்"},
        )
        assert provider.calls[1].system_instruction is not None
        assert "Tamil" in provider.calls[1].system_instruction

    def test_profile_details_are_included_in_system_prompt(self, client_a: TestClient) -> None:
        provider = use_provider(client_a, FakeProvider())
        client_a.post(
            "/api/v1/profile/onboarding",
            json={
                "full_name": "Meera Raman",
                "academic_level": "undergraduate",
                "programme": "Computer Science and Engineering",
                "current_year": 2,
                "current_semester": 4,
                "preferred_language": "en",
                "learning_style": "visual",
                "interests": ["Programming", "Artificial Intelligence"],
            },
        )
        created = create_conversation(client_a)
        client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "Help me understand pointers."},
        )
        instruction = provider.calls[0].system_instruction or ""
        assert "Computer Science and Engineering" in instruction
        assert "undergraduate" in instruction
        assert "Current year: 2" in instruction
        assert "Programming" in instruction
        assert "Artificial Intelligence" in instruction
        assert "visual" in instruction.lower()

    @pytest.mark.parametrize(
        "payload",
        [
            {"content": ""},
            {"content": "   "},
            {"content": "x" * 4001},
            {"content": "Hello", "extra": "not allowed"},
            {},
        ],
    )
    def test_message_payload_is_validated(
        self, client_a: TestClient, payload: dict[str, Any]
    ) -> None:
        use_provider(client_a, FakeProvider())
        created = create_conversation(client_a)
        response = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages", json=payload
        )
        assert response.status_code == 422

    def test_missing_ai_configuration_returns_503_and_persists_nothing(
        self, client_a: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        # No provider override and no GEMINI_API_KEY in the test environment.
        created = create_conversation(client_a)
        response = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "Are you configured?"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "ai_not_configured"
        assert message_count_in_db(session_factory) == 0

        detail = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        assert detail["messages"] == []
        assert detail["message_count"] == 0
        # No spurious title change either.
        assert detail["title"] == "New conversation"


# ---------------------------------------------------------------------------
# Provider failures leave no misleading persisted state
# ---------------------------------------------------------------------------


class TestProviderFailures:
    @pytest.mark.parametrize(
        ("error", "expected_status", "expected_code"),
        [
            (AIProviderTimeoutError(), 504, "ai_timeout"),
            (AIProviderRateLimitError(), 429, "ai_rate_limited"),
            (AIProviderUnavailableError(), 502, "ai_unavailable"),
            (AIInvalidResponseError(), 502, "ai_invalid_response"),
            (AIProviderAuthenticationError(), 503, "ai_authentication_failed"),
        ],
    )
    def test_failed_ai_call_returns_safe_error_and_stores_nothing(
        self,
        client_a: TestClient,
        session_factory: sessionmaker[Session],
        error: Exception,
        expected_status: int,
        expected_code: str,
    ) -> None:
        provider = use_provider(client_a, FakeProvider(error=error))
        created = create_conversation(client_a)
        response = client_a.post(
            f"/api/v1/assistant/conversations/{created['id']}/messages",
            json={"content": "Will this fail?"},
        )

        assert response.status_code == expected_status
        assert response.json()["error"]["code"] == expected_code
        assert provider.calls  # the provider was actually attempted

        # Neither the user message nor a fabricated assistant message is saved.
        assert message_count_in_db(session_factory) == 0
        detail = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        assert detail["messages"] == []
        assert detail["message_count"] == 0
        assert detail["title"] == "New conversation"

    def test_retry_after_failure_succeeds_without_duplicate_messages(
        self, client_a: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        provider = use_provider(client_a, FakeProvider(error=AIProviderTimeoutError()))
        created = create_conversation(client_a)
        url = f"/api/v1/assistant/conversations/{created['id']}/messages"

        failed = client_a.post(url, json={"content": "Explain the chain rule."})
        assert failed.status_code == 504
        assert message_count_in_db(session_factory) == 0

        provider.error = None
        retried = client_a.post(url, json={"content": "Explain the chain rule."})
        assert retried.status_code == 200
        body = retried.json()
        assert body["conversation"]["message_count"] == 2
        assert body["user_message"]["position"] == 1
        assert body["assistant_message"]["position"] == 2
        assert message_count_in_db(session_factory) == 2

        # The retry request did not include the failed attempt as history.
        assert len(provider.calls) == 2
        assert [(m.role, m.content) for m in provider.calls[1].messages] == [
            ("user", "Explain the chain rule.")
        ]

    def test_failed_second_exchange_keeps_first_exchange_intact(
        self, client_a: TestClient, session_factory: sessionmaker[Session]
    ) -> None:
        provider = use_provider(client_a, FakeProvider(text="First answer"))
        created = create_conversation(client_a)
        url = f"/api/v1/assistant/conversations/{created['id']}/messages"
        assert client_a.post(url, json={"content": "First question"}).status_code == 200

        provider.error = AIProviderRateLimitError()
        failed = client_a.post(url, json={"content": "Second question"})
        assert failed.status_code == 429
        assert failed.json()["error"]["code"] == "ai_rate_limited"

        detail = client_a.get(f"/api/v1/assistant/conversations/{created['id']}").json()
        assert [m["content"] for m in detail["messages"]] == [
            "First question",
            "First answer",
        ]
        assert detail["message_count"] == 2
        assert message_count_in_db(session_factory) == 2


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


class TestAssistantRateLimit:
    def test_message_sends_are_rate_limited_per_student(
        self, client_a: TestClient, client_b: TestClient
    ) -> None:
        use_provider(client_a, FakeProvider(text="ok"))
        use_provider(client_b, FakeProvider(text="ok"))

        created_a = create_conversation(client_a)
        url_a = f"/api/v1/assistant/conversations/{created_a['id']}/messages"
        for index in range(20):
            response = client_a.post(url_a, json={"content": f"Question {index}"})
            assert response.status_code == 200, (index, response.text)

        blocked = client_a.post(url_a, json={"content": "One too many"})
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "rate_limited"

        # Another student is not affected by A's limit.
        created_b = create_conversation(client_b)
        allowed_b = client_b.post(
            f"/api/v1/assistant/conversations/{created_b['id']}/messages",
            json={"content": "Hello from B"},
        )
        assert allowed_b.status_code == 200


# ---------------------------------------------------------------------------
# Service helpers
# ---------------------------------------------------------------------------


class TestHistorySelection:
    @staticmethod
    def _msg(role: str, content: str, position: int) -> Message:
        return Message(
            id=f"m-{position}",
            conversation_id="c-1",
            role=role,
            content=content,
            position=position,
        )

    def test_keeps_all_turns_when_within_limits(self) -> None:
        history = [
            self._msg("user", "First question", 1),
            self._msg("assistant", "First answer", 2),
        ]
        turns = select_recent_history(history, "Second question")
        assert [(t.role, t.content) for t in turns] == [
            ("user", "First question"),
            ("assistant", "First answer"),
            ("user", "Second question"),
        ]

    def test_never_starts_with_an_assistant_turn(self) -> None:
        # 8 stored turns of 3,000 chars each; a 10-char message leaves a 23,990
        # char budget, so 7 turns (21,000 chars) fit and the oldest of those is
        # an assistant turn (positions: 1 user, 2 assistant, ...). It must be
        # dropped so the transcript begins with the student's question.
        history = [
            self._msg(
                "user" if position % 2 == 1 else "assistant",
                f"turn {position} " + "x" * (3000 - len(f"turn {position} ")),
                position,
            )
            for position in range(1, 9)
        ]
        turns = select_recent_history(history, "newest question")
        assert turns[0].role == "user"
        assert turns[0].content.startswith("turn 3 ")
        assert turns[-1].content == "newest question"
        assert len(turns) == 7
        assert all("turn 1 " not in turn.content for turn in turns)

    def test_respects_character_budget(self) -> None:
        history = [
            self._msg("user", "a" * 4000, 1),
            self._msg("assistant", "b" * 4000, 2),
            self._msg("user", "c" * 4000, 3),
            self._msg("assistant", "d" * 4000, 4),
        ]
        turns = select_recent_history(history, "e" * 4000)
        total_chars = sum(len(turn.content) for turn in turns)
        assert total_chars <= MAX_HISTORY_CHARS
        assert turns[-1].content == "e" * 4000
        # 4000 + 4*4000 = 20000 fits; a fifth stored turn would exceed 24000.
        assert len(turns) == 5
        assert len(turns) <= MAX_HISTORY_MESSAGES

    def test_stops_at_first_message_that_exceeds_budget(self) -> None:
        history = [
            self._msg("user", "tiny", 1),
            self._msg("assistant", "z" * 20_000, 2),
            self._msg("user", "newest", 3),
        ]
        # Budget is 14,000 chars: "newest" fits, the 20,000-char turn does not,
        # and selection stops rather than skipping to the older "tiny" turn.
        turns = select_recent_history(history, "q" * 10_000)
        assert [t.content for t in turns] == ["newest", "q" * 10_000]

    def test_derive_title_collapses_whitespace_and_truncates(self) -> None:
        assert _derive_title("  How   does  TCP   work? ") == "How does TCP work?"
        long = "a" * 100
        title = _derive_title(long)
        assert len(title) == 60
        assert title.endswith("…")
