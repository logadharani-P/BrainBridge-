"""Chooses Supabase private Storage when configured, else local dev storage."""

from __future__ import annotations

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.core.errors import StorageNotConfiguredError
from app.services.storage.base import DocumentStorage
from app.services.storage.local import LocalDocumentStorage
from app.services.storage.supabase import SupabaseDocumentStorage

DEFAULT_STORAGE_BUCKET = "study-materials"
LOCAL_DEV_STORAGE_DIR = BACKEND_DIR / "storage"


def create_document_storage(settings: Settings | None = None) -> DocumentStorage:
    resolved = settings or get_settings()
    bucket = resolved.supabase_storage_bucket.strip() or DEFAULT_STORAGE_BUCKET
    if resolved.supabase_storage_configured:
        return SupabaseDocumentStorage(
            supabase_url=resolved.supabase_url,
            service_role_key=resolved.supabase_service_role_key,
            bucket=bucket,
        )
    if resolved.is_production:
        raise StorageNotConfiguredError()
    return LocalDocumentStorage(base_dir=LOCAL_DEV_STORAGE_DIR, bucket=bucket)
