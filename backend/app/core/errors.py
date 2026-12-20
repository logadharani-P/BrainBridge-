"""Application error types and FastAPI exception handlers.

Errors never leak stack traces, SQL, or secret values to clients.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("brainbridge.errors")


class AppError(Exception):
    """Base class for expected, client-safe application errors."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    code: str = "application_error"
    message: str = "The request could not be completed."

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        super().__init__(message or self.message)
        if message:
            self.message = message
        if code:
            self.code = code


class AuthenticationError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "not_authenticated"
    message = "Authentication required."


class PermissionError_(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"
    message = "You do not have access to this resource."


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"
    message = "The requested resource was not found."


class ConfigurationError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "configuration_required"
    message = "This feature requires server configuration before it can be used."


class RateLimitError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"
    message = "Too many requests. Please slow down and try again shortly."


class ConflictError(AppError):
    """The request raced with another change to the same resource."""

    status_code = status.HTTP_409_CONFLICT
    code = "conflict"
    message = "This resource changed while you were working on it. Please try again."


# ---------------------------------------------------------------------------
# AI provider errors
#
# Every failure mode of the AI integration maps to one of these, so routes and
# services never have to translate vendor-specific exceptions and clients never
# receive raw provider payloads, prompts, or credentials.
# ---------------------------------------------------------------------------


class AIProviderError(AppError):
    """Base class for AI provider failures (HTTP 502 unless overridden)."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "ai_provider_error"
    message = "The AI service could not complete the request. Please try again."


class AIProviderNotConfiguredError(ConfigurationError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "ai_not_configured"
    message = (
        "AI features are not configured on the server. Set GEMINI_API_KEY in the "
        "backend environment to enable them."
    )


class AIProviderAuthenticationError(ConfigurationError):
    """The provider rejected the server's credentials."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "ai_authentication_failed"
    message = (
        "The AI provider rejected the server's credentials. Check that GEMINI_API_KEY "
        "is valid."
    )


class AIProviderRateLimitError(AIProviderError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "ai_rate_limited"
    message = "The AI service is busy right now. Please wait a moment and try again."


class AIProviderTimeoutError(AIProviderError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "ai_timeout"
    message = "The AI service took too long to respond. Please try again."


class AIProviderUnavailableError(AIProviderError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "ai_unavailable"
    message = "The AI service is temporarily unavailable. Please try again shortly."


class AIInvalidResponseError(AIProviderError):
    """The provider returned something we cannot safely parse or validate."""

    status_code = status.HTTP_502_BAD_GATEWAY
    code = "ai_invalid_response"
    message = "The AI service returned a response that could not be used. Please try again."


# ---------------------------------------------------------------------------
# Study documents, embeddings, storage (Phase 2.3)
# ---------------------------------------------------------------------------


class EmbeddingProviderNotConfiguredError(ConfigurationError):
    """Embeddings are needed (document processing or document Q&A) but unavailable."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "embeddings_not_configured"
    message = (
        "Document intelligence is not configured on the server. Set GEMINI_API_KEY in "
        "the backend environment to enable document processing and document Q&A."
    )


class UnsupportedDocumentError(AppError):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_document_type"
    message = "This file type is not supported. Upload a PDF or PPTX file."


class DocumentTooLargeError(AppError):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    code = "document_too_large"
    message = "The file is larger than the allowed upload limit."


class InvalidDocumentError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "invalid_document"
    message = "The file could not be read as a valid document."


class DuplicateDocumentError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "duplicate_document"
    message = "This file is already in your study materials."


class DocumentNotReadyError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "document_not_ready"
    message = "This document is not ready yet. Wait for processing to finish and try again."


class DocumentNotFailedError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "document_not_failed"
    message = "Only documents whose processing failed can be retried."


class DocumentTooLargeToSummarizeError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "document_too_large_for_summary"
    message = "This document is too long to process in a single study-material request."


class SectionStructureUnavailableError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "section_structure_unavailable"
    message = (
        "This document does not expose chapter or section headings, so a section "
        "summary cannot be generated."
    )


class StorageNotConfiguredError(ConfigurationError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "storage_not_configured"
    message = (
        "Document storage is not configured on the server. Set SUPABASE_URL and "
        "SUPABASE_SERVICE_ROLE_KEY in the backend environment."
    )


class DocumentStorageError(AppError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "storage_unavailable"
    message = "Document storage is temporarily unavailable. Please try again shortly."


class DocumentSourceNotFoundError(NotFoundError):
    code = "document_source_not_found"
    message = "That page or slide was not found in this document."


def _payload(code: str, message: str, request_id: str | None) -> dict[str, object]:
    return {"error": {"code": code, "message": message, "request_id": request_id}}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        if exc.status_code >= 500:
            logger.error("%s: %s", exc.code, exc.message, extra={"request_id": request_id})
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.code, exc.message, request_id),
            headers={"WWW-Authenticate": "Bearer"}
            if exc.status_code == status.HTTP_401_UNAUTHORIZED
            else None,
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        fields = [
            {
                "field": ".".join(str(part) for part in error.get("loc", ()) if part != "body"),
                "message": error.get("msg", "Invalid value."),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "Some submitted values are invalid.",
                    "request_id": request_id,
                    "fields": fields,
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(
                "http_error",
                str(exc.detail) if exc.detail else "Request failed.",
                request_id,
            ),
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception("Unhandled error", extra={"request_id": request_id})
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_payload(
                "internal_error",
                "An unexpected error occurred. Please try again.",
                request_id,
            ),
        )
