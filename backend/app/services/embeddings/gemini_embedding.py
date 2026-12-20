"""Google Gemini implementation of :class:`EmbeddingProvider`.

Uses ``client.models.embed_content`` from the official ``google-genai`` SDK.
Model defaults to ``gemini-embedding-001``, which supports output
dimensionalities from 128 to 3072 (Google recommends 768, 1536 or 3072).
The configured ``EMBEDDING_DIMENSION`` is sent as ``output_dimensionality`` and
every returned vector is checked against it. No vector is ever synthesized.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from typing import Any

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.core.errors import (
    AIInvalidResponseError,
    AIProviderAuthenticationError,
    AIProviderError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
    EmbeddingProviderNotConfiguredError,
)
from app.services.embeddings.base import EmbeddingProvider, EmbeddingTaskType

logger = logging.getLogger("brainbridge.embeddings.gemini")


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Gemini-backed embeddings with batching, timeouts and safe errors."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-embedding-001",
        dimension: int = 768,
        timeout_seconds: float = 30.0,
        batch_size: int = 16,
        client: genai.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise EmbeddingProviderNotConfiguredError(
                "Embeddings require GEMINI_API_KEY. Set it in backend/.env."
            )
        if not model or not model.strip():
            raise EmbeddingProviderNotConfiguredError(
                "EMBEDDING_MODEL is empty. Set a Gemini embedding model name in backend/.env."
            )
        if not 1 <= int(dimension) <= 3072:
            raise ValueError("embedding dimension must be between 1 and 3072")
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")

        self._model = model.strip()
        self._dimension = int(dimension)
        self._batch_size = int(batch_size)
        self._timeout_seconds = timeout_seconds
        if client is not None:
            self._client = client
        else:
            self._client = genai.Client(
                api_key=api_key.strip(),
                http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
            )

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimension(self) -> int:
        return self._dimension

    # ------------------------------------------------------------------
    # EmbeddingProvider interface
    # ------------------------------------------------------------------

    def embed_text(
        self, text: str, *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[float]:
        return self.embed_batch([text], task_type=task_type)[0]

    def embed_batch(
        self, texts: Sequence[str], *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        items = list(texts)
        if not items:
            return []
        for index, text in enumerate(items):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"cannot embed blank text at index {index}")

        vectors: list[list[float]] = []
        for start in range(0, len(items), self._batch_size):
            batch = items[start : start + self._batch_size]
            vectors.extend(self._embed_batch_call(batch, task_type=task_type))

        if len(vectors) != len(items):
            raise AIInvalidResponseError(
                "The embedding service returned an unexpected number of vectors."
            )
        return vectors

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _embed_batch_call(
        self, batch: list[str], *, task_type: EmbeddingTaskType
    ) -> list[list[float]]:
        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=self._dimension,
        )
        try:
            response = self._client.models.embed_content(
                model=self._model,
                contents=batch,
                config=config,
            )
        except genai_errors.APIError as exc:
            raise self._map_api_error(exc) from exc
        except httpx.TimeoutException as exc:
            logger.warning("Gemini embedding request timed out after %.1fs", self._timeout_seconds)
            raise AIProviderTimeoutError(
                "The embedding service took too long to respond. Please try again."
            ) from exc
        except (httpx.HTTPError, ConnectionError, TimeoutError) as exc:
            logger.warning("Gemini embedding transport error: %s", type(exc).__name__)
            raise AIProviderUnavailableError(
                "Could not reach the embedding service. Please try again shortly."
            ) from exc
        except AIProviderError:
            raise
        except Exception as exc:  # unexpected SDK failure
            logger.exception("Unexpected Gemini embedding failure")
            raise AIProviderUnavailableError(
                "The embedding service could not complete the request. Please try again."
            ) from exc

        return self._parse_embeddings(response, expected_count=len(batch))

    def _parse_embeddings(self, response: Any, *, expected_count: int) -> list[list[float]]:
        embeddings = getattr(response, "embeddings", None)
        if not isinstance(embeddings, list) or len(embeddings) != expected_count:
            raise AIInvalidResponseError(
                "The embedding service returned an unexpected response."
            )

        vectors: list[list[float]] = []
        for item in embeddings:
            values = getattr(item, "values", None)
            if not isinstance(values, (list, tuple)) or len(values) != self._dimension:
                raise AIInvalidResponseError(
                    "The embedding service returned a vector with an unexpected dimension."
                )
            vector: list[float] = []
            for value in values:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise AIInvalidResponseError(
                        "The embedding service returned a non-numeric vector."
                    )
                number = float(value)
                if not math.isfinite(number):
                    raise AIInvalidResponseError(
                        "The embedding service returned an invalid vector."
                    )
                vector.append(number)
            vectors.append(vector)
        return vectors

    def _map_api_error(self, exc: genai_errors.APIError) -> AIProviderError:
        code = int(getattr(exc, "code", 0) or 0)
        status_text = str(getattr(exc, "status", "") or "")
        # Only numeric code and status label are logged; the body may echo input.
        logger.warning(
            "Gemini embedding API error: code=%s status=%s", code, status_text or "unknown"
        )

        if code == 429:
            return AIProviderRateLimitError(
                "The embedding service is busy right now. Please wait a moment and try again."
            )
        if code in (401, 403):
            return AIProviderAuthenticationError(
                "The embedding provider rejected the server's credentials. Check that "
                "GEMINI_API_KEY is valid."
            )
        if code in (408, 504):
            return AIProviderTimeoutError(
                "The embedding service took too long to respond. Please try again."
            )
        if code in (400, 404):
            return AIProviderUnavailableError(
                "The embedding provider rejected the request. Check EMBEDDING_MODEL and "
                "EMBEDDING_DIMENSION in backend/.env."
            )
        if code >= 500:
            return AIProviderUnavailableError(
                "The embedding service is temporarily unavailable. Please try again shortly."
            )
        return AIProviderError("The embedding request could not be completed. Please try again.")
