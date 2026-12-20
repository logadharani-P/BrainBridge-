"""Provider-agnostic request and response schemas for AI calls.

These models are the contract between BrainBridge features (assistant,
summaries, assessments) and whichever AI provider is configured. They contain
no vendor-specific fields.
"""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MessageRole = Literal["user", "assistant"]

# Guard rails applied before any request reaches a paid AI provider.
MAX_MESSAGES_PER_REQUEST = 50
MAX_MESSAGE_CHARS = 20_000
# Large enough for the tutor prompt plus bounded RAG evidence excerpts.
MAX_SYSTEM_INSTRUCTION_CHARS = 24_000
MAX_OUTPUT_TOKENS = 8_192


class AIMessage(BaseModel):
    """A single turn in a conversation sent to the provider."""

    model_config = ConfigDict(extra="forbid")

    role: MessageRole
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)

    @field_validator("content")
    @classmethod
    def _strip_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message content cannot be blank")
        return cleaned


class AIRequest(BaseModel):
    """A complete, provider-independent generation request."""

    model_config = ConfigDict(extra="forbid")

    messages: list[AIMessage] = Field(min_length=1, max_length=MAX_MESSAGES_PER_REQUEST)
    system_instruction: str | None = Field(
        default=None, max_length=MAX_SYSTEM_INSTRUCTION_CHARS
    )
    temperature: float = Field(default=0.4, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=2048, ge=1, le=MAX_OUTPUT_TOKENS)

    @field_validator("system_instruction")
    @classmethod
    def _normalise_system_instruction(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _must_end_with_user_turn(self) -> "AIRequest":
        if self.messages[-1].role != "user":
            raise ValueError("the last message must be from the user")
        return self


class AIUsage(BaseModel):
    """Token accounting reported by the provider, when it provides it."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class AIResponse(BaseModel):
    """Normalised text generation result."""

    model_config = ConfigDict(extra="forbid")

    text: str
    provider: str
    model: str
    usage: AIUsage | None = None
    finish_reason: str | None = None


StructuredT = TypeVar("StructuredT", bound=BaseModel)


class AIStructuredResponse(BaseModel, Generic[StructuredT]):
    """A validated structured result plus the metadata of the raw response."""

    data: StructuredT
    response: AIResponse


class AIStatusOut(BaseModel):
    """Public (non-secret) view of the configured AI provider."""

    provider: str
    model: str
    configured: bool
    timeout_seconds: float = Field(ge=0)
