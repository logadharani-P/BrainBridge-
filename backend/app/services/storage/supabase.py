"""Supabase private Storage implementation over the Storage REST API.

Uses the server-side service-role key only. The key, stored contents and signed
object URLs are never logged or returned to clients.
"""

from __future__ import annotations

from urllib.parse import quote

import httpx

from app.core.errors import DocumentStorageError, StorageNotConfiguredError
from app.services.storage.base import DocumentStorage, ensure_safe_path

UPLOAD_TIMEOUT_SECONDS = 60.0
DEFAULT_TIMEOUT_SECONDS = 30.0


class SupabaseDocumentStorage(DocumentStorage):
    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        bucket: str,
        client: httpx.Client | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not supabase_url.strip() or not service_role_key.strip():
            raise StorageNotConfiguredError()
        if not bucket.strip():
            raise StorageNotConfiguredError("SUPABASE_STORAGE_BUCKET is not configured.")
        self._base_url = supabase_url.strip().rstrip("/")
        self._service_role_key = service_role_key.strip()
        self._bucket = bucket.strip()
        self._client = client
        self._timeout_seconds = timeout_seconds

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._service_role_key}",
            "apikey": self._service_role_key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _object_url(self, path: str) -> str:
        ensure_safe_path(path)
        encoded = quote(path, safe="/")
        return f"{self._base_url}/storage/v1/object/{quote(self._bucket, safe='')}/{encoded}"

    def _request(self, method: str, url: str, **kwargs: object) -> httpx.Response:
        if self._client is not None:
            return self._client.request(method, url, **kwargs)  # type: ignore[arg-type]
        with httpx.Client(timeout=kwargs.pop("timeout", self._timeout_seconds)) as client:
            return client.request(method, url, **kwargs)

    # ------------------------------------------------------------------
    # DocumentStorage interface
    # ------------------------------------------------------------------

    def upload(self, path: str, data: bytes, content_type: str) -> None:
        url = self._object_url(path)
        try:
            response = self._request(
                "POST",
                url,
                content=data,
                headers={**self._headers(content_type), "x-upsert": "false"},
                timeout=UPLOAD_TIMEOUT_SECONDS,
            )
        except httpx.HTTPError as exc:
            raise DocumentStorageError(
                "The document could not be stored right now. Please try again."
            ) from exc
        if response.status_code not in (200, 201):
            raise DocumentStorageError(
                "The document could not be stored right now. Please try again."
            )

    def download(self, path: str) -> bytes:
        url = self._object_url(path)
        try:
            response = self._request(
                "GET", url, headers=self._headers(), timeout=UPLOAD_TIMEOUT_SECONDS
            )
        except httpx.HTTPError as exc:
            raise DocumentStorageError(
                "The document could not be read right now. Please try again."
            ) from exc
        if response.status_code == 200:
            return response.content
        if response.status_code == 404:
            raise DocumentStorageError("The stored document file could not be found.")
        raise DocumentStorageError(
            "The document could not be read right now. Please try again."
        )

    def delete(self, path: str) -> None:
        url = self._object_url(path)
        try:
            response = self._request("DELETE", url, headers=self._headers())
        except httpx.HTTPError as exc:
            raise DocumentStorageError(
                "The document could not be removed right now. Please try again."
            ) from exc
        if response.status_code not in (200, 204, 404):
            raise DocumentStorageError(
                "The document could not be removed right now. Please try again."
            )
