"""Google Gemini implementation of :class:`AIProvider`.

Uses the official ``google-genai`` SDK. The API key is supplied by backend
configuration and is never logged, returned, or exposed to the frontend.
Every SDK/network failure is translated into a safe ``AIProvider*`` error.
"""

from __future__ import annotations

import logging
from typing import Any, TypeVar

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.core.errors import (
    AIInvalidResponseError,
    AIProviderAuthenticationError,
    AIProviderError,
    AIProviderNotConfiguredError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)
from app.schemas.ai import AIRequest, AIResponse, AIStructuredResponse, AIUsage
from app.services.ai.base import AIProvider

logger = logging.getLogger("brainbridge.ai.gemini")

StructuredT = TypeVar("StructuredT", bound=BaseModel)

_STRUCTURED_SYSTEM_RULE = (
    "Respond with a single valid JSON value that matches the required structure "
    "and nothing else. Do not wrap the JSON in markdown code fences."
)

_GEMINI_SCHEMA_TYPES = {"string", "integer", "number", "boolean", "array", "object"}


def _simplify_gemini_schema(
    node: object, defs: dict[str, Any], *, depth: int = 0
) -> dict[str, Any]:
    """Convert a Pydantic JSON Schema into a Gemini-safe response schema.

    Gemini Developer API rejects some standard JSON Schema keywords and complex
    combinations (for example ``additionalProperties``, numeric bounds and many
    nested array/length constraints) with a 400 "too many states" error. The
    model still returns JSON which is strictly validated against the full
    Pydantic schema locally by ``_parse_structured``, so this wire schema keeps
    only structural facts: types, properties, required fields, enums, array
    items and nullable unions.
    """
    if not isinstance(node, dict) or depth > 25:
        return {"type": "string"}

    ref = node.get("$ref")
    if isinstance(ref, str):
        target = defs.get(ref.rsplit("/", 1)[-1])
        if isinstance(target, dict):
            return _simplify_gemini_schema(target, defs, depth=depth + 1)
        return {"type": "string"}

    union = node.get("anyOf") or node.get("oneOf")
    if isinstance(union, list):
        non_null_raw = [
            branch
            for branch in union
            if not (isinstance(branch, dict) and branch.get("type") == "null")
        ]
        nullable = len(non_null_raw) != len(union)
        branches = [
            _simplify_gemini_schema(branch, defs, depth=depth + 1)
            for branch in non_null_raw
        ]
        if not branches:
            result: dict[str, Any] = {"type": "string"}
        elif len(branches) == 1:
            result = dict(branches[0])
        else:
            result = {"any_of": branches}
        if nullable:
            result["nullable"] = True
        return result

    node_type = node.get("type")
    nullable = False
    if isinstance(node_type, list):
        non_null_types = [item for item in node_type if item != "null"]
        nullable = len(non_null_types) != len(node_type)
        if len(non_null_types) == 1:
            node_type = non_null_types[0]
        elif non_null_types:
            result = {
                "any_of": [
                    _simplify_gemini_schema(
                        {**node, "type": item}, defs, depth=depth + 1
                    )
                    for item in non_null_types
                ]
            }
            if nullable:
                result["nullable"] = True
            return result
        else:
            return {"type": "string"}

    enum_values = node.get("enum")
    if isinstance(enum_values, list) and enum_values:
        if all(isinstance(value, str) for value in enum_values):
            result = {"type": "string", "enum": list(enum_values)}
        else:
            result = {"type": "string"}
        if nullable:
            result["nullable"] = True
        return result

    if node_type == "array":
        raw_items = node.get("items")
        items = (
            _simplify_gemini_schema(raw_items, defs, depth=depth + 1)
            if isinstance(raw_items, dict)
            else {"type": "string"}
        )
        result = {"type": "array", "items": items}
    elif node_type == "object":
        raw_properties = node.get("properties")
        if isinstance(raw_properties, dict) and raw_properties:
            result = {
                "type": "object",
                "properties": {
                    str(name): _simplify_gemini_schema(value, defs, depth=depth + 1)
                    for name, value in raw_properties.items()
                },
            }
            required = node.get("required")
            if isinstance(required, list) and required:
                result["required"] = [str(name) for name in required]
        else:
            result = {"type": "object"}
    elif node_type in _GEMINI_SCHEMA_TYPES:
        result = {"type": node_type}
    else:
        result = {"type": "string"}

    if nullable:
        result["nullable"] = True
    return result


def gemini_response_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """Return the wire schema passed to Gemini for ``schema``."""
    raw = schema.model_json_schema()
    raw_defs = raw.get("$defs")
    defs = raw_defs if isinstance(raw_defs, dict) else {}
    return _simplify_gemini_schema(raw, defs)


def _strip_json_fences(text: str) -> str:
    """Remove a single surrounding markdown code fence, if present.

    Some models occasionally wrap JSON in ```json fences despite instructions.
    Removing the fence is pure formatting cleanup; the content itself is still
    strictly validated against the requested schema.
    """
    cleaned = text.strip()
    if not cleaned.startswith("```"):
        return cleaned

    lines = cleaned.splitlines()
    if len(lines) < 2:
        return cleaned
    lines = lines[1:]  # drop the opening fence (``` or ```json)
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _coerce_finish_reason(response: Any) -> str | None:
    candidates = getattr(response, "candidates", None)
    if not candidates:
        return None
    finish_reason = getattr(candidates[0], "finish_reason", None)
    if finish_reason is None:
        return None
    name = getattr(finish_reason, "name", None)
    if isinstance(name, str):
        return name
    return str(finish_reason)


class GeminiProvider(AIProvider):
    """Gemini-backed :class:`AIProvider`.

    ``client`` exists so tests can inject a fake SDK client; production code
    always lets the provider construct the official ``genai.Client``.
    """

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float = 30.0,
        client: genai.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise AIProviderNotConfiguredError(
                "Gemini cannot be used without GEMINI_API_KEY. Set it in backend/.env."
            )
        if not model or not model.strip():
            raise AIProviderNotConfiguredError(
                "GEMINI_MODEL is empty. Set a Gemini model name in backend/.env."
            )

        self._model = model.strip()
        self._timeout_seconds = timeout_seconds
        if client is not None:
            self._client = client
        else:
            self._client = genai.Client(
                api_key=api_key.strip(),
                http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
            )

    @property
    def model(self) -> str:
        return self._model

    # ------------------------------------------------------------------
    # AIProvider interface
    # ------------------------------------------------------------------

    def generate(self, request: AIRequest) -> AIResponse:
        response = self._call(
            request,
            response_mime_type=None,
            extra_system_instruction=None,
        )
        return self._to_ai_response(response)

    def generate_structured(
        self, request: AIRequest, schema: type[StructuredT]
    ) -> AIStructuredResponse[StructuredT]:
        response = self._call(
            request,
            response_mime_type="application/json",
            extra_system_instruction=_STRUCTURED_SYSTEM_RULE,
            response_schema=gemini_response_schema(schema),
        )
        ai_response = self._to_ai_response(response)
        data = self._parse_structured(ai_response.text, schema)
        return AIStructuredResponse(data=data, response=ai_response)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _call(
        self,
        request: AIRequest,
        *,
        response_mime_type: str | None,
        extra_system_instruction: str | None,
        response_schema: Any = None,
    ) -> Any:
        system_instruction = request.system_instruction
        if extra_system_instruction:
            system_instruction = (
                f"{system_instruction}\n\n{extra_system_instruction}"
                if system_instruction
                else extra_system_instruction
            )

        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": request.temperature,
            "max_output_tokens": request.max_output_tokens,
        }
        if response_mime_type:
            config_kwargs["response_mime_type"] = response_mime_type
        if response_schema is not None:
            config_kwargs["response_schema"] = response_schema

        contents = [
            types.Content(
                role="user" if message.role == "user" else "model",
                parts=[types.Part.from_text(text=message.content)],
            )
            for message in request.messages
        ]

        try:
            return self._client.models.generate_content(
                model=self._model,
                contents=contents,
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except genai_errors.APIError as exc:
            raise self._map_api_error(exc) from exc
        except httpx.TimeoutException as exc:
            logger.warning("Gemini request timed out after %.1fs", self._timeout_seconds)
            raise AIProviderTimeoutError() from exc
        except (httpx.HTTPError, ConnectionError, TimeoutError) as exc:
            logger.warning("Gemini transport error: %s", type(exc).__name__)
            raise AIProviderUnavailableError(
                "Could not reach the AI service. Please check connectivity and try again."
            ) from exc
        except AIProviderError:
            raise
        except Exception as exc:  # unexpected SDK failure
            logger.exception("Unexpected Gemini failure")
            raise AIProviderUnavailableError() from exc

    def _map_api_error(self, exc: genai_errors.APIError) -> AIProviderError:
        code = int(getattr(exc, "code", 0) or 0)
        status_text = str(getattr(exc, "status", "") or "")
        # Only the numeric code and status label are logged: the provider's
        # error body can echo request content and must not end up in logs.
        logger.warning("Gemini API error: code=%s status=%s", code, status_text or "unknown")

        if code == 429:
            return AIProviderRateLimitError()
        if code in (401, 403):
            return AIProviderAuthenticationError()
        if code == 408 or code == 504:
            return AIProviderTimeoutError()
        if code == 400:
            return AIProviderUnavailableError(
                "The AI provider rejected the request. The configured model name may be "
                "invalid, or the prompt may have violated provider policy."
            )
        if code == 404:
            return AIProviderUnavailableError(
                "The configured AI model was not found. Check GEMINI_MODEL."
            )
        if code >= 500:
            return AIProviderUnavailableError()
        return AIProviderError("The AI request could not be completed. Please try again.")

    def _to_ai_response(self, response: Any) -> AIResponse:
        text: str | None
        try:
            text = getattr(response, "text", None)
        except ValueError:
            # The SDK raises when there are no text parts (for example when the
            # response was blocked by safety filters).
            text = None

        if not isinstance(text, str) or not text.strip():
            finish_reason = _coerce_finish_reason(response)
            logger.warning("Gemini returned no usable text (finish_reason=%s)", finish_reason)
            raise AIInvalidResponseError(
                "The AI service returned an empty response. It may have been blocked by "
                "safety filters or could not complete the answer."
            )

        return AIResponse(
            text=text,
            provider=self.name,
            model=self._model,
            usage=self._extract_usage(response),
            finish_reason=_coerce_finish_reason(response),
        )

    @staticmethod
    def _extract_usage(response: Any) -> AIUsage | None:
        metadata = getattr(response, "usage_metadata", None)
        if metadata is None:
            return None
        usage = AIUsage(
            prompt_tokens=getattr(metadata, "prompt_token_count", None),
            completion_tokens=getattr(metadata, "candidates_token_count", None),
            total_tokens=getattr(metadata, "total_token_count", None),
        )
        if (
            usage.prompt_tokens is None
            and usage.completion_tokens is None
            and usage.total_tokens is None
        ):
            return None
        return usage

    @staticmethod
    def _parse_structured(text: str, schema: type[StructuredT]) -> StructuredT:
        candidate = _strip_json_fences(text)
        try:
            return schema.model_validate_json(candidate)
        except (ValidationError, ValueError) as exc:
            # Deliberately do not log the model output: it may contain text the
            # student shared. Only the failure type and field paths are logged.
            fields = (
                sorted({str(err["loc"][0]) for err in exc.errors() if err.get("loc")})
                if isinstance(exc, ValidationError)
                else []
            )
            logger.warning(
                "Gemini structured output failed validation (fields=%s)", ",".join(fields) or "none"
            )
            raise AIInvalidResponseError(
                "The AI service returned a response that did not match the expected structure."
            ) from exc
