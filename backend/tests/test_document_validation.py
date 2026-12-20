"""Upload validation and private storage tests (Phase 2.3)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.core.errors import (
    DocumentStorageError,
    DocumentTooLargeError,
    InvalidDocumentError,
    StorageNotConfiguredError,
    UnsupportedDocumentError,
)
from app.services.documents.validation import (
    infer_file_type,
    sanitize_filename,
    validate_file_signature,
    validate_mime_type,
    validate_size,
    validate_upload,
)
from app.services.storage import (
    LocalDocumentStorage,
    SupabaseDocumentStorage,
    build_storage_path,
    create_document_storage,
    is_safe_storage_path,
)
from tests.document_helpers import (
    PDF_MIME,
    PPTX_MIME,
    build_encrypted_pdf_bytes,
    build_image_only_pdf_bytes,
    build_invalid_pptx_zip_bytes,
    build_pdf_bytes,
    build_pptx_bytes,
    make_settings,
)

SAMPLE_PDF = build_pdf_bytes(["Photosynthesis converts light energy into chemical energy."])
SAMPLE_PPTX = build_pptx_bytes([{"title": "Cells", "body": "The nucleus stores DNA."}])


# ---------------------------------------------------------------------------
# File type / filename validation
# ---------------------------------------------------------------------------


class TestFileTypeInference:
    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            ("notes.pdf", "pdf"),
            ("NOTES.PDF", "pdf"),
            ("lecture.pptx", "pptx"),
            ("Lecture.PPTX", "pptx"),
            ("  spaced name.pdf  ", "pdf"),
        ],
    )
    def test_supported_extensions(self, filename: str, expected: str) -> None:
        assert infer_file_type(filename) == expected

    @pytest.mark.parametrize("filename", ["slides.ppt", "SLIDES.PPT", "old.Ppt"])
    def test_legacy_ppt_is_rejected_with_honest_message(self, filename: str) -> None:
        with pytest.raises(UnsupportedDocumentError) as excinfo:
            infer_file_type(filename)
        assert excinfo.value.status_code == 415
        assert ".ppt" in excinfo.value.message
        assert ".pptx" in excinfo.value.message

    @pytest.mark.parametrize(
        "filename",
        ["notes.docx", "notes.txt", "image.png", "archive.zip", "notes.pdf.exe", "notes", "", None],
    )
    def test_unsupported_or_missing_extension(self, filename: str | None) -> None:
        with pytest.raises(UnsupportedDocumentError) as excinfo:
            infer_file_type(filename)
        assert excinfo.value.code == "unsupported_document_type"


class TestFilenameSanitising:
    def test_strips_directories_and_unsafe_characters(self) -> None:
        assert sanitize_filename("C:\\Users\\me\\..\\evil<notes>.pdf", "pdf") == "evilnotes.pdf"
        assert sanitize_filename("../../etc/passwd.pdf", "pdf") == "passwd.pdf"
        assert sanitize_filename("a\x00b\x1fc.pdf", "pdf") == "abc.pdf"

    def test_never_produces_empty_name(self) -> None:
        assert sanitize_filename(None, "pdf") == "document.pdf"
        assert sanitize_filename("...", "pptx") == "document.pptx"
        assert sanitize_filename("<><>", "pdf") == "document.pdf"

    def test_truncates_long_names_but_keeps_extension(self) -> None:
        name = sanitize_filename("a" * 500 + ".pdf", "pdf")
        assert len(name) == 200
        assert name.endswith(".pdf")

    def test_citation_breaking_characters_removed(self) -> None:
        cleaned = sanitize_filename('notes[1], Page 2.pdf', "pdf")
        assert "[" not in cleaned and "]" not in cleaned
        assert cleaned == "notes1, Page 2.pdf"


# ---------------------------------------------------------------------------
# MIME / signature / size validation
# ---------------------------------------------------------------------------


class TestMimeValidation:
    def test_accepts_expected_types_and_parameters(self) -> None:
        assert validate_mime_type("pdf", "application/pdf") == PDF_MIME
        assert validate_mime_type("pdf", "application/pdf; charset=binary") == PDF_MIME
        assert validate_mime_type("pptx", PPTX_MIME) == PPTX_MIME

    @pytest.mark.parametrize("mime", [None, "", "application/octet-stream", "binary/octet-stream"])
    def test_generic_types_are_accepted(self, mime: str | None) -> None:
        assert validate_mime_type("pdf", mime) == PDF_MIME
        assert validate_mime_type("pptx", mime) == PPTX_MIME

    @pytest.mark.parametrize(
        ("file_type", "mime"),
        [
            ("pdf", "image/png"),
            ("pdf", "application/msword"),
            ("pdf", PPTX_MIME),
            ("pptx", PDF_MIME),
            ("pptx", "application/vnd.ms-powerpoint"),
        ],
    )
    def test_contradictory_types_are_rejected(self, file_type: str, mime: str) -> None:
        with pytest.raises(UnsupportedDocumentError):
            validate_mime_type(file_type, mime)


class TestSignatureValidation:
    def test_accepts_real_pdf_and_pptx(self) -> None:
        validate_file_signature("pdf", SAMPLE_PDF)
        validate_file_signature("pptx", SAMPLE_PPTX)

    def test_rejects_pdf_without_magic_header(self) -> None:
        with pytest.raises(InvalidDocumentError):
            validate_file_signature("pdf", b"hello world")

    def test_rejects_empty_file(self) -> None:
        with pytest.raises(InvalidDocumentError):
            validate_file_signature("pdf", b"")

    def test_rejects_pptx_with_wrong_magic(self) -> None:
        with pytest.raises(InvalidDocumentError):
            validate_file_signature("pptx", b"not a zip archive at all")

    def test_rejects_zip_that_is_not_a_pptx(self) -> None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("notes.txt", "hello")
        with pytest.raises(InvalidDocumentError):
            validate_file_signature("pptx", buffer.getvalue())

    def test_rejects_damaged_zip_with_pptx_magic(self) -> None:
        with pytest.raises(InvalidDocumentError):
            validate_file_signature("pptx", b"PK\x03\x04" + b"garbage" * 20)


class TestSizeValidation:
    def test_zero_size_rejected(self) -> None:
        with pytest.raises(InvalidDocumentError):
            validate_size(0, 1024)

    def test_over_limit_rejected(self) -> None:
        with pytest.raises(DocumentTooLargeError) as excinfo:
            validate_size(1025, 1024)
        assert excinfo.value.status_code == 413

    def test_limit_is_inclusive(self) -> None:
        validate_size(1024, 1024)


class TestValidateUpload:
    def test_returns_canonical_tuple(self) -> None:
        file_type, mime, name = validate_upload(
            filename="C:\\tmp\\My Notes.pdf",
            content_type="application/pdf",
            data=SAMPLE_PDF,
            max_bytes=5 * 1024 * 1024,
        )
        assert (file_type, mime, name) == ("pdf", PDF_MIME, "My Notes.pdf")

    def test_pptx_upload(self) -> None:
        file_type, mime, name = validate_upload(
            filename="lecture.pptx",
            content_type="application/octet-stream",
            data=SAMPLE_PPTX,
            max_bytes=5 * 1024 * 1024,
        )
        assert (file_type, mime, name) == ("pptx", PPTX_MIME, "lecture.pptx")

    def test_pdf_extension_with_pptx_bytes_rejected_by_signature(self) -> None:
        with pytest.raises(InvalidDocumentError):
            validate_upload(
                filename="fake.pdf",
                content_type="application/pdf",
                data=SAMPLE_PPTX,
                max_bytes=5 * 1024 * 1024,
            )

    def test_pptx_with_valid_zip_structure_but_garbage_content_passes_upload_validation(self) -> None:
        # Signature checks cannot parse the document; extraction rejects it later.
        file_type, _, _ = validate_upload(
            filename="broken.pptx",
            content_type=PPTX_MIME,
            data=build_invalid_pptx_zip_bytes(),
            max_bytes=5 * 1024 * 1024,
        )
        assert file_type == "pptx"

    def test_generated_real_files_pass(self) -> None:
        validate_upload(
            filename="a.pdf", content_type=PDF_MIME, data=SAMPLE_PDF, max_bytes=10**7
        )
        validate_upload(
            filename="b.pptx", content_type=PPTX_MIME, data=SAMPLE_PPTX, max_bytes=10**7
        )
        validate_upload(
            filename="scan.pdf",
            content_type=PDF_MIME,
            data=build_image_only_pdf_bytes(),
            max_bytes=10**7,
        )
        validate_upload(
            filename="locked.pdf",
            content_type=PDF_MIME,
            data=build_encrypted_pdf_bytes(),
            max_bytes=10**7,
        )


# ---------------------------------------------------------------------------
# Storage paths + local storage
# ---------------------------------------------------------------------------


class TestStoragePaths:
    def test_path_uses_auth_user_and_document_id_never_filename(self) -> None:
        path = build_storage_path("11111111-1111-1111-1111-111111111111", "doc-123", "pdf")
        assert path == "11111111-1111-1111-1111-111111111111/doc-123.pdf"
        assert "secret" not in path

    def test_unsafe_user_key_and_document_id_are_neutralised(self) -> None:
        path = build_storage_path("../../evil user", "doc/../../x", "pptx")
        assert is_safe_storage_path(path)
        assert path.endswith(".pptx")
        assert ".." not in path

    def test_rejects_unsupported_extension_and_empty_id(self) -> None:
        with pytest.raises(ValueError):
            build_storage_path("user", "doc", "exe")
        with pytest.raises(ValueError):
            build_storage_path("user", "///", "pdf")

    @pytest.mark.parametrize(
        "path",
        ["", "/abs/path.pdf", "user/../other.pdf", "user/./a.pdf", "user\\a.pdf", "a//b.pdf", "user/", "a b.pdf"],
    )
    def test_unsafe_paths_rejected(self, path: str) -> None:
        assert not is_safe_storage_path(path)

    def test_valid_paths_accepted(self) -> None:
        assert is_safe_storage_path("user-1/doc_2.pdf")
        assert is_safe_storage_path("user.id/doc-id.pptx")


class TestLocalDocumentStorage:
    def test_round_trip_and_delete(self, tmp_path: Path) -> None:
        storage = LocalDocumentStorage(base_dir=tmp_path, bucket="study-materials")
        path = "user-1/doc-1.pdf"
        storage.upload(path, b"hello", "application/pdf")
        assert storage.download(path) == b"hello"
        assert (tmp_path / "study-materials" / path).is_file()
        storage.delete(path)
        with pytest.raises(DocumentStorageError):
            storage.download(path)
        storage.delete(path)  # idempotent

    def test_traversal_paths_are_rejected(self, tmp_path: Path) -> None:
        storage = LocalDocumentStorage(base_dir=tmp_path, bucket="b")
        for path in ("../escape.pdf", "user/../../escape.pdf", "/etc/passwd"):
            with pytest.raises(DocumentStorageError):
                storage.upload(path, b"x", "application/pdf")
            with pytest.raises(DocumentStorageError):
                storage.download(path)
        assert not (tmp_path / "escape.pdf").exists()

    def test_overwrites_existing_object(self, tmp_path: Path) -> None:
        storage = LocalDocumentStorage(base_dir=tmp_path, bucket="b")
        storage.upload("u/d.pdf", b"one", "application/pdf")
        storage.upload("u/d.pdf", b"two", "application/pdf")
        assert storage.download("u/d.pdf") == b"two"


class TestStorageFactory:
    def test_production_without_supabase_raises_clear_error(self) -> None:
        settings = make_settings(environment="production", supabase_url="", supabase_service_role_key="")
        with pytest.raises(StorageNotConfiguredError) as excinfo:
            create_document_storage(settings)
        assert excinfo.value.status_code == 503

    def test_development_without_supabase_uses_local_storage(self) -> None:
        settings = make_settings(
            environment="development", supabase_url="", supabase_service_role_key="", supabase_storage_bucket="test-bucket"
        )
        storage = create_document_storage(settings)
        assert isinstance(storage, LocalDocumentStorage)

    def test_supabase_settings_select_supabase_storage(self) -> None:
        settings = make_settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-key",
            supabase_storage_bucket="study-materials",
        )
        storage = create_document_storage(settings)
        assert isinstance(storage, SupabaseDocumentStorage)
        # Never leak the server key through repr/str.
        assert "server-only-key" not in repr(storage)


# ---------------------------------------------------------------------------
# Supabase Storage REST client (mocked transport; no live network)
# ---------------------------------------------------------------------------


class RecordingTransport:
    def __init__(self, responses: list[httpx.Response] | None = None, error: Exception | None = None) -> None:
        self.responses = list(responses or [])
        self.error = error
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        if not self.responses:
            raise AssertionError("unexpected extra storage request")
        return self.responses.pop(0)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def build_supabase(transport: RecordingTransport, bucket: str = "study-materials") -> SupabaseDocumentStorage:
    return SupabaseDocumentStorage(
        supabase_url="https://project.supabase.co",
        service_role_key="service-role-secret",
        bucket=bucket,
        client=transport.client(),
    )


class TestSupabaseStorage:
    def test_upload_posts_bytes_with_server_key_and_upsert_false(self) -> None:
        transport = RecordingTransport([httpx.Response(200, json={"Key": "study-materials/u/d.pdf"})])
        storage = build_supabase(transport)
        storage.upload("u-1/d-1.pdf", b"%PDF-data", "application/pdf")
        request = transport.requests[0]
        assert request.method == "POST"
        assert str(request.url) == "https://project.supabase.co/storage/v1/object/study-materials/u-1/d-1.pdf"
        assert request.headers["Authorization"] == "Bearer service-role-secret"
        assert request.headers["apikey"] == "service-role-secret"
        assert request.headers["content-type"] == "application/pdf"
        assert request.headers["x-upsert"] == "false"
        assert request.content == b"%PDF-data"

    def test_download_gets_bytes(self) -> None:
        transport = RecordingTransport([httpx.Response(200, content=b"file-bytes")])
        storage = build_supabase(transport)
        assert storage.download("u-1/d-1.pdf") == b"file-bytes"
        assert transport.requests[0].method == "GET"

    def test_download_missing_maps_to_storage_error(self) -> None:
        storage = build_supabase(RecordingTransport([httpx.Response(404)]))
        with pytest.raises(DocumentStorageError) as excinfo:
            storage.download("u-1/d-1.pdf")
        assert "could not be found" in excinfo.value.message

    def test_delete_treats_404_as_success(self) -> None:
        storage = build_supabase(RecordingTransport([httpx.Response(404)]))
        storage.delete("u-1/d-1.pdf")

    def test_delete_server_failure_raises(self) -> None:
        storage = build_supabase(RecordingTransport([httpx.Response(500)]))
        with pytest.raises(DocumentStorageError):
            storage.delete("u-1/d-1.pdf")

    def test_upload_failure_never_leaks_key_or_body(self) -> None:
        storage = build_supabase(
            RecordingTransport([httpx.Response(500, text="internal service-role-secret echo")])
        )
        with pytest.raises(DocumentStorageError) as excinfo:
            storage.upload("u-1/d-1.pdf", b"confidential", "application/pdf")
        assert excinfo.value.status_code == 502
        assert "service-role-secret" not in excinfo.value.message
        assert "confidential" not in excinfo.value.message

    def test_transport_error_maps_to_storage_error(self) -> None:
        storage = build_supabase(RecordingTransport(error=httpx.ConnectError("boom")))
        with pytest.raises(DocumentStorageError):
            storage.download("u-1/d-1.pdf")

    def test_unsafe_paths_never_reach_network(self) -> None:
        transport = RecordingTransport()
        storage = build_supabase(transport)
        with pytest.raises(DocumentStorageError):
            storage.upload("../escape.pdf", b"x", "application/pdf")
        assert transport.requests == []

    def test_rejects_missing_configuration(self) -> None:
        with pytest.raises(StorageNotConfiguredError):
            SupabaseDocumentStorage(supabase_url="", service_role_key="key", bucket="b")
        with pytest.raises(StorageNotConfiguredError):
            SupabaseDocumentStorage(supabase_url="https://x", service_role_key="", bucket="b")
        with pytest.raises(StorageNotConfiguredError):
            SupabaseDocumentStorage(supabase_url="https://x", service_role_key="key", bucket=" ")

    def test_upload_and_delete_accept_success_statuses(self) -> None:
        transport = RecordingTransport(
            [httpx.Response(201), httpx.Response(200), httpx.Response(204)]
        )
        storage = build_supabase(transport)
        storage.upload("u/d.pdf", b"x", "application/pdf")
        storage.delete("u/d.pdf")
        storage.delete("u/d.pdf")
        assert [r.method for r in transport.requests] == ["POST", "DELETE", "DELETE"]

    def test_bucket_name_is_url_encoded(self) -> None:
        transport = RecordingTransport([httpx.Response(200, content=b"x")])
        storage = build_supabase(transport, bucket="my bucket")
        storage.download("u/d.pdf")
        assert "/object/my%20bucket/u/d.pdf" in str(transport.requests[0].url)

    def test_instance_can_be_created_without_injected_client(self) -> None:
        # Constructing the real client must not perform any network I/O.
        storage = SupabaseDocumentStorage(
            supabase_url="https://project.supabase.co/",
            service_role_key="key",
            bucket="study-materials",
        )
        assert storage is not None
