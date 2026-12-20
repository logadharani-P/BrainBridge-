"""Grounded document Q&A (retrieval + prompt + citation verification).

Used by both the stateless ``POST /documents/qa`` endpoint and document-selected
messages in the AI assistant. Embedding/retrieval happens before the AI call so
any failure (embedding provider down, no configuration) leaves the database
untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AIInvalidResponseError, EmbeddingProviderNotConfiguredError
from app.models.document import Document
from app.models.profile import Profile
from app.schemas.ai import (
    MAX_SYSTEM_INSTRUCTION_CHARS,
    AIMessage,
    AIRequest,
    AIResponse,
)
from app.services.ai.base import AIProvider
from app.services.assistant_prompt import build_system_prompt
from app.services.documents.rag import (
    build_context,
    extract_citations,
    retrieve_chunks,
    sources_from_chunks,
)
from app.services.documents.rag_prompt import build_rag_system_instruction
from app.services.embeddings.base import EmbeddingProvider

RAG_TEMPERATURE = 0.3
RAG_MAX_OUTPUT_TOKENS = 2048


@dataclass(frozen=True)
class GroundedAnswer:
    text: str
    citations: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    raw_response: AIResponse


def answer_with_documents(
    *,
    db: Session,
    profile: Profile,
    documents: Sequence[Document],
    conversation_messages: Sequence[AIMessage],
    query: str,
    language: str,
    ai_provider: AIProvider,
    embedding_provider: EmbeddingProvider | None,
    settings: Settings | None = None,
) -> GroundedAnswer:
    """Retrieve evidence and generate an answer with verified citations."""
    if not documents:
        raise ValueError("at least one document is required for document Q&A")
    if not conversation_messages:
        raise ValueError("at least one message is required")
    if embedding_provider is None:
        raise EmbeddingProviderNotConfiguredError()
    if conversation_messages[-1].role != "user":
        raise ValueError("the last message must be from the user")

    resolved = settings or get_settings()
    query_vector = embedding_provider.embed_text(query, task_type="RETRIEVAL_QUERY")
    if len(query_vector) != embedding_provider.dimension:
        raise AIInvalidResponseError(
            "The embedding service returned a vector with an unexpected dimension."
        )

    retrieved = retrieve_chunks(
        db,
        profile_id=profile.id,
        document_ids=[document.id for document in documents],
        query_vector=query_vector,
        top_k=resolved.rag_top_k,
        similarity_threshold=resolved.rag_similarity_threshold,
    )

    base_prompt = build_system_prompt(profile, language)
    # Reserve room for RAG rules and wrappers so the whole instruction fits.
    rules_overhead = 2_000
    available = MAX_SYSTEM_INSTRUCTION_CHARS - len(base_prompt) - rules_overhead
    context_budget = max(0, min(resolved.rag_max_context_chars, available))
    context, included = build_context(retrieved, context_budget)
    system_instruction = build_rag_system_instruction(base_prompt, context, included)
    if len(system_instruction) > MAX_SYSTEM_INSTRUCTION_CHARS:
        # Rebuild with a smaller context rather than violating the schema cap.
        context_budget = max(0, context_budget - (len(system_instruction) - MAX_SYSTEM_INSTRUCTION_CHARS) - 100)
        context, included = build_context(retrieved, context_budget)
        system_instruction = build_rag_system_instruction(base_prompt, context, included)

    request = AIRequest(
        messages=list(conversation_messages),
        system_instruction=system_instruction,
        temperature=RAG_TEMPERATURE,
        max_output_tokens=RAG_MAX_OUTPUT_TOKENS,
    )
    response = ai_provider.generate(request)

    cleaned_text, citations = extract_citations(response.text.strip(), included)
    if not cleaned_text:
        raise AIInvalidResponseError(
            "The AI service returned a response without usable grounded content. "
            "Please try again."
        )
    sources = sources_from_chunks(included)
    return GroundedAnswer(
        text=cleaned_text,
        citations=citations,
        sources=sources,
        raw_response=response,
    )
