"""FastAPI application factory."""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.request_size import RequestSizeLimitMiddleware

logger = logging.getLogger("brainbridge")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "BrainBridge API. AI features require server-side credentials and report a "
            "configuration error rather than returning fabricated results."
        ),
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )

    # Requests authenticate with a Bearer token rather than cookies, so browser
    # credentials are not enabled. Middleware order (first added = innermost):
    # CORS -> request size limit -> request context/logging.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(
        RequestSizeLimitMiddleware, max_bytes=settings.max_request_body_bytes
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    # Health is intentionally available at both /health and /api/v1/health so that
    # container probes and the SPA share one implementation.
    app.include_router(api_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/", tags=["meta"], summary="Service metadata")
    def root() -> dict[str, str | None]:
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs" if settings.docs_enabled else None,
            "health": "/health",
        }

    if settings.using_sqlite_fallback and settings.is_production:
        logger.warning(
            "DATABASE_URL is not set in production. The service is using a local SQLite "
            "file, which is not suitable for deployment."
        )

    return app


app = create_app()
