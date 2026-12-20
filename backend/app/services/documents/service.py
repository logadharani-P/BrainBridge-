"""Study document ownership-scoped business logic (upload, list, retry, delete...).

Every read and write is filtered by the authenticated student's profile id.
Documents owned by another student are reported as 404 so their existence is
not disclosed.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import (
    DocumentNotFailedError,
    DocumentNotReadyError,
    DocumentStorageError,
    DuplicateDocumentError,
    NotFoundError,
)
from app.database.base import new_uuid
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentSummary,
    Flashcard,
    PracticeQuestion,
)
from app.schemas.documents import (
    DocumentContentChunkOut,
    DocumentContentOut,
    DocumentListOut,
    DocumentOut,
    DocumentStatusOut,
)
from app.services.documents.validation import validate_upload
from app.services.storage.base import DocumentStorage, build_storage_path

MAX_CONTENT_PAGE_SIZE = 100
MAX_LIST_PAGE_SIZE = 50


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DocumentService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def list_documents(
        self,
        profile_id: str,
        *,
        limit: int = 20,
        offset: int = 0,
        status: str | None = None,
    ) -> DocumentListOut:
        limit = max(1, min(limit, MAX_LIST_PAGE_SIZE))
        offset = max(0, offset)

        filters = [Document.profile_id == profile_id]
        if status:
            filters.append(Document.status == status)

        total = int(
            self.db.scalar(select(func.count(Document.id)).where(*filters)) or 0
        )
        rows = list(
            self.db.scalars(
                select(Document)
                .where(*filters)
                .order_by(Document.created_at.desc(), Document.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return DocumentListOut(
            items=[DocumentOut.model_validate(document) for document in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_status(self, profile_id: str, document_id: str) -> DocumentStatusOut:
        document = self.require_owned(profile_id, document_id)
        return DocumentStatusOut.model_validate(document)

    def get_document_out(self, profile_id: str, document_id: str) -> DocumentOut:
        document = self.require_owned(profile_id, document_id)
        return DocumentOut.model_validate(document)

    def get_content(
        self,
        profile_id: str,
        document_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> DocumentContentOut:
        document = self.require_owned(profile_id, document_id)
        if document.status != "ready":
            raise DocumentNotReadyError()
        limit = max(1, min(limit, MAX_CONTENT_PAGE_SIZE))
        offset = max(0, offset)
        total = int(
            self.db.scalar(
                select(func.count(DocumentChunk.id)).where(
                    DocumentChunk.document_id == document.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document.id)
                .order_by(DocumentChunk.chunk_index.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return DocumentContentOut(
            document_id=document.id,
            filename=document.filename,
            file_type=document.file_type,  # type: ignore[arg-type]
            page_count=document.page_count,
            slide_count=document.slide_count,
            total_chunks=total,
            limit=limit,
            offset=offset,
            chunks=[
                DocumentContentChunkOut(
                    chunk_index=chunk.chunk_index,
                    page_number=chunk.page_number,
                    slide_number=chunk.slide_number,
                    section_title=chunk.section_title,
                    content=chunk.content,
                    token_count=chunk.token_count,
                )
                for chunk in rows
            ],
        )

    def require_owned(self, profile_id: str, document_id: str) -> Document:
        document = self.db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.profile_id == profile_id,
            )
        )
        if document is None:
            raise NotFoundError("Document not found.", code="document_not_found")
        return document

    def require_owned_ready_documents(
        self, profile_id: str, document_ids: list[str]
    ) -> list[Document]:
        """Resolve selected document ids in request order, enforcing ownership."""
        documents: list[Document] = []
        for document_id in document_ids:
            document = self.require_owned(profile_id, document_id)
            if document.status != "ready":
                raise DocumentNotReadyError(
                    f"'{document.filename}' is not ready yet. Wait for processing to "
                    "finish and try again."
                )
            documents.append(document)
        return documents

    # ------------------------------------------------------------------
    # Mutations
    # ------------------------------------------------------------------

    def create_document(
        self,
        *,
        profile_id: str,
        user_id: str,
        filename: str | None,
        content_type: str | None,
        data: bytes,
        storage: DocumentStorage,
    ) -> Document:
        file_type, mime_type, safe_filename = validate_upload(
            filename=filename,
            content_type=content_type,
            data=data,
            max_bytes=self.settings.document_max_size_bytes,
        )
        sha256 = hashlib.sha256(data).hexdigest()

        existing = self.db.scalar(
            select(Document.id).where(
                Document.profile_id == profile_id,
                Document.sha256 == sha256,
            )
        )
        if existing is not None:
            raise DuplicateDocumentError()

        document_id = new_uuid()
        storage_path = build_storage_path(user_id, document_id, file_type)
        storage.upload(storage_path, data, mime_type)

        document = Document(
            id=document_id,
            profile_id=profile_id,
            filename=safe_filename,
            file_type=file_type,
            mime_type=mime_type,
            file_size_bytes=len(data),
            sha256=sha256,
            storage_path=storage_path,
            status="queued",
            chunk_count=0,
        )
        self.db.add(document)
        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            self._cleanup_stored_file(storage, storage_path)
            raise DuplicateDocumentError() from None
        except Exception:
            self.db.rollback()
            self._cleanup_stored_file(storage, storage_path)
            raise
        self.db.refresh(document)
        return document

    def mark_queued_for_retry(self, profile_id: str, document_id: str) -> Document:
        document = self.require_owned(profile_id, document_id)
        if document.status != "failed":
            raise DocumentNotFailedError()
        self.db.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
        )
        document.status = "queued"
        document.error_code = None
        document.error_message = None
        document.chunk_count = 0
        document.processed_at = None
        document.page_count = None
        document.slide_count = None
        document.updated_at = _now()
        self.db.commit()
        self.db.refresh(document)
        return document

    def delete_document(
        self, profile_id: str, document_id: str, storage: DocumentStorage
    ) -> None:
        document = self.require_owned(profile_id, document_id)
        previous_status = document.status
        document.status = "deleting"
        document.updated_at = _now()
        self.db.commit()

        try:
            storage.delete(document.storage_path)
        except DocumentStorageError:
            # Keep the record so the student can retry deletion later.
            document.status = previous_status if previous_status != "deleting" else "failed"
            document.updated_at = _now()
            self.db.commit()
            raise

        # Delete children explicitly so cascading does not rely on database
        # foreign-key enforcement (SQLite leaves it off by default).
        for model in (DocumentChunk, DocumentSummary, Flashcard, PracticeQuestion):
            self.db.execute(delete(model).where(model.document_id == document.id))
        self.db.delete(document)
        self.db.commit()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _cleanup_stored_file(storage: DocumentStorage, path: str) -> None:
        try:
            storage.delete(path)
        except DocumentStorageError:
            pass
