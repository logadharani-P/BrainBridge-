"""HTTP API tests for study documents (upload, lifecycle, ownership, auth)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_ai_provider, get_document_storage, get_embedding_provider
from app.core.errors import EmbeddingProviderNotConfiguredError, StorageNotConfiguredError
from app.models.document import Document, DocumentChunk
from app.services.storage import LocalDocumentStorage
from tests.conftest import build_client
from tests.document_helpers import (
    PDF_MIME,
    PPTX_MIME,
    FakeEmbeddingProvider,
    ScriptedAIProvider,
    build_pdf_bytes,
    build_pptx_bytes,
    make_settings,
    override_document_deps,
    seed_profile,
)

VALID_PDF = build_pdf_bytes(
    ["Photosynthesis converts light energy into chemical energy inside chloroplasts."],
    toc=[(1, "Photosynthesis")],
)
VALID_PPTX = build_pptx_bytes(
    [{"title": "Cell Structure", "body": "The nucleus stores DNA and mitochondria make ATP."}]
)


class DocumentApi:
    """Small wrapper bundling a TestClient with its fakes/storage."""

    def __init__(
        self,
        client: TestClient,
        storage: LocalDocumentStorage,
        embedding: FakeEmbeddingProvider,
        factory: sessionmaker[Session],
    ) -> None:
        self.client = client
        self.storage = storage
        self.embedding = embedding
        self.factory = factory

    def upload(
        self,
        *,
        filename: str = "biology.pdf",
        data: bytes = VALID_PDF,
        content_type: str = PDF_MIME,
        headers: dict[str, str] | None = None,
    ) -> Any:
        return self.client.post(
            "/api/v1/documents",
            files={"file": (filename, data, content_type)},
            headers=headers,
        )


@pytest.fixture()
def api(
    session_factory: sessionmaker[Session],
    tmp_path: Path,
    student_a: Any,
) -> DocumentApi:
    storage = LocalDocumentStorage(base_dir=tmp_path, bucket="study-materials")
    embedding = FakeEmbeddingProvider()
    settings = make_settings(
        document_max_size_mb=1,
        document_chunk_size=400,
        document_chunk_overlap=40,
    )
    client = build_client(session_factory, student_a)
    override_document_deps(client, storage=storage, embedding_provider=embedding, settings=settings)
    return DocumentApi(client, storage, embedding, session_factory)


@pytest.fixture()
def other_api(
    session_factory: sessionmaker[Session],
    tmp_path: Path,
    student_b: Any,
    api: DocumentApi,
) -> DocumentApi:
    client = build_client(session_factory, student_b)
    settings = make_settings(document_max_size_mb=1, document_chunk_size=400, document_chunk_overlap=40)
    override_document_deps(client, storage=api.storage, embedding_provider=api.embedding, settings=settings)
    return DocumentApi(client, api.storage, api.embedding, session_factory)


def response_error(response: Any) -> dict[str, Any]:
    return response.json()["error"]


# ---------------------------------------------------------------------------
# Authentication and OpenAPI
# ---------------------------------------------------------------------------


class TestDocumentsAuth:
    @pytest.mark.parametrize(
        ("method", "path", "body"),
        [
            ("GET", "/api/v1/documents", None),
            ("GET", "/api/v1/documents/some-id", None),
            ("GET", "/api/v1/documents/some-id/status", None),
            ("GET", "/api/v1/documents/some-id/content", None),
            ("POST", "/api/v1/documents/some-id/retry", None),
            ("DELETE", "/api/v1/documents/some-id", None),
            ("POST", "/api/v1/documents/qa", {"question": "What is photosynthesis?", "document_ids": ["x"]}),
            ("POST", "/api/v1/documents/some-id/summaries", {"summary_type": "short"}),
            ("GET", "/api/v1/documents/some-id/summaries", None),
            ("POST", "/api/v1/documents/some-id/flashcards", {}),
            ("GET", "/api/v1/documents/some-id/flashcards", None),
            ("POST", "/api/v1/documents/some-id/practice-questions", {}),
            ("GET", "/api/v1/documents/some-id/practice-questions", None),
            ("POST", "/api/v1/documents/some-id/practice-questions/submit", {"answers": [{"question_id": "q", "answer": "a"}]}),
        ],
    )
    def test_every_document_endpoint_requires_authentication(
        self, anonymous_client: TestClient, method: str, path: str, body: dict[str, Any] | None
    ) -> None:
        response = anonymous_client.request(method, path, json=body)
        assert response.status_code == 401
        assert response_error(response)["code"] == "not_authenticated"

    def test_upload_requires_authentication(self, anonymous_client: TestClient) -> None:
        response = anonymous_client.post(
            "/api/v1/documents", files={"file": ("biology.pdf", VALID_PDF, PDF_MIME)}
        )
        assert response.status_code == 401

    def test_openapi_lists_document_routes(self) -> None:
        from app.main import create_app

        schema = create_app().openapi()
        paths = schema["paths"]
        for path in [
            "/api/v1/documents",
            "/api/v1/documents/qa",
            "/api/v1/documents/{document_id}",
            "/api/v1/documents/{document_id}/status",
            "/api/v1/documents/{document_id}/content",
            "/api/v1/documents/{document_id}/retry",
            "/api/v1/documents/{document_id}/summaries",
            "/api/v1/documents/{document_id}/summaries/{summary_id}",
            "/api/v1/documents/{document_id}/summaries/{summary_id}/regenerate",
            "/api/v1/documents/{document_id}/flashcards",
            "/api/v1/documents/{document_id}/flashcards/{flashcard_id}",
            "/api/v1/documents/{document_id}/practice-questions",
            "/api/v1/documents/{document_id}/practice-questions/submit",
            "/api/v1/documents/{document_id}/practice-questions/{question_id}",
        ]:
            assert path in paths, path


# ---------------------------------------------------------------------------
# Upload + lifecycle
# ---------------------------------------------------------------------------


class TestDocumentUploadApi:
    def test_upload_pdf_returns_queued_then_processes_to_ready(self, api: DocumentApi) -> None:
        response = api.upload()
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["status"] == "queued"
        assert body["filename"] == "biology.pdf"
        assert body["file_type"] == "pdf"
        assert body["page_count"] is None
        # Internal fields are never exposed.
        assert "storage_path" not in body and "sha256" not in body
        assert "study-materials" not in response.text

        doc_id = body["id"]
        detail = api.client.get(f"/api/v1/documents/{doc_id}")
        assert detail.status_code == 200
        doc = detail.json()
        assert doc["status"] == "ready", doc.get("error_message")
        assert doc["page_count"] == 1
        assert doc["chunk_count"] == 1
        assert doc["embedding_model"] == "fake-embedding-model"
        assert doc["embedding_dimension"] == 768
        assert doc["processed_at"] is not None

        status = api.client.get(f"/api/v1/documents/{doc_id}/status")
        assert status.status_code == 200
        assert status.json()["status"] == "ready"
        assert status.json()["chunk_count"] == 1

    def test_upload_pptx_ready_with_slide_count(self, api: DocumentApi) -> None:
        response = api.upload(filename="cells.pptx", data=VALID_PPTX, content_type=PPTX_MIME)
        assert response.status_code == 201, response.text
        doc_id = response.json()["id"]
        doc = api.client.get(f"/api/v1/documents/{doc_id}").json()
        assert doc["status"] == "ready", doc.get("error_message")
        assert doc["file_type"] == "pptx"
        assert doc["slide_count"] == 1
        assert doc["page_count"] is None

    def test_upload_accepts_generic_content_type(self, api: DocumentApi) -> None:
        response = api.upload(content_type="application/octet-stream")
        assert response.status_code == 201, response.text
        assert response.json()["mime_type"] == PDF_MIME

    def test_upload_without_filename_rejected(self, api: DocumentApi) -> None:
        response = api.upload(filename="biology.docx")
        assert response.status_code == 415
        assert response_error(response)["code"] == "unsupported_document_type"

    def test_legacy_ppt_rejected_with_honest_message(self, api: DocumentApi) -> None:
        response = api.upload(filename="old-slides.ppt", content_type="application/vnd.ms-powerpoint")
        assert response.status_code == 415
        assert ".ppt" in response_error(response)["message"]

    def test_mime_mismatch_rejected(self, api: DocumentApi) -> None:
        response = api.upload(content_type="image/png")
        assert response.status_code == 415

    def test_fake_pdf_bytes_rejected_before_storage(self, api: DocumentApi) -> None:
        response = api.upload(data=b"not a pdf at all")
        assert response.status_code == 422
        assert response_error(response)["code"] == "invalid_document"
        assert api.embedding.calls == []

    def test_empty_file_rejected(self, api: DocumentApi) -> None:
        response = api.upload(data=b"")
        assert response.status_code == 422

    def test_oversize_file_rejected_with_413(self, api: DocumentApi) -> None:
        big = VALID_PDF + b"%" * (1024 * 1024)
        response = api.upload(data=big)
        assert response.status_code == 413
        assert response_error(response)["code"] == "document_too_large"
        with api.factory() as db:
            assert db.scalar(select(func.count(Document.id))) == 0

    def test_duplicate_upload_returns_409(self, api: DocumentApi) -> None:
        assert api.upload().status_code == 201
        duplicate = api.upload(filename="copy-of-biology.pdf")
        assert duplicate.status_code == 409
        assert response_error(duplicate)["code"] == "duplicate_document"
        with api.factory() as db:
            assert db.scalar(select(func.count(Document.id))) == 1

    def test_upload_requires_configured_embeddings(self, api: DocumentApi) -> None:
        def _raise() -> Any:
            raise EmbeddingProviderNotConfiguredError()

        api.client.app.dependency_overrides[get_embedding_provider] = _raise  # type: ignore[attr-defined]
        response = api.upload()
        assert response.status_code == 503
        assert response_error(response)["code"] == "embeddings_not_configured"
        with api.factory() as db:
            assert db.scalar(select(func.count(Document.id))) == 0

    def test_upload_requires_configured_storage(self, api: DocumentApi) -> None:
        def _raise() -> Any:
            raise StorageNotConfiguredError()

        api.client.app.dependency_overrides[get_document_storage] = _raise  # type: ignore[attr-defined]
        response = api.upload()
        assert response.status_code == 503
        assert response_error(response)["code"] == "storage_not_configured"

    def test_corrupt_pdf_upload_succeeds_then_status_reports_failed(self, api: DocumentApi) -> None:
        response = api.upload(data=b"%PDF-1.7 this body is corrupt")
        assert response.status_code == 201
        doc = api.client.get(f"/api/v1/documents/{response.json()['id']}").json()
        assert doc["status"] == "failed"
        assert doc["error_code"] == "invalid_document"
        assert "damaged or corrupted" in doc["error_message"]
        assert doc["chunk_count"] == 0
        assert "Traceback" not in doc["error_message"]

    def test_image_only_pdf_reports_ocr_limitation(self, api: DocumentApi) -> None:
        from tests.document_helpers import build_image_only_pdf_bytes

        response = api.upload(filename="scan.pdf", data=build_image_only_pdf_bytes())
        assert response.status_code == 201
        doc = api.client.get(f"/api/v1/documents/{response.json()['id']}").json()
        assert doc["status"] == "failed"
        assert "OCR is not supported" in doc["error_message"]

    def test_password_protected_pdf_fails_clearly(self, api: DocumentApi) -> None:
        from tests.document_helpers import build_encrypted_pdf_bytes

        response = api.upload(filename="locked.pdf", data=build_encrypted_pdf_bytes())
        assert response.status_code == 201
        doc = api.client.get(f"/api/v1/documents/{response.json()['id']}").json()
        assert doc["status"] == "failed"
        assert "password-protected" in doc["error_message"]


class TestDocumentReadApi:
    def test_list_pagination_and_status_filter(self, api: DocumentApi) -> None:
        docs = [api.upload(filename=f"notes-{i}.pdf", data=build_pdf_bytes([f"Study notes about topic {i} in biology."])) for i in range(3)]
        ids = {r.json()["id"] for r in docs}
        page1 = api.client.get("/api/v1/documents", params={"limit": 2, "offset": 0})
        assert page1.status_code == 200
        body = page1.json()
        assert body["total"] == 3 and body["limit"] == 2 and body["offset"] == 0
        assert len(body["items"]) == 2
        page2 = api.client.get("/api/v1/documents", params={"limit": 2, "offset": 2}).json()
        assert len(page2["items"]) == 1
        assert {item["id"] for item in body["items"] + page2["items"]} == ids
        for item in body["items"] + page2["items"]:
            assert "storage_path" not in item and "sha256" not in item

        ready = api.client.get("/api/v1/documents", params={"status": "ready"}).json()
        assert ready["total"] == 3
        failed = api.client.get("/api/v1/documents", params={"status": "failed"}).json()
        assert failed["total"] == 0

    def test_list_rejects_invalid_status_and_pagination(self, api: DocumentApi) -> None:
        assert api.client.get("/api/v1/documents", params={"status": "bogus"}).status_code == 422
        assert api.client.get("/api/v1/documents", params={"limit": 0}).status_code == 422
        assert api.client.get("/api/v1/documents", params={"limit": 500}).status_code == 422
        assert api.client.get("/api/v1/documents", params={"offset": -1}).status_code == 422

    def test_content_preview_paginates_chunks(self, api: DocumentApi) -> None:
        long_pdf = build_pdf_bytes(
            [" ".join(f"Fact number {i} describes an important biological process." for i in range(12))]
        )
        doc_id = api.upload(filename="long.pdf", data=long_pdf).json()["id"]
        doc = api.client.get(f"/api/v1/documents/{doc_id}").json()
        assert doc["status"] == "ready", doc.get("error_message")
        assert doc["chunk_count"] > 1

        full = api.client.get(f"/api/v1/documents/{doc_id}/content")
        assert full.status_code == 200
        payload = full.json()
        assert payload["total_chunks"] == doc["chunk_count"] == len(payload["chunks"])
        assert payload["filename"] == "long.pdf"
        assert [c["chunk_index"] for c in payload["chunks"]] == list(range(doc["chunk_count"]))
        assert all(c["page_number"] == 1 for c in payload["chunks"])
        assert all(c["token_count"] > 0 for c in payload["chunks"])
        assert "embedding" not in payload["chunks"][0]

        page = api.client.get(f"/api/v1/documents/{doc_id}/content", params={"limit": 1, "offset": 1}).json()
        assert len(page["chunks"]) == 1
        assert page["chunks"][0]["chunk_index"] == 1
        assert page["limit"] == 1 and page["offset"] == 1

    def test_content_preview_not_ready_returns_409(self, api: DocumentApi) -> None:
        # A document whose processing fails stays non-ready.
        doc_id = api.upload(data=b"%PDF-1.7 corrupt body").json()["id"]
        response = api.client.get(f"/api/v1/documents/{doc_id}/content")
        assert response.status_code == 409
        assert response_error(response)["code"] == "document_not_ready"

    def test_unknown_document_returns_404(self, api: DocumentApi) -> None:
        for path in ["/api/v1/documents/nope", "/api/v1/documents/nope/status", "/api/v1/documents/nope/content"]:
            response = api.client.get(path)
            assert response.status_code == 404
        assert api.client.delete("/api/v1/documents/nope").status_code == 404


class TestDocumentRetryAndDeleteApi:
    def test_retry_failed_document_after_file_is_replaced(self, api: DocumentApi) -> None:
        response = api.upload(filename="retry.pdf", data=b"%PDF-1.7 corrupt body")
        doc_id = response.json()["id"]
        doc = api.client.get(f"/api/v1/documents/{doc_id}").json()
        assert doc["status"] == "failed"
        with api.factory() as db:
            storage_path = db.get(Document, doc_id).storage_path
        # Simulate the stored upload becoming processable (e.g. storage repair).
        api.storage.upload(storage_path, VALID_PDF, PDF_MIME)

        retry = api.client.post(f"/api/v1/documents/{doc_id}/retry")
        assert retry.status_code == 202, retry.text
        assert retry.json()["status"] == "queued"
        after = api.client.get(f"/api/v1/documents/{doc_id}").json()
        assert after["status"] == "ready", after.get("error_message")
        assert after["error_code"] is None
        assert after["chunk_count"] == 1
        assert after["processed_at"] is not None

    def test_retry_rejected_for_ready_document(self, api: DocumentApi) -> None:
        doc_id = api.upload().json()["id"]
        response = api.client.post(f"/api/v1/documents/{doc_id}/retry")
        assert response.status_code == 409
        assert response_error(response)["code"] == "document_not_failed"

    def test_retry_that_fails_again_reports_failed_without_duplicates(self, api: DocumentApi) -> None:
        doc_id = api.upload(data=b"%PDF-1.7 corrupt body").json()["id"]
        assert api.client.post(f"/api/v1/documents/{doc_id}/retry").status_code == 202
        doc = api.client.get(f"/api/v1/documents/{doc_id}").json()
        assert doc["status"] == "failed"
        with api.factory() as db:
            assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)) == 0

    def test_delete_removes_document_file_and_study_material(self, api: DocumentApi) -> None:
        doc_id = api.upload().json()["id"]
        with api.factory() as db:
            storage_path = db.get(Document, doc_id).storage_path
        stored_file = api.storage._root / storage_path
        assert stored_file.exists()

        delete = api.client.delete(f"/api/v1/documents/{doc_id}")
        assert delete.status_code == 204
        assert delete.content == b""
        assert not stored_file.exists()
        assert api.client.get(f"/api/v1/documents/{doc_id}").status_code == 404
        with api.factory() as db:
            assert db.get(Document, doc_id) is None
            assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)) == 0


class TestCrossUserDocumentIsolation:
    def test_other_student_cannot_see_or_touch_document(self, api: DocumentApi, other_api: DocumentApi) -> None:
        doc_id = api.upload().json()["id"]
        with api.factory() as db:
            storage_path = db.get(Document, doc_id).storage_path
            assert db.get(Document, doc_id) is not None

        # List is scoped to the owner.
        other_list = other_api.client.get("/api/v1/documents").json()
        assert other_list["total"] == 0 and other_list["items"] == []
        own_list = api.client.get("/api/v1/documents").json()
        assert own_list["total"] == 1

        assert other_api.client.get(f"/api/v1/documents/{doc_id}").status_code == 404
        assert other_api.client.get(f"/api/v1/documents/{doc_id}/status").status_code == 404
        assert other_api.client.get(f"/api/v1/documents/{doc_id}/content").status_code == 404
        assert other_api.client.post(f"/api/v1/documents/{doc_id}/retry").status_code == 404
        for response in [other_api.client.delete(f"/api/v1/documents/{doc_id}")]:
            assert response.status_code == 404
            assert response_error(response)["code"] == "document_not_found"

        # The owner's document and stored file are untouched.
        with api.factory() as db:
            assert db.get(Document, doc_id) is not None
        assert api.storage.download(storage_path) == VALID_PDF
        assert api.client.get(f"/api/v1/documents/{doc_id}").json()["status"] == "ready"

    def test_other_student_cannot_use_document_for_study_material_or_qa(
        self, api: DocumentApi, other_api: DocumentApi
    ) -> None:
        doc_id = api.upload().json()["id"]
        provider = ScriptedAIProvider()
        other_api.client.app.dependency_overrides[get_ai_provider] = lambda: provider  # type: ignore[attr-defined]

        qa = other_api.client.post(
            "/api/v1/documents/qa",
            json={"question": "What is photosynthesis?", "document_ids": [doc_id]},
        )
        assert qa.status_code == 404
        assert provider.requests == [] and provider.structured_requests == []

        summary = other_api.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert summary.status_code == 404
        flashcards = other_api.client.post(f"/api/v1/documents/{doc_id}/flashcards", json={"count": 2})
        assert flashcards.status_code == 404
        practice = other_api.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 2}
        )
        assert practice.status_code == 404
        assert other_api.client.get(f"/api/v1/documents/{doc_id}/summaries").status_code == 404
        assert other_api.client.get(f"/api/v1/documents/{doc_id}/flashcards").status_code == 404
        assert other_api.client.get(f"/api/v1/documents/{doc_id}/practice-questions").status_code == 404
        assert provider.structured_requests == [] and provider.requests == []

    def test_same_file_can_be_uploaded_by_two_students_and_processed_separately(
        self, api: DocumentApi, other_api: DocumentApi
    ) -> None:
        first = api.upload()
        second = other_api.upload()
        assert first.status_code == 201 and second.status_code == 201
        assert first.json()["id"] != second.json()["id"]
        with api.factory() as db:
            assert db.scalar(select(func.count(Document.id))) == 2
            for doc_id in (first.json()["id"], second.json()["id"]):
                assert db.get(Document, doc_id).status == "ready"

    def test_owner_cannot_use_other_users_document_id_in_mix(
        self, api: DocumentApi, other_api: DocumentApi
    ) -> None:
        own_id = api.upload().json()["id"]
        foreign_id = other_api.upload(filename="other.pdf", data=build_pdf_bytes(["Other student notes about stars."])).json()["id"]
        provider = ScriptedAIProvider()
        api.client.app.dependency_overrides[get_ai_provider] = lambda: provider  # type: ignore[attr-defined]
        response = api.client.post(
            "/api/v1/documents/qa",
            json={"question": "What is in my notes?", "document_ids": [own_id, foreign_id]},
        )
        assert response.status_code == 404
        assert response_error(response)["code"] == "document_not_found"
        assert provider.requests == []
        # No chunk content from either document leaks in the error payload.
        assert "stars" not in response.text.lower()
