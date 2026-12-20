"""Selects and constructs the configured AI provider."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.core.errors import AIProviderNotConfiguredError, ConfigurationError
from app.schemas.ai import AIStatusOut
from app.services.ai.base import AIProvider
from app.services.ai.gemini_provider import GeminiProvider

SUPPORTED_PROVIDERS = ("gemini",)


def create_ai_provider(settings: Settings | None = None) -> AIProvider:
    """Return a ready-to-use provider or raise a clear configuration error.

    Nothing is constructed when credentials are missing: callers receive
    ``AIProviderNotConfiguredError`` (HTTP 503) rather than a provider that would
    fail later or pretend to answer.
    """
    resolved = settings or get_settings()

    if resolved.ai_provider not in SUPPORTED_PROVIDERS:
        raise ConfigurationError(
            f"Unsupported AI_PROVIDER '{resolved.ai_provider}'. "
            f"Supported providers: {', '.join(SUPPORTED_PROVIDERS)}."
        )

    if not resolved.ai_is_configured:
        raise AIProviderNotConfiguredError(
            "AI features are not configured on the server. Set GEMINI_API_KEY in "
            "backend/.env to enable them."
        )

    return GeminiProvider(
        api_key=resolved.gemini_api_key,
        model=resolved.gemini_model,
        timeout_seconds=resolved.ai_timeout_seconds,
    )


def describe_ai_configuration(settings: Settings | None = None) -> AIStatusOut:
    """Non-secret description of the AI configuration for status reporting."""
    resolved = settings or get_settings()
    return AIStatusOut(
        provider=resolved.ai_provider,
        model=resolved.gemini_model,
        configured=resolved.ai_is_configured,
        timeout_seconds=resolved.ai_timeout_seconds,
    )
