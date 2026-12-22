"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings.

    Every value has a safe default so the API can boot for inspection, but
    integrations that need credentials report a configuration error instead of
    pretending to work.
    """

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "BrainBridge API"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    # In production, interactive API docs and the OpenAPI schema are disabled
    # unless explicitly enabled for a private/staging deployment.
    public_api_docs: bool = False

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Database
    database_url: str = ""

    # Supabase
    supabase_url: str = ""
    supabase_jwks_url: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_audience: str = "authenticated"
    # Expected `iss` claim. Leave empty to derive `<SUPABASE_URL>/auth/v1`.
    supabase_jwt_issuer: str = ""

    # AI provider (Phase 2)
    # `ai_provider` is a plain string rather than a Literal so an unsupported
    # value produces a clear runtime error from the provider factory instead of
    # preventing the whole API from booting.
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    ai_timeout_seconds: float = Field(default=30.0, ge=5.0, le=120.0)

    # Embeddings + RAG (Phase 2.3)
    # gemini-embedding-001 supports 128-3072 output dimensions (recommended:
    # 768, 1536, 3072). The database vector column is created at the configured
    # dimension by migration 0003 (default 768); changing this value later
    # requires a new migration that alters document_chunks.embedding.
    embedding_model: str = "gemini-embedding-001"
    embedding_dimension: int = Field(default=768, ge=128, le=3072)
    embedding_batch_size: int = Field(default=16, ge=1, le=100)
    rag_top_k: int = Field(default=5, ge=1, le=20)
    rag_similarity_threshold: float = Field(default=0.3, ge=0.0, le=1.0)
    rag_max_context_chars: int = Field(default=8000, ge=1000, le=15000)

    # Study document processing (Phase 2.3)
    document_max_size_mb: int = Field(default=20, ge=1, le=100)
    document_chunk_size: int = Field(default=1500, ge=200, le=8000)
    document_chunk_overlap: int = Field(default=200, ge=0, le=2000)
    # Segments (map-step inputs) and reduce-step note budgets must stay inside
    # the AI request content limit (see schemas/ai.py MAX_MESSAGE_CHARS).
    summary_segment_chars: int = Field(default=18000, ge=2000, le=18000)
    summary_max_segments: int = Field(default=40, ge=1, le=100)

    # Supabase private Storage (Phase 2.3). Service-role key is server-side only.
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "study-materials"

    # Resources (Phase 3)
    youtube_api_key: str = ""
    google_books_api_key: str = ""
    resource_http_timeout_seconds: float = Field(default=15.0, ge=2.0, le=60.0)

    # Rate limiting
    rate_limit_enabled: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def resolved_database_url(self) -> str:
        """Database URL to use, falling back to local SQLite in development."""
        if self.database_url.strip():
            return self.database_url.strip()
        return f"sqlite:///{(BACKEND_DIR / 'brainbridge_dev.db').as_posix()}"

    @property
    def using_sqlite_fallback(self) -> bool:
        return not self.database_url.strip()

    @property
    def resolved_jwks_url(self) -> str:
        if self.supabase_jwks_url.strip():
            return self.supabase_jwks_url.strip()
        if self.supabase_url.strip():
            base = self.supabase_url.strip().rstrip("/")
            return f"{base}/auth/v1/.well-known/jwks.json"
        return ""

    @property
    def resolved_jwt_issuer(self) -> str:
        if self.supabase_jwt_issuer.strip():
            return self.supabase_jwt_issuer.strip().rstrip("/")
        if self.supabase_url.strip():
            return f"{self.supabase_url.strip().rstrip('/')}/auth/v1"
        return ""

    @property
    def auth_is_configured(self) -> bool:
        """True when Supabase tokens can actually be verified."""
        return bool(self.supabase_jwt_secret.strip() or self.resolved_jwks_url)

    @property
    def docs_enabled(self) -> bool:
        return not self.is_production or self.public_api_docs

    @field_validator("ai_provider")
    @classmethod
    def _normalise_provider(cls, value: str) -> str:
        return value.strip().lower() or "gemini"

    @field_validator("document_chunk_overlap")
    @classmethod
    def _validate_chunk_overlap(cls, value: int, info: ValidationInfo) -> int:
        chunk_size = info.data.get("document_chunk_size")
        if chunk_size is not None and value >= chunk_size:
            raise ValueError("DOCUMENT_CHUNK_OVERLAP must be smaller than DOCUMENT_CHUNK_SIZE")
        return value

    @property
    def ai_is_configured(self) -> bool:
        """True when the selected AI provider has the credentials it needs."""
        return self.ai_provider == "gemini" and bool(self.gemini_api_key.strip())

    @property
    def embedding_is_configured(self) -> bool:
        """True when the configured embedding provider can be called."""
        return (
            self.ai_provider == "gemini"
            and bool(self.gemini_api_key.strip())
            and bool(self.embedding_model.strip())
        )

    @property
    def document_max_size_bytes(self) -> int:
        return self.document_max_size_mb * 1024 * 1024

    @property
    def max_request_body_bytes(self) -> int:
        """Maximum HTTP request body, leaving multipart overhead above the upload cap.

        JSON endpoints are bounded far below this by their Pydantic field limits;
        the absolute cap exists to reject oversized buffered/streamed bodies.
        """
        return max(1024 * 1024, self.document_max_size_bytes + 1024 * 1024)

    @property
    def supabase_storage_configured(self) -> bool:
        """True when Supabase private Storage can be used for study documents."""
        return bool(self.supabase_url.strip() and self.supabase_service_role_key.strip())

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
