"""Embedding provider contract for document chunking and retrieval (RAG).

This is deliberately separate from ``AIProvider``: text-generation models and
embedding models are different models with different APIs, limits and output
dimensions. Feature code depends only on this interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Literal

EmbeddingTaskType = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]


class EmbeddingProvider(ABC):
    """Abstract embedding provider.

    Implementations must raise the ``AIProvider*`` error hierarchy (or the
    ``AppError`` subclasses used by it) on failure and must never fabricate
    vectors.
    """

    name: str

    @property
    @abstractmethod
    def model_name(self) -> str:
        """The concrete embedding model identifier."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """The vector dimension every embedding returned by this provider has."""

    @abstractmethod
    def embed_text(
        self, text: str, *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[float]:
        """Embed a single non-empty text."""

    @abstractmethod
    def embed_batch(
        self, texts: Sequence[str], *, task_type: EmbeddingTaskType = "RETRIEVAL_DOCUMENT"
    ) -> list[list[float]]:
        """Embed several texts, preserving input order.

        Returns one vector per input text. Each vector must have length
        ``dimension``. Empty input returns an empty list without calling the
        provider.
        """
