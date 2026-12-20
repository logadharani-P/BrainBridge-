"""Provider contract for AI text and structured generation.

A future provider (another vendor or a local model) implements ``AIProvider``
and is returned by ``app.services.ai.factory.create_ai_provider``. Feature code
depends only on this interface and the provider-agnostic schemas in
``app.schemas.ai``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel

from app.schemas.ai import AIRequest, AIResponse, AIStructuredResponse

StructuredT = TypeVar("StructuredT", bound=BaseModel)


class AIProvider(ABC):
    """Abstract AI provider.

    Implementations must translate every vendor failure into the
    ``app.core.errors.AIProvider*`` hierarchy and must never return fabricated
    output when a call fails.
    """

    name: str

    @property
    @abstractmethod
    def model(self) -> str:
        """The concrete model identifier used for requests."""

    @abstractmethod
    def generate(self, request: AIRequest) -> AIResponse:
        """Return free-text generation for ``request``.

        Raises:
            AIProviderNotConfiguredError, AIProviderAuthenticationError,
            AIProviderRateLimitError, AIProviderTimeoutError,
            AIProviderUnavailableError, AIInvalidResponseError
        """

    @abstractmethod
    def generate_structured(
        self, request: AIRequest, schema: type[StructuredT]
    ) -> AIStructuredResponse[StructuredT]:
        """Return output parsed and validated against ``schema``.

        Raises the same errors as ``generate`` plus ``AIInvalidResponseError``
        when the provider output does not parse or validate.
        """
