"""Document service + background processing pipeline tests (service level)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import (
    AIProviderRateLimitError,
    DocumentNotFailedError,
    DocumentNotReadyError,
    DocumentStorageError,
    DocumentTooLargeError,
    DuplicateDocumentError,
    InvalidDocumentError,
    NotFoundError,
    UnsupportedDocumentError,
)
from app.models.document import Document, DocumentChunk
from app.services.documents.processor import process_document
from app.services.documents.service import DocumentService
from app.services.storage import DocumentStorage, LocalDocumentStorage
from tests.document_helpers import (
    PDF_MIME,
    PPTX_MIME,
    FakeEmbeddingProvider,
    build_encrypted_pdf_bytes,
    build_image_only_pdf_bytes,
    build_invalid_pptx_zip_bytes,
    build_pdf_bytes,
    build_pptx_bytes,
    make_settings,
    seed_profile,
)

USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"

PDF_BYTES = build_pdf_bytes(
    [
        (
            "Photosynthesis converts light energy into chemical energy in plants. "
            "It takes place in the chloroplasts of plant cells. "
        )
        * 3,
        (
            "Cellular respiration releases energy from glucose in the mitochondria. "
            "It produces ATP that cells use for energy. "
        )
        * 3,
    ],
    toc=[(1, "Photosynthesis"), (2, "Respiration")],
)
PPTX_BYTES = build_pptx_bytes(
    [
        {"title": "Cell Structure", "body": "The nucleus stores DNA. Mitochondria produce ATP."},
        {"title": "Osmosis", "body": "Water moves across a semi-permeable membrane."},
    ]
)


def pipeline_settings(**overrides: object):
    base: dict[str, object] = {
        "document_chunk_size": 400,
        "document_chunk_overlap": 40,
        "document_max_size_mb": 1,
    }
    base.update(overrides)
    return make_settings(**base)


def make_storage(tmp_path: Path) -> LocalDocumentStorage:
    return LocalDocumentStorage(base_dir=tmp_path, bucket="study-materials")


def upload(
    db: Session,
    storage: DocumentStorage,
    *,
    user_id: str = USER_ID,
    filename: str = "biology.pdf",
    content_type: str = PDF_MIME,
    data: bytes = PDF_BYTES,
    settings=None,
) -> Document:
    profile = seed_profile(db, user_id, email=f"{user_id[:8]}@example.edu")
    service = DocumentService(db, settings or pipeline_settings())
    return service.create_document(
        profile_id=profile.id,
        user_id=user_id,
        filename=filename,
        content_type=content_type,
        data=data,
        storage=storage,
    )


def run_pipeline(
    document_id: str,
    session_factory: sessionmaker[Session],
    storage: DocumentStorage,
    embedding: FakeEmbeddingProvider | None = None,
    settings=None,
) -> None:
    process_document(
        document_id,
        session_factory=session_factory,
        storage=storage,
        embedding_provider=embedding or FakeEmbeddingProvider(),
        settings=settings or pipeline_settings(),
    )


# ---------------------------------------------------------------------------
# Upload / validation through the service
# ---------------------------------------------------------------------------


class TestUploadService:
    def test_upload_stores_file_and_queues_document(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
            profile_id = doc.profile_id
            assert doc.status == "queued"
            assert doc.filename == "biology.pdf"
            assert doc.file_type == "pdf"
            assert doc.mime_type == PDF_MIME
            assert doc.file_size_bytes == len(PDF_BYTES)
            assert doc.chunk_count == 0
            assert doc.storage_path == f"{USER_ID}/{doc_id}.pdf"
            assert "biology" not in doc.storage_path

        stored = tmp_path / "study-materials" / USER_ID / f"{doc_id}.pdf"
        assert stored.is_file()
        assert stored.read_bytes() == PDF_BYTES
        with session_factory() as db:
            assert db.get(Document, doc_id).profile_id == profile_id

    def test_storage_path_never_uses_uploaded_filename(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage, filename="../../secret project notes.pdf", content_type=PDF_MIME)
            assert doc.filename == "secret project notes.pdf"
            assert "secret" not in doc.storage_path
            assert doc.storage_path.startswith(f"{USER_ID}/")

    def test_duplicate_upload_is_rejected_without_storing_again(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            first = upload(db, storage)
            with pytest.raises(DuplicateDocumentError) as excinfo:
                upload(db, storage, filename="renamed-copy.pdf")
            assert excinfo.value.status_code == 409
            assert db.scalar(select(func.count(Document.id))) == 1
            folder = tmp_path / "study-materials" / USER_ID
            assert [p.name for p in folder.iterdir()] == [f"{first.id}.pdf"]

    def test_same_file_can_be_uploaded_by_another_student(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            upload(db, storage)
            other = upload(db, storage, user_id=OTHER_USER_ID, filename="biology.pdf")
            assert other.profile_id != ""
            assert db.scalar(select(func.count(Document.id))) == 2

    def test_unsupported_and_invalid_uploads_leave_nothing_stored(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            with pytest.raises(UnsupportedDocumentError):
                upload(db, storage, filename="lecture.ppt")
            with pytest.raises(UnsupportedDocumentError):
                upload(db, storage, filename="notes.docx")
            with pytest.raises(UnsupportedDocumentError):
                upload(db, storage, filename="notes.pdf", content_type="image/png")
            with pytest.raises(InvalidDocumentError):
                upload(db, storage, filename="broken.pdf", data=b"not actually a pdf")
            with pytest.raises(InvalidDocumentError):
                upload(db, storage, filename="broken.pptx", content_type=PPTX_MIME, data=b"not a pptx")
            with pytest.raises(InvalidDocumentError):
                upload(db, storage, filename="empty.pdf", data=b"")
            assert db.scalar(select(func.count(Document.id))) == 0
        user_dir = tmp_path / "study-materials" / USER_ID
        assert not user_dir.exists() or list(user_dir.glob("*")) == []

    def test_oversize_upload_is_rejected(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        settings = pipeline_settings(document_max_size_mb=1)
        big = PDF_BYTES + b"%" * (1024 * 1024)
        with session_factory() as db:
            with pytest.raises(DocumentTooLargeError) as excinfo:
                upload(db, storage, data=big, settings=settings)
            assert excinfo.value.status_code == 413
            assert db.scalar(select(func.count(Document.id))) == 0

    def test_pptx_upload_uses_pptx_path(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage, filename="Cells.pptx", content_type=PPTX_MIME, data=PPTX_BYTES)
            assert doc.file_type == "pptx"
            assert doc.mime_type == PPTX_MIME
            assert doc.storage_path.endswith(".pptx")


# ---------------------------------------------------------------------------
# Pipeline success paths
# ---------------------------------------------------------------------------


class TestProcessingPipeline:
    def test_pdf_processing_reaches_ready_with_embedded_chunks(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        embedding = FakeEmbeddingProvider()
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage, embedding)

        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "ready", doc.error_message
            assert doc.error_code is None and doc.error_message is None
            assert doc.page_count == 2
            assert doc.slide_count is None
            assert doc.processed_at is not None
            assert doc.embedding_model == embedding.model_name
            assert doc.embedding_dimension == embedding.dimension == 768
            chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == doc_id)
                    .order_by(DocumentChunk.chunk_index.asc())
                ).all()
            )
            assert len(chunks) == doc.chunk_count == 2
            assert [c.page_number for c in chunks] == [1, 2]
            assert [c.section_title for c in chunks] == ["Photosynthesis", "Respiration"]
            assert all(c.slide_number is None for c in chunks)
            assert all(c.embedding is not None and len(c.embedding) == 768 for c in chunks)
            assert all(c.token_count > 0 for c in chunks)
            assert all(len(c.content) <= 400 for c in chunks)
            assert "chloroplasts" in chunks[0].content
            assert "mitochondria" in chunks[1].content

        assert len(embedding.calls) == 1
        texts, task_type = embedding.calls[0]
        assert task_type == "RETRIEVAL_DOCUMENT"
        assert len(texts) == 2

    def test_pptx_processing_sets_slide_metadata(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage, filename="cells.pptx", content_type=PPTX_MIME, data=PPTX_BYTES)
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage)

        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "ready", doc.error_message
            assert doc.slide_count == 2
            assert doc.page_count is None
            chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == doc_id)
                    .order_by(DocumentChunk.chunk_index.asc())
                ).all()
            )
            assert [c.slide_number for c in chunks] == [1, 2]
            assert all(c.page_number is None for c in chunks)
            assert [c.section_title for c in chunks] == ["Cell Structure", "Osmosis"]
            assert all(c.embedding is not None for c in chunks)

    def test_processing_is_idempotent_and_never_duplicates_chunks(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        embedding = FakeEmbeddingProvider()
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage, embedding)
        run_pipeline(doc_id, session_factory, storage, embedding)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "ready"
            assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)) == doc.chunk_count == 2
        assert len(embedding.calls) == 1  # already ready: no second embedding call

    def test_deleting_document_mid_processing_is_not_overwritten(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
            doc.status = "deleting"
            db.commit()
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            assert db.get(Document, doc_id).status == "deleting"

    def test_missing_document_is_ignored(self, session_factory: sessionmaker[Session], tmp_path: Path) -> None:
        run_pipeline("does-not-exist", session_factory, make_storage(tmp_path))

    def test_batched_embeddings_use_multiple_batches_when_needed(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        settings = pipeline_settings(document_chunk_size=200, document_chunk_overlap=0)
        long_pdf = build_pdf_bytes([" ".join(f"Sentence number {i} explains a biology fact." for i in range(60))])
        embedding = FakeEmbeddingProvider()
        with session_factory() as db:
            doc = upload(db, storage, data=long_pdf, settings=settings)
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage, embedding, settings)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "ready", doc.error_message
            assert doc.chunk_count > 2


# ---------------------------------------------------------------------------
# Pipeline failures + retry
# ---------------------------------------------------------------------------


class TestProcessingFailures:
    def _failed_document(
        self, session_factory: sessionmaker[Session], storage: LocalDocumentStorage, **kwargs: object
    ) -> Document:
        with session_factory() as db:
            doc = upload(db, storage, **kwargs)  # type: ignore[arg-type]
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            return db.get(Document, doc_id)

    def test_embedding_failure_marks_failed_and_clears_partial_chunks(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        broken = FakeEmbeddingProvider(error=AIProviderRateLimitError())
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage, broken)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "ai_rate_limited"
            assert "busy" in doc.error_message.lower()
            assert doc.chunk_count == 0
            assert doc.processed_at is None
            assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)) == 0

        # Retry after the provider recovers: no duplicate chunks, ends ready.
        with session_factory() as db:
            DocumentService(db, pipeline_settings()).mark_queued_for_retry(doc.profile_id, doc_id)
        run_pipeline(doc_id, session_factory, storage, FakeEmbeddingProvider())
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "ready"
            assert doc.error_code is None
            assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)) == doc.chunk_count == 2

    def test_embedding_dimension_mismatch_fails_safely(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        wrong = FakeEmbeddingProvider(dimension=16)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage, wrong)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "ai_invalid_response"
            assert doc.embedding_dimension is None
            assert db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)) == 0

    def test_unexpected_error_is_recorded_without_leaking_details(
        self,
        session_factory: sessionmaker[Session],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        import app.services.documents.processor as processor_module

        def explode(*args: object, **kwargs: object) -> None:
            raise RuntimeError("secret internal detail with stack info")

        monkeypatch.setattr(processor_module, "chunk_document", explode)
        storage = make_storage(tmp_path)
        doc = self._failed_document(session_factory, storage)
        assert doc.status == "failed"
        assert doc.error_code == "processing_failed"
        assert "secret internal detail" not in doc.error_message
        assert "The document could not be processed" in doc.error_message

    def test_corrupt_pdf_fails_with_invalid_document(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage, data=b"%PDF-1.7\nthis is not a real pdf body")
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "invalid_document"
            assert "damaged or corrupted" in doc.error_message

    def test_tampered_storage_path_is_rejected_before_download(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
            victim_path = f"{OTHER_USER_ID}/{doc.id}.pdf"
            storage.upload(victim_path, PDF_BYTES, PDF_MIME)
            doc.storage_path = victim_path
            db.commit()
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "invalid_document"
            assert (
                db.scalar(
                    select(func.count(DocumentChunk.id)).where(
                        DocumentChunk.document_id == doc_id
                    )
                )
                == 0
            )
        # The other student's stored object is untouched.
        assert storage.download(victim_path) == PDF_BYTES

    def test_corrupt_pptx_zip_fails_with_invalid_document(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(
                db, storage, filename="broken.pptx", content_type=PPTX_MIME, data=build_invalid_pptx_zip_bytes()
            )
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "invalid_document"

    def test_image_only_pdf_records_honest_ocr_message(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage, data=build_image_only_pdf_bytes())
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "invalid_document"
            assert "OCR is not supported" in doc.error_message

    def test_password_protected_pdf_records_clear_error(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage, data=build_encrypted_pdf_bytes())
            doc_id = doc.id
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert "password-protected" in doc.error_message

    def test_missing_stored_file_fails_safely(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
        storage.delete(doc.storage_path)
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            doc = db.get(Document, doc_id)
            assert doc.status == "failed"
            assert doc.error_code == "storage_unavailable"
            assert doc.chunk_count == 0


# ---------------------------------------------------------------------------
# Ownership, retry, content preview, deletion
# ---------------------------------------------------------------------------


class TestDocumentOwnershipAndLifecycle:
    def test_cross_user_access_is_reported_as_not_found(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id = doc.id
            other = seed_profile(db, OTHER_USER_ID, email="b@example.edu")
            service = DocumentService(db, pipeline_settings())
            with pytest.raises(NotFoundError):
                service.require_owned(other.id, doc_id)
            with pytest.raises(NotFoundError):
                service.get_status(other.id, doc_id)
            with pytest.raises(NotFoundError):
                service.get_content(other.id, doc_id)
            with pytest.raises(NotFoundError):
                service.mark_queued_for_retry(other.id, doc_id)
            with pytest.raises(NotFoundError):
                service.delete_document(other.id, doc_id, storage)
            with pytest.raises(NotFoundError):
                service.require_owned_ready_documents(other.id, [doc_id])
            assert service.list_documents(other.id).total == 0
            assert storage.download(doc.storage_path) == PDF_BYTES
            # Original owner still sees exactly one document.
            owner = db.get(Document, doc_id).profile_id
            assert service.list_documents(owner).total == 1

    def test_list_pagination_and_status_filter(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        pdfs = [build_pdf_bytes([f"Study notes about topic number {i} in biology."]) for i in range(3)]
        with session_factory() as db:
            docs = [upload(db, storage, filename=f"notes-{i}.pdf", data=data) for i, data in enumerate(pdfs)]
            profile_id = docs[0].profile_id
            service = DocumentService(db, pipeline_settings())
            run_pipeline(docs[0].id, session_factory, storage)
            page1 = service.list_documents(profile_id, limit=2, offset=0)
            page2 = service.list_documents(profile_id, limit=2, offset=2)
            assert page1.total == page2.total == 3
            assert len(page1.items) == 2 and len(page2.items) == 1
            assert {item.id for item in page1.items}.isdisjoint({item.id for item in page2.items})
            assert service.list_documents(profile_id, status="ready").total == 1
            assert service.list_documents(profile_id, status="queued").total == 2
            assert service.list_documents(profile_id, status="failed").total == 0

    def test_content_preview_requires_ready_and_paginates(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id, profile_id = doc.id, doc.profile_id
            service = DocumentService(db, pipeline_settings())
            with pytest.raises(DocumentNotReadyError):
                service.get_content(profile_id, doc_id)
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            service = DocumentService(db, pipeline_settings())
            full = service.get_content(profile_id, doc_id)
            assert full.total_chunks == 2
            assert [c.page_number for c in full.chunks] == [1, 2]
            assert [c.section_title for c in full.chunks] == ["Photosynthesis", "Respiration"]
            assert full.filename == "biology.pdf"
            assert full.file_type == "pdf"
            page = service.get_content(profile_id, doc_id, limit=1, offset=1)
            assert len(page.chunks) == 1
            assert page.chunks[0].page_number == 2
            assert page.limit == 1 and page.offset == 1

    def test_retry_only_allowed_for_failed_documents(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id, profile_id = doc.id, doc.profile_id
            service = DocumentService(db, pipeline_settings())
            with pytest.raises(DocumentNotFailedError):
                service.mark_queued_for_retry(profile_id, doc_id)
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            service = DocumentService(db, pipeline_settings())
            with pytest.raises(DocumentNotFailedError):
                service.mark_queued_for_retry(profile_id, doc_id)
            resolved = service.require_owned_ready_documents(profile_id, [doc_id])
            assert [doc.id for doc in resolved] == [doc_id]

    def test_delete_removes_document_file_and_children(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        from app.models.document import DocumentSummary, Flashcard, PracticeQuestion

        storage = make_storage(tmp_path)
        with session_factory() as db:
            doc = upload(db, storage)
            doc_id, profile_id = doc.id, doc.profile_id
        run_pipeline(doc_id, session_factory, storage)
        with session_factory() as db:
            db.add(DocumentSummary(document_id=doc_id, summary_type="short", language="en", content={"title": "t"}, provider="fake", model="fake-model"))
            db.add(Flashcard(document_id=doc_id, question="Q?", answer="A", language="en", provider="fake", model="fake-model", dedupe_hash="h1"))
            db.add(PracticeQuestion(document_id=doc_id, question_type="short_answer", question="Q?", correct_answer="A", explanation="E", difficulty="easy", language="en", provider="fake", model="fake-model", dedupe_hash="h2"))
            db.commit()
            path = db.get(Document, doc_id).storage_path
            DocumentService(db, pipeline_settings()).delete_document(profile_id, doc_id, storage)
            assert db.get(Document, doc_id) is None
            for model in (DocumentChunk, DocumentSummary, Flashcard, PracticeQuestion):
                assert db.scalar(select(func.count(model.id)).where(model.document_id == doc_id)) == 0
            assert DocumentService(db, pipeline_settings()).list_documents(profile_id).total == 0

        assert not (tmp_path / "study-materials" / path).exists()

    def test_delete_keeps_record_when_storage_delete_fails(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)

        class FailingDeleteStorage(DocumentStorage):
            def upload(self, path: str, data: bytes, content_type: str) -> None:
                storage.upload(path, data, content_type)

            def download(self, path: str) -> bytes:
                return storage.download(path)

            def delete(self, path: str) -> None:
                raise DocumentStorageError("temporarily unavailable")

        flaky = FailingDeleteStorage()
        with session_factory() as db:
            doc = upload(db, flaky)
            doc_id, profile_id = doc.id, doc.profile_id
            with pytest.raises(DocumentStorageError):
                DocumentService(db, pipeline_settings()).delete_document(profile_id, doc_id, flaky)
            remaining = db.get(Document, doc_id)
            assert remaining is not None
            assert remaining.status == "queued"

    def test_require_owned_ready_documents_preserves_order_and_rejects_unready(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        storage = make_storage(tmp_path)
        with session_factory() as db:
            first = upload(db, storage)
            second = upload(db, storage, filename="cells.pptx", content_type=PPTX_MIME, data=PPTX_BYTES)
            profile_id = first.profile_id
            service = DocumentService(db, pipeline_settings())
            with pytest.raises(DocumentNotReadyError):
                service.require_owned_ready_documents(profile_id, [first.id])
        run_pipeline(first.id, session_factory, storage)
        run_pipeline(second.id, session_factory, storage)
        with session_factory() as db:
            service = DocumentService(db, pipeline_settings())
            resolved = service.require_owned_ready_documents(profile_id, [second.id, first.id])
            assert [doc.id for doc in resolved] == [second.id, first.id]
            with pytest.raises(NotFoundError):
                service.require_owned_ready_documents(profile_id, [first.id, "missing-id"])
