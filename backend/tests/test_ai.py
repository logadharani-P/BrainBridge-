"""Tests for the AI provider layer.

No test in this file requires a real Gemini API key or performs network I/O.
The official SDK client is replaced with an in-memory fake at the provider
boundary; everything above that boundary (request validation, config mapping,
response parsing, error translation, factory and HTTP status endpoint) runs for
real.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from app.core.config import Settings, get_settings
from app.core.errors import (
    AIInvalidResponseError,
    AIProviderAuthenticationError,
    AIProviderNotConfiguredError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    ConfigurationError,
)
from app.schemas.ai import AIRequest
from app.services.ai import (
    GeminiProvider,
    create_ai_provider,
    describe_ai_configuration,
)
from app.services.ai.base import AIProvider

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


def settings_with(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "ai_provider": "gemini",
        "gemini_api_key": "",
        "gemini_model": "gemini-3.5-flash-lite",
        "ai_timeout_seconds": 30.0,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def usage_metadata(prompt: int = 12, completion: int = 34, total: int = 46) -> Any:
    return SimpleNamespace(
        prompt_token_count=prompt,
        candidates_token_count=completion,
        total_token_count=total,
    )


def fake_response(
    text: Any = "A clear answer.",
    *,
    usage: Any = "default",
    finish_reason: Any = types.FinishReason.STOP,
) -> Any:
    if usage == "default":
        usage = usage_metadata()
    return SimpleNamespace(
        text=text,
        usage_metadata=usage,
        candidates=[SimpleNamespace(finish_reason=finish_reason)],
    )


@dataclass
class RecordingModels:
    response: Any = None
    error: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.response


@dataclass
class FakeClient:
    models: RecordingModels


def build_provider(
    response: Any = None, error: Exception | None = None
) -> tuple[GeminiProvider, RecordingModels]:
    models = RecordingModels(response=response, error=error)
    provider = GeminiProvider(
        api_key="unit-test-key",
        model="gemini-2.5-flash",
        timeout_seconds=12.0,
        client=FakeClient(models=models),  # type: ignore[arg-type]
    )
    return provider, models


def simple_request(**overrides: Any) -> AIRequest:
    payload: dict[str, Any] = {
        "messages": [{"role": "user", "content": "Explain recursion simply."}],
        "system_instruction": "You are a patient engineering tutor.",
        "temperature": 0.3,
        "max_output_tokens": 512,
    }
    payload.update(overrides)
    return AIRequest(**payload)


class TopicSummary(BaseModel):
    """Example structured schema used to exercise structured generation."""

    title: str = Field(min_length=1)
    key_points: list[str] = Field(min_length=1)


# ---------------------------------------------------------------------------
# Request schema validation
# ---------------------------------------------------------------------------


class TestAIRequestSchema:
    def test_accepts_valid_request_and_strips_content(self) -> None:
        request = AIRequest(
            messages=[{"role": "user", "content": "  What is an eigenvector?  "}],
            system_instruction="  Be concise.  ",
        )
        assert request.messages[0].content == "What is an eigenvector?"
        assert request.system_instruction == "Be concise."

    def test_requires_at_least_one_message(self) -> None:
        with pytest.raises(ValidationError):
            AIRequest(messages=[])

    def test_last_message_must_be_from_user(self) -> None:
        with pytest.raises(ValidationError):
            AIRequest(
                messages=[
                    {"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": "Hi, how can I help?"},
                ]
            )

    def test_allows_multi_turn_history_ending_with_user(self) -> None:
        request = AIRequest(
            messages=[
                {"role": "user", "content": "What is Big-O?"},
                {"role": "assistant", "content": "It describes growth rates."},
                {"role": "user", "content": "Give an example."},
            ]
        )
        assert [message.role for message in request.messages] == ["user", "assistant", "user"]

    def test_rejects_blank_message_content(self) -> None:
        with pytest.raises(ValidationError):
            AIRequest(messages=[{"role": "user", "content": "   "}])

    def test_rejects_unknown_fields(self) -> None:
        with pytest.raises(ValidationError):
            AIRequest.model_validate(
                {"messages": [{"role": "user", "content": "Hi"}], "api_key": "nope"}
            )

    @pytest.mark.parametrize(
        "overrides",
        [
            {"temperature": -0.1},
            {"temperature": 2.1},
            {"max_output_tokens": 0},
            {"max_output_tokens": 100_000},
        ],
    )
    def test_rejects_out_of_range_generation_controls(self, overrides: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            simple_request(**overrides)

    def test_blank_system_instruction_becomes_none(self) -> None:
        request = AIRequest(
            messages=[{"role": "user", "content": "Hi"}], system_instruction="   "
        )
        assert request.system_instruction is None


# ---------------------------------------------------------------------------
# GeminiProvider — text generation
# ---------------------------------------------------------------------------


class TestGeminiGenerate:
    def test_returns_normalised_response_and_usage(self) -> None:
        provider, _ = build_provider(fake_response("Recursion is a function calling itself."))

        result = provider.generate(simple_request())

        assert result.text == "Recursion is a function calling itself."
        assert result.provider == "gemini"
        assert result.model == "gemini-2.5-flash"
        assert result.usage is not None
        assert result.usage.prompt_tokens == 12
        assert result.usage.completion_tokens == 34
        assert result.usage.total_tokens == 46
        assert result.finish_reason == "STOP"

    def test_translates_request_and_config_to_sdk_call(self) -> None:
        provider, models = build_provider(fake_response())
        request = AIRequest(
            messages=[
                {"role": "user", "content": "What is a pointer?"},
                {"role": "assistant", "content": "It stores a memory address."},
                {"role": "user", "content": "Give a C example."},
            ],
            system_instruction="You are a C programming tutor.",
            temperature=0.2,
            max_output_tokens=300,
        )

        provider.generate(request)

        assert len(models.calls) == 1
        call = models.calls[0]
        assert call["model"] == "gemini-2.5-flash"
        assert [content.role for content in call["contents"]] == ["user", "model", "user"]
        assert call["contents"][0].parts[0].text == "What is a pointer?"
        assert call["contents"][1].parts[0].text == "It stores a memory address."
        config = call["config"]
        assert isinstance(config, types.GenerateContentConfig)
        assert config.system_instruction == "You are a C programming tutor."
        assert config.temperature == 0.2
        assert config.max_output_tokens == 300
        assert config.response_mime_type is None

    def test_handles_missing_usage_and_finish_reason(self) -> None:
        response = SimpleNamespace(text="Answer", usage_metadata=None, candidates=[])
        provider, _ = build_provider(response)

        result = provider.generate(simple_request())

        assert result.text == "Answer"
        assert result.usage is None
        assert result.finish_reason is None

    def test_empty_text_is_reported_as_invalid_response(self) -> None:
        provider, _ = build_provider(fake_response("   "))
        with pytest.raises(AIInvalidResponseError):
            provider.generate(simple_request())

    def test_sdk_value_error_when_blocked_is_reported_as_invalid_response(self) -> None:
        class BlockedResponse:
            text = property(lambda self: (_ for _ in ()).throw(ValueError("no parts")))
            usage_metadata = None
            candidates = [SimpleNamespace(finish_reason=types.FinishReason.SAFETY)]

        provider, _ = build_provider(BlockedResponse())
        with pytest.raises(AIInvalidResponseError):
            provider.generate(simple_request())


# ---------------------------------------------------------------------------
# GeminiProvider — structured generation
# ---------------------------------------------------------------------------


class TestGeminiStructured:
    def test_requests_json_mode_and_returns_validated_model(self) -> None:
        payload = '{"title": "Recursion", "key_points": ["Base case", "Recursive step"]}'
        provider, models = build_provider(fake_response(payload))

        result = provider.generate_structured(simple_request(), TopicSummary)

        assert isinstance(result.data, TopicSummary)
        assert result.data.title == "Recursion"
        assert result.data.key_points == ["Base case", "Recursive step"]
        assert result.response.model == "gemini-2.5-flash"
        assert result.response.provider == "gemini"

        call = models.calls[0]
        config = call["config"]
        assert config.response_mime_type == "application/json"
        assert config.response_schema == {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "key_points": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "key_points"],
        }
        assert "valid JSON" in config.system_instruction
        assert config.system_instruction.startswith("You are a patient engineering tutor.")

    def test_adds_json_rule_when_no_system_instruction_was_given(self) -> None:
        payload = '{"title": "T", "key_points": ["A"]}'
        provider, models = build_provider(fake_response(payload))

        provider.generate_structured(
            AIRequest(messages=[{"role": "user", "content": "Summarise."}]), TopicSummary
        )

        config = models.calls[0]["config"]
        assert "valid JSON" in config.system_instruction

    def test_strips_markdown_code_fences_before_parsing(self) -> None:
        payload = '```json\n{"title": "Recursion", "key_points": ["Base case"]}\n```'
        provider, _ = build_provider(fake_response(payload))

        result = provider.generate_structured(simple_request(), TopicSummary)

        assert result.data.key_points == ["Base case"]

    def test_malformed_json_is_reported_as_invalid_response(self) -> None:
        provider, _ = build_provider(fake_response("{not valid json"))
        with pytest.raises(AIInvalidResponseError):
            provider.generate_structured(simple_request(), TopicSummary)

    def test_schema_mismatch_is_reported_as_invalid_response(self) -> None:
        provider, _ = build_provider(fake_response('{"title": "Only a title"}'))
        with pytest.raises(AIInvalidResponseError):
            provider.generate_structured(simple_request(), TopicSummary)

    def test_wrong_types_are_rejected_not_coerced_silently(self) -> None:
        provider, _ = build_provider(
            fake_response('{"title": "Recursion", "key_points": "not a list"}')
        )
        with pytest.raises(AIInvalidResponseError):
            provider.generate_structured(simple_request(), TopicSummary)

    def test_wire_schema_strips_provider_incompatible_constraints(self) -> None:
        from app.schemas.assessment import AIQuestionBatch
        from app.schemas.study import PracticeQuestionBatch
        from app.services.ai.gemini_provider import gemini_response_schema

        practice = gemini_response_schema(PracticeQuestionBatch)
        question = practice["properties"]["questions"]["items"]
        assert practice["required"] == ["questions"]
        assert question["properties"]["question_type"]["enum"] == [
            "mcq",
            "short_answer",
            "conceptual",
            "revision",
        ]
        # Nullable fields use Gemini's nullable flag instead of anyOf/null branches.
        assert question["properties"]["options"]["type"] == "array"
        assert question["properties"]["options"]["nullable"] is True
        assert question["properties"]["page_number"] == {
            "type": "integer",
            "nullable": True,
        }

        assessment = gemini_response_schema(AIQuestionBatch)
        item = assessment["properties"]["questions"]["items"]
        correct = item["properties"]["correct_answer"]
        assert "any_of" in correct
        assert {branch["type"] for branch in correct["any_of"]} == {"string", "array"}

        for schema in (practice, assessment):
            rendered = repr(schema)
            assert "additionalProperties" not in rendered
            assert "additional_properties" not in rendered
            assert "maxItems" not in rendered
            assert "minLength" not in rendered
            assert "minimum" not in rendered
            assert "$ref" not in rendered

    def test_wire_schema_is_passed_instead_of_raw_pydantic_model(self) -> None:
        from app.schemas.assessment import ShortAnswerEvaluation

        payload = '{"verdict": "correct", "confidence": "high", "feedback": "Good."}'
        provider, models = build_provider(fake_response(payload))
        result = provider.generate_structured(simple_request(), ShortAnswerEvaluation)
        assert result.data.verdict == "correct"
        schema = models.calls[0]["config"].response_schema
        assert isinstance(schema, dict)
        assert schema["properties"]["verdict"]["enum"] == [
            "correct",
            "incorrect",
            "uncertain",
        ]


# ---------------------------------------------------------------------------
# Error translation
# ---------------------------------------------------------------------------


class TestGeminiErrorTranslation:
    @pytest.mark.parametrize(
        ("code", "expected", "expected_status"),
        [
            (429, AIProviderRateLimitError, 429),
            (503, AIProviderUnavailableError, 502),
            (500, AIProviderUnavailableError, 502),
            (404, AIProviderUnavailableError, 502),
            (400, AIProviderUnavailableError, 502),
            (401, AIProviderAuthenticationError, 503),
            (403, AIProviderAuthenticationError, 503),
            (408, AIProviderTimeoutError, 504),
            (504, AIProviderTimeoutError, 504),
        ],
    )
    def test_api_errors_map_to_safe_provider_errors(
        self, code: int, expected: type[Exception], expected_status: int
    ) -> None:
        api_error = genai_errors.APIError(
            code,
            {"error": {"message": "internal detail that must not reach the client"}},
        )
        provider, _ = build_provider(error=api_error)

        with pytest.raises(expected) as exc_info:
            provider.generate(simple_request())

        assert exc_info.value.status_code == expected_status
        assert "internal detail" not in str(exc_info.value)

    def test_timeout_exception_maps_to_timeout_error(self) -> None:
        provider, _ = build_provider(error=httpx.ReadTimeout("timed out"))
        with pytest.raises(AIProviderTimeoutError):
            provider.generate(simple_request())

    def test_connection_error_maps_to_unavailable(self) -> None:
        provider, _ = build_provider(error=httpx.ConnectError("connection refused"))
        with pytest.raises(AIProviderUnavailableError):
            provider.generate(simple_request())

    def test_unexpected_exception_maps_to_unavailable_without_leaking_details(self) -> None:
        provider, _ = build_provider(error=RuntimeError("secret stack detail"))
        with pytest.raises(AIProviderUnavailableError) as exc_info:
            provider.generate(simple_request())
        assert "secret stack detail" not in str(exc_info.value)

    def test_errors_apply_to_structured_generation_too(self) -> None:
        provider, _ = build_provider(error=httpx.ReadTimeout("timed out"))
        with pytest.raises(AIProviderTimeoutError):
            provider.generate_structured(simple_request(), TopicSummary)


# ---------------------------------------------------------------------------
# Configuration and factory
# ---------------------------------------------------------------------------


class TestProviderFactory:
    def test_missing_api_key_raises_clear_configuration_error(self) -> None:
        with pytest.raises(AIProviderNotConfiguredError) as exc_info:
            create_ai_provider(settings_with(gemini_api_key=""))

        error = exc_info.value
        assert isinstance(error, ConfigurationError)
        assert error.status_code == 503
        assert error.code == "ai_not_configured"
        assert "GEMINI_API_KEY" in error.message

    def test_whitespace_api_key_counts_as_missing(self) -> None:
        with pytest.raises(AIProviderNotConfiguredError):
            create_ai_provider(settings_with(gemini_api_key="   "))

    def test_unsupported_provider_raises_configuration_error(self) -> None:
        with pytest.raises(ConfigurationError) as exc_info:
            create_ai_provider(settings_with(ai_provider="unknown", gemini_api_key="key"))
        assert "Unsupported AI_PROVIDER" in exc_info.value.message

    def test_configured_settings_create_gemini_provider(self) -> None:
        provider = create_ai_provider(
            settings_with(gemini_api_key="real-looking-key", gemini_model="gemini-2.5-flash")
        )
        assert isinstance(provider, AIProvider)
        assert isinstance(provider, GeminiProvider)
        assert provider.name == "gemini"
        assert provider.model == "gemini-2.5-flash"

    def test_provider_construction_requires_api_key(self) -> None:
        with pytest.raises(AIProviderNotConfiguredError):
            GeminiProvider(api_key="", model="gemini-2.5-flash")

    def test_provider_construction_requires_model(self) -> None:
        with pytest.raises(AIProviderNotConfiguredError):
            GeminiProvider(api_key="key", model="  ")

    def test_describe_configuration_never_includes_the_key(self) -> None:
        status = describe_ai_configuration(
            settings_with(gemini_api_key="super-secret-test-key")
        )
        dumped = status.model_dump_json()
        assert status.configured is True
        assert status.provider == "gemini"
        assert "super-secret-test-key" not in dumped
        assert "api_key" not in dumped

    def test_ai_configured_is_false_without_key(self) -> None:
        assert settings_with().ai_is_configured is False
        assert settings_with(gemini_api_key="key").ai_is_configured is True

    def test_provider_name_is_normalised(self) -> None:
        assert settings_with(ai_provider="  Gemini ").ai_provider == "gemini"

    @pytest.mark.parametrize("timeout", [0, 4, 121, 1000])
    def test_timeout_bounds_are_validated(self, timeout: float) -> None:
        with pytest.raises(ValidationError):
            settings_with(ai_timeout_seconds=timeout)


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------


class TestAIStatusEndpoint:
    def test_status_requires_authentication(self, anonymous_client: TestClient) -> None:
        response = anonymous_client.get("/api/v1/ai/status")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "not_authenticated"

    def test_status_reports_unconfigured_honestly(
        self, client_a: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client_a.app.dependency_overrides[get_settings] = lambda: settings_with()  # type: ignore[attr-defined]
        response = client_a.get("/api/v1/ai/status")
        assert response.status_code == 200
        assert response.json() == {
            "provider": "gemini",
            "model": "gemini-3.5-flash-lite",
            "configured": False,
            "timeout_seconds": 30.0,
        }

    def test_status_reports_configured_without_exposing_key(
        self, client_a: TestClient
    ) -> None:
        client_a.app.dependency_overrides[get_settings] = (  # type: ignore[attr-defined]
            lambda: settings_with(gemini_api_key="super-secret-test-key")
        )
        response = client_a.get("/api/v1/ai/status")
        assert response.status_code == 200
        body = response.json()
        assert body["configured"] is True
        assert "super-secret-test-key" not in response.text
        assert "api_key" not in body

    def test_health_endpoint_includes_ai_configured(
        self, anonymous_client: TestClient
    ) -> None:
        body = anonymous_client.get("/health").json()
        assert "ai_configured" in body
        assert isinstance(body["ai_configured"], bool)
