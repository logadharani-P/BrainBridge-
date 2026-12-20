"""Embedding provider tests.

The official ``google-genai`` client is replaced with an in-memory fake at the
SDK boundary; no test uses a real GEMINI_API_KEY or performs network I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from google.genai import errors as genai_errors
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import (
    AIInvalidResponseError,
    AIProviderAuthenticationError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    ConfigurationError,
    EmbeddingProviderNotConfiguredError,
)
from app.services.embeddings import (
    EmbeddingProvider,
    GeminiEmbeddingProvider,
    create_embedding_provider,
)
from tests.document_helpers import make_settings


@dataclass
class RecordingEmbedModels:
    responses: list[Any] = field(default_factory=list)
    error: Exception | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def embed_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("unexpected extra embed_content call")
        return self.responses.pop(0)


@dataclass
class FakeGenaiClient:
    models: RecordingEmbedModels


def embed_response(*vectors: Any) -> Any:
    return SimpleNamespace(embeddings=[SimpleNamespace(values=list(vector)) for vector in vectors])


def build_provider(
    *,
    dimension: int = 8,
    batch_size: int = 16,
    responses: list[Any] | None = None,
    error: Exception | None = None,
) -> tuple[GeminiEmbeddingProvider, RecordingEmbedModels]:
    models = RecordingEmbedModels(responses=list(responses or []), error=error)
    provider = GeminiEmbeddingProvider(
        api_key="test-key",
        model="gemini-embedding-001",
        dimension=dimension,
        timeout_seconds=10.0,
        batch_size=batch_size,
        client=FakeGenaiClient(models=models),  # type: ignore[arg-type]
    )
    return provider, models


class TestGeminiEmbeddingProvider:
    def test_embed_text_calls_sdk_with_model_dimension_and_task_type(self) -> None:
        provider, models = build_provider(responses=[embed_response([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8])])
        vector = provider.embed_text("photosynthesis converts light energy", task_type="RETRIEVAL_QUERY")
        assert vector == [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
        call = models.calls[0]
        assert call["model"] == "gemini-embedding-001"
        assert call["contents"] == ["photosynthesis converts light energy"]
        config = call["config"]
        assert config.output_dimensionality == 8
        assert config.task_type == "RETRIEVAL_QUERY"

    def test_default_task_type_is_retrieval_document(self) -> None:
        provider, models = build_provider(responses=[embed_response([0.0] * 8)])
        provider.embed_text("document chunk")
        assert models.calls[0]["config"].task_type == "RETRIEVAL_DOCUMENT"
        assert models.calls[0]["config"].output_dimensionality == 8

    def test_embed_batch_chunks_requests_and_preserves_order(self) -> None:
        provider, models = build_provider(
            dimension=4,
            batch_size=2,
            responses=[
                embed_response([1, 0, 0, 0], [0, 1, 0, 0]),
                embed_response([0, 0, 1, 0], [0, 0, 0, 1]),
                embed_response([1, 1, 0, 0]),
            ],
        )
        texts = ["one", "two", "three", "four", "five"]
        vectors = provider.embed_batch(texts, task_type="RETRIEVAL_DOCUMENT")
        assert len(vectors) == 5
        assert vectors[0] == [1.0, 0.0, 0.0, 0.0]
        assert vectors[1] == [0.0, 1.0, 0.0, 0.0]
        assert vectors[2] == [0.0, 0.0, 1.0, 0.0]
        assert vectors[3] == [0.0, 0.0, 0.0, 1.0]
        assert vectors[4] == [1.0, 1.0, 0.0, 0.0]
        assert [call["contents"] for call in models.calls] == [
            ["one", "two"],
            ["three", "four"],
            ["five"],
        ]

    def test_empty_batch_makes_no_call(self) -> None:
        provider, models = build_provider()
        assert provider.embed_batch([]) == []
        assert models.calls == []

    @pytest.mark.parametrize("texts", [[""], ["   "], ["ok", "\n\t"]])
    def test_blank_text_is_rejected_before_calling_sdk(self, texts: list[str]) -> None:
        provider, models = build_provider()
        with pytest.raises(ValueError):
            provider.embed_batch(texts)
        assert models.calls == []

    def test_wrong_vector_count_is_rejected(self) -> None:
        provider, _ = build_provider(dimension=4, responses=[embed_response([1, 0, 0, 0])])
        with pytest.raises(AIInvalidResponseError):
            provider.embed_batch(["one", "two"])

    def test_missing_embeddings_attribute_is_rejected(self) -> None:
        provider, _ = build_provider(dimension=4, responses=[SimpleNamespace(data=[])])
        with pytest.raises(AIInvalidResponseError):
            provider.embed_text("hello")

    @pytest.mark.parametrize(
        "vector",
        [
            [1.0, 0.0],  # wrong dimension
            [1.0, 0.0, 0.0, 0.0, 0.0],
            [1.0, "0.5", 0.0, 0.0],
            [1.0, None, 0.0, 0.0],
            [1.0, True, 0.0, 0.0],
        ],
    )
    def test_invalid_vector_values_are_rejected(self, vector: list[Any]) -> None:
        provider, _ = build_provider(dimension=4, responses=[embed_response(vector)])
        with pytest.raises(AIInvalidResponseError):
            provider.embed_text("hello")

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_values_are_rejected(self, bad: float) -> None:
        provider, _ = build_provider(dimension=4, responses=[embed_response([0.1, bad, 0.2, 0.3])])
        with pytest.raises(AIInvalidResponseError):
            provider.embed_text("hello")

    @pytest.mark.parametrize(
        ("code", "expected", "status"),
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
    def test_sdk_api_errors_map_to_safe_app_errors(
        self, code: int, expected: type[Exception], status: int
    ) -> None:
        api_error = genai_errors.APIError(code, {"error": {"message": "secret vendor detail"}})
        provider, _ = build_provider(error=api_error)
        with pytest.raises(expected) as excinfo:
            provider.embed_text("hello")
        assert excinfo.value.status_code == status  # type: ignore[attr-defined]
        assert "secret vendor detail" not in excinfo.value.message  # type: ignore[attr-defined]

    def test_timeout_maps_to_timeout_error(self) -> None:
        provider, _ = build_provider(error=httpx.ReadTimeout("timed out"))
        with pytest.raises(AIProviderTimeoutError):
            provider.embed_batch(["hello"])

    def test_connection_error_maps_to_unavailable(self) -> None:
        provider, _ = build_provider(error=httpx.ConnectError("connection refused"))
        with pytest.raises(AIProviderUnavailableError):
            provider.embed_text("hello")

    def test_unexpected_error_maps_without_leaking_details(self) -> None:
        provider, _ = build_provider(error=RuntimeError("secret internal stack"))
        with pytest.raises(AIProviderUnavailableError) as excinfo:
            provider.embed_text("hello")
        assert "secret internal stack" not in excinfo.value.message  # type: ignore[attr-defined]

    def test_metadata_properties(self) -> None:
        provider, _ = build_provider(dimension=12)
        assert provider.model_name == "gemini-embedding-001"
        assert provider.dimension == 12
        assert provider.name == "gemini"
        assert isinstance(provider, EmbeddingProvider)

    def test_constructor_validation(self) -> None:
        with pytest.raises(EmbeddingProviderNotConfiguredError):
            GeminiEmbeddingProvider(api_key="  ")
        with pytest.raises(EmbeddingProviderNotConfiguredError):
            GeminiEmbeddingProvider(api_key="key", model=" ")
        with pytest.raises(ValueError):
            GeminiEmbeddingProvider(api_key="key", dimension=0)
        with pytest.raises(ValueError):
            GeminiEmbeddingProvider(api_key="key", batch_size=0)

    def test_real_client_can_be_constructed_without_network(self) -> None:
        # Constructing the SDK client performs no network I/O.
        provider = GeminiEmbeddingProvider(api_key="fake-key-for-construction", dimension=768)
        assert provider.dimension == 768
        assert provider.model_name == "gemini-embedding-001"


class TestEmbeddingFactory:
    def test_missing_key_raises_embeddings_not_configured_503(self) -> None:
        settings = make_settings(gemini_api_key="")
        with pytest.raises(EmbeddingProviderNotConfiguredError) as excinfo:
            create_embedding_provider(settings)
        assert excinfo.value.status_code == 503
        assert excinfo.value.code == "embeddings_not_configured"

    def test_whitespace_key_counts_as_missing(self) -> None:
        with pytest.raises(EmbeddingProviderNotConfiguredError):
            create_embedding_provider(make_settings(gemini_api_key="   "))

    def test_unsupported_provider_raises_configuration_error(self) -> None:
        settings = make_settings(ai_provider="unknown", gemini_api_key="key")
        with pytest.raises(ConfigurationError):
            create_embedding_provider(settings)

    def test_configured_settings_create_gemini_embedding_provider(self) -> None:
        settings = make_settings(
            gemini_api_key="test-key",
            embedding_model="gemini-embedding-001",
            embedding_dimension=1536,
            embedding_batch_size=8,
        )
        provider = create_embedding_provider(settings)
        assert isinstance(provider, GeminiEmbeddingProvider)
        assert provider.dimension == 1536
        assert provider.model_name == "gemini-embedding-001"

    def test_dimension_bounds_validated_by_settings(self) -> None:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, embedding_dimension=64)  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            Settings(_env_file=None, embedding_dimension=4096)  # type: ignore[arg-type]

    def test_embedding_configured_property(self) -> None:
        assert make_settings(gemini_api_key="k").embedding_is_configured is True
        assert make_settings(gemini_api_key="").embedding_is_configured is False
        assert make_settings(gemini_api_key="k", embedding_model=" ").embedding_is_configured is False
