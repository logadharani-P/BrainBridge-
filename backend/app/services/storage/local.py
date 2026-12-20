"""Local filesystem storage used for development and tests.

The production path is Supabase private Storage; this fallback is only active
when Supabase Storage credentials are absent and the environment is not
production. Files are written below a single root directory with a verified
path containment check.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from app.core.errors import DocumentStorageError
from app.services.storage.base import DocumentStorage, ensure_safe_path


class LocalDocumentStorage(DocumentStorage):
    def __init__(self, *, base_dir: Path, bucket: str) -> None:
        self._root = (base_dir / bucket).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, path: str) -> Path:
        ensure_safe_path(path)
        candidate = (self._root / path).resolve()
        if candidate != self._root and self._root not in candidate.parents:
            raise DocumentStorageError("The document storage path is invalid.")
        return candidate

    def upload(self, path: str, data: bytes, content_type: str) -> None:
        target = self._resolve(path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handle, temp_name = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
            try:
                with os.fdopen(handle, "wb") as temp_file:
                    temp_file.write(data)
                os.replace(temp_name, target)
            finally:
                if os.path.exists(temp_name):
                    os.unlink(temp_name)
        except OSError as exc:
            raise DocumentStorageError(
                "The document could not be stored right now. Please try again."
            ) from exc

    def download(self, path: str) -> bytes:
        target = self._resolve(path)
        try:
            return target.read_bytes()
        except FileNotFoundError as exc:
            raise DocumentStorageError(
                "The stored document file could not be found."
            ) from exc
        except OSError as exc:
            raise DocumentStorageError(
                "The document could not be read right now. Please try again."
            ) from exc

    def delete(self, path: str) -> None:
        target = self._resolve(path)
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise DocumentStorageError(
                "The document could not be removed right now. Please try again."
            ) from exc
