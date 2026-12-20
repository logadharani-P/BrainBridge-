"""Selects and constructs the configured embedding provider."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.core.errors import ConfigurationError, EmbeddingProviderNotConfiguredError
from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.gemini_embedding import GeminiEmbeddingProvider

SUPPORTED_EMBEDDING_PROVIDERS = ("gemini",)

# Output dimensionalities supported by gemini-embedding-001 (official docs).
_GEMINI_EMBEDDING_MIN_DIM = 128
_GEMINI_EMBEDDING_MAX_DIM = 3072


def create_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    """Return a ready embedding provider or raise a clear configuration error."""
    resolved = settings or get_settings()

    if resolved.ai_provider not in SUPPORTED_EMBEDDING_PROVIDERS:
        raise ConfigurationError(
            f"Unsupported AI_PROVIDER '{resolved.ai_provider}' for embeddings. "
            f"Supported providers: {', '.join(SUPPORTED_EMBEDDING_PROVIDERS)}."
        )

    if not resolved.embedding_is_configured:
        raise EmbeddingProviderNotConfiguredError()

    model = resolved.embedding_model.strip()
    dimension = resolved.embedding_dimension
    if model == "gemini-embedding-001" and not (
        _GEMINI_EMBEDDING_MIN_DIM <= dimension <= _GEMINI_EMBEDDING_MAX_DIM
    ):
        raise ConfigurationError(
            f"EMBEDDING_DIMENSION must be between {_GEMINI_EMBEDDING_MIN_DIM} and "
            f"{_GEMINI_EMBEDDING_MAX_DIM} for {model}."
        )

    return GeminiEmbeddingProvider(
        api_key=resolved.gemini_api_key,
        model=model,
        dimension=dimension,
        timeout_seconds=resolved.ai_timeout_seconds,
        batch_size=resolved.embedding_batch_size,
    )
