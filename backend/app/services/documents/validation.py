"""Upload validation for study documents (extension, MIME type, signature)."""

from __future__ import annotations

import io
import unicodedata
import zipfile
from pathlib import Path

from app.core.errors import (
    DocumentTooLargeError,
    InvalidDocumentError,
    UnsupportedDocumentError,
)

MAX_FILENAME_CHARS = 200
SUPPORTED_EXTENSIONS: dict[str, str] = {".pdf": "pdf", ".pptx": "pptx"}

_EXPECTED_MIME_TYPES: dict[str, tuple[str, set[str]]] = {
    "pdf": ("application/pdf", {"application/pdf", "application/x-pdf"}),
    "pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        {
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/vnd.ms-powerpoint.presentation.macroenabled.12",
        },
    ),
}
_GENERIC_MIME_TYPES = {"", "application/octet-stream", "binary/octet-stream"}

PPTX_CONTENT_TYPE = _EXPECTED_MIME_TYPES["pptx"][0]
PDF_CONTENT_TYPE = _EXPECTED_MIME_TYPES["pdf"][0]


def sanitize_filename(raw: str | None, file_type: str) -> str:
    """Return a safe display name for citations and lists.

    Path components, control characters and angle brackets are removed so the
    name can never be interpreted as a path or inject citation markers.
    """
    fallback = f"document.{file_type}"
    if not raw:
        return fallback
    name = raw.replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    cleaned_chars: list[str] = []
    for char in name:
        if ord(char) < 32 or ord(char) == 127 or char in '<>:"|?*[]':
            continue
        cleaned_chars.append(char)
    cleaned = "".join(cleaned_chars).strip().strip(".")
    if not cleaned:
        return fallback
    if len(cleaned) > MAX_FILENAME_CHARS:
        stem, dot, suffix = cleaned.rpartition(".")
        if dot and len(suffix) <= 10:
            cleaned = f"{stem[: MAX_FILENAME_CHARS - len(suffix) - 1]}.{suffix}"
        else:
            cleaned = cleaned[:MAX_FILENAME_CHARS]
    return cleaned or fallback


def infer_file_type(filename: str | None) -> str:
    """Resolve ``pdf`` or ``pptx`` from the filename, rejecting everything else."""
    if not filename or not filename.strip():
        raise UnsupportedDocumentError("Choose a PDF or PPTX file to upload.")
    suffix = Path(filename.strip()).suffix.lower()
    if suffix == ".ppt":
        raise UnsupportedDocumentError(
            "Legacy .ppt files are not supported. Save the presentation as .pptx and "
            "upload it again."
        )
    file_type = SUPPORTED_EXTENSIONS.get(suffix)
    if file_type is None:
        raise UnsupportedDocumentError()
    return file_type


def _normalise_mime(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.split(";", 1)[0].strip().lower()


def validate_mime_type(file_type: str, raw_mime: str | None) -> str:
    """Validate the declared MIME type against the extension.

    Generic ``application/octet-stream``/empty values are accepted (some HTTP
    clients do not know the exact type) as long as the file signature and
    parser validation also pass. A contradictory MIME type (for example
    ``image/png`` for a ``.pdf``) is rejected.
    """
    normalised = _normalise_mime(raw_mime)
    canonical, allowed = _EXPECTED_MIME_TYPES[file_type]
    if normalised in _GENERIC_MIME_TYPES:
        return canonical
    if normalised in allowed:
        return canonical
    raise UnsupportedDocumentError(
        "The file's content type does not match its extension. Upload a valid PDF or "
        "PPTX file."
    )


def validate_file_signature(file_type: str, data: bytes) -> None:
    """Check the binary signature before the file is stored or parsed."""
    if not data:
        raise InvalidDocumentError("The uploaded file is empty.")
    if file_type == "pdf":
        if not data.startswith(b"%PDF-"):
            raise InvalidDocumentError(
                "This file is not a valid PDF document (missing PDF signature)."
            )
        return
    if file_type == "pptx":
        if not data.startswith(b"PK\x03\x04"):
            raise InvalidDocumentError(
                "This file is not a valid PPTX presentation (invalid archive signature)."
            )
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
        except (zipfile.BadZipFile, OSError) as exc:
            raise InvalidDocumentError(
                "This file is not a valid PPTX presentation (damaged archive)."
            ) from exc
        if "ppt/presentation.xml" not in names or "[Content_Types].xml" not in names:
            raise InvalidDocumentError(
                "This file is not a valid PPTX presentation (missing presentation data)."
            )
        return
    raise UnsupportedDocumentError()


def validate_size(size: int, max_bytes: int) -> None:
    if size <= 0:
        raise InvalidDocumentError("The uploaded file is empty.")
    if size > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise DocumentTooLargeError(
            f"The file is larger than the {limit_mb} MB upload limit."
        )


def validate_upload(
    *,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    max_bytes: int,
) -> tuple[str, str, str]:
    """Run every upload check and return ``(file_type, mime_type, safe_filename)``."""
    file_type = infer_file_type(filename)
    mime_type = validate_mime_type(file_type, content_type)
    validate_size(len(data), max_bytes)
    validate_file_signature(file_type, data)
    return file_type, mime_type, sanitize_filename(filename, file_type)
