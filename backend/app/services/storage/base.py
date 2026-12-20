"""Private document storage abstraction and safe object-path helpers.

Uploaded files are kept in a private storage bucket. The backend is the only
component that reads or writes them (via a server-side key), and storage paths
are never returned by the API. Object paths are generated exclusively from
server-side identifiers and a whitelisted file extension, never from the
student-supplied filename.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

from app.core.errors import DocumentStorageError

MAX_STORAGE_PATH_CHARS = 512
_SAFE_PATH_PATTERN = re.compile(r"^[A-Za-z0-9._\-/]+$")
_SAFE_USER_KEY_PATTERN = re.compile(r"[^A-Za-z0-9_-]")


def build_storage_path(user_id: str, document_id: str, extension: str) -> str:
    """Build an owner-scoped, traversal-proof object path.

    ``<auth user id>/<document id>.<pdf|pptx>``. The filename the student
    uploaded is never used here.
    """
    clean_extension = extension.strip().lower().lstrip(".")
    if clean_extension not in ("pdf", "pptx"):
        raise ValueError("unsupported storage extension")
    clean_document_id = re.sub(r"[^A-Za-z0-9-]", "", document_id)
    if not clean_document_id:
        raise ValueError("document id is required")
    user_key = _SAFE_USER_KEY_PATTERN.sub("", user_id)[:64] or "user"
    path = f"{user_key}/{clean_document_id}.{clean_extension}"
    if not is_safe_storage_path(path):
        raise ValueError("generated storage path is unsafe")
    return path


def is_safe_storage_path(path: str) -> bool:
    if not isinstance(path, str) or not path or len(path) > MAX_STORAGE_PATH_CHARS:
        return False
    if path.startswith("/") or path.endswith("/") or "\\" in path or "\x00" in path:
        return False
    segments = path.split("/")
    if any(segment in ("", ".", "..") for segment in segments):
        return False
    return bool(_SAFE_PATH_PATTERN.fullmatch(path))


class DocumentStorage(ABC):
    """Private binary object storage for study documents."""

    @abstractmethod
    def upload(self, path: str, data: bytes, content_type: str) -> None:
        """Store ``data`` at ``path``. Raises :class:`DocumentStorageError`."""

    @abstractmethod
    def download(self, path: str) -> bytes:
        """Return stored bytes for ``path``. Raises :class:`DocumentStorageError`."""

    @abstractmethod
    def delete(self, path: str) -> None:
        """Remove ``path`` (idempotent). Raises :class:`DocumentStorageError`."""


def ensure_safe_path(path: str) -> None:
    if not is_safe_storage_path(path):
        raise DocumentStorageError("The document storage path is invalid.")
