"""Background document-processing pipeline.

Stages are persisted one at a time (queued -> extracting -> chunking ->
embedding -> ready) so the API and frontend can show real progress. A document
only becomes ``ready`` after extraction, chunking and embedding all succeeded;
any failure records a safe error and removes partial chunks so failed work is
never used for retrieval. Processing is idempotent: retrying clears and
recreates chunks and never duplicates them.

Execution uses FastAPI background tasks (in-process, no extra infrastructure).
A production deployment running multiple workers should move this to a shared
queue; see docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import AIInvalidResponseError, AppError, InvalidDocumentError
from app.models.document import Document, DocumentChunk
from app.models.profile import Profile
from app.services.documents.chunking import chunk_document
from app.services.documents.extraction import extract_document
from app.services.embeddings.base import EmbeddingProvider
from app.services.storage.base import DocumentStorage, build_storage_path

logger = logging.getLogger("brainbridge.documents.processor")

MAX_ERROR_MESSAGE_CHARS = 500


def _now() -> datetime:
    return datetime.now(timezone.utc)


def background_session_factory(db: Session) -> sessionmaker[Session]:
    """Session factory bound to the same engine for use in a background task."""
    return sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)


def _set_status(db: Session, document: Document, status: str) -> None:
    document.status = status
    document.updated_at = _now()
    db.commit()


def _record_failure(db: Session, document_id: str, code: str, message: str) -> None:
    try:
        db.rollback()
    except Exception:  # pragma: no cover - defensive
        pass
    try:
        document = db.get(Document, document_id)
        if document is None:
            return
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        document.status = "failed"
        document.error_code = (code or "processing_failed")[:64]
        document.error_message = (message or "The document could not be processed.")[
            :MAX_ERROR_MESSAGE_CHARS
        ]
        document.chunk_count = 0
        document.processed_at = None
        document.updated_at = _now()
        db.commit()
    except Exception:
        logger.exception(
            "Could not persist document failure state (document_id=%s)", document_id
        )
        try:
            db.rollback()
        except Exception:  # pragma: no cover - defensive
            pass


def process_document(
    document_id: str,
    *,
    session_factory: sessionmaker[Session],
    storage: DocumentStorage,
    embedding_provider: EmbeddingProvider,
    settings: Settings | None = None,
) -> None:
    """Run the full extraction -> chunking -> embedding pipeline for one document."""
    resolved = settings or get_settings()
    db = session_factory()
    try:
        document = db.get(Document, document_id)
        if document is None:
            return
        if document.status == "ready" or document.status == "deleting":
            return
        if document.status in ("extracting", "chunking", "embedding"):
            # Another run is already in progress; do not duplicate work.
            return

        try:
            document.status = "queued"
            document.error_code = None
            document.error_message = None
            document.updated_at = _now()
            db.commit()

            # ---- extracting -------------------------------------------------
            owner_user_id = db.scalar(
                select(Profile.user_id).where(Profile.id == document.profile_id)
            )
            try:
                expected_path = build_storage_path(
                    owner_user_id or "", document.id, document.file_type
                )
            except ValueError:
                expected_path = ""
            if not owner_user_id or document.storage_path != expected_path:
                raise InvalidDocumentError(
                    "The stored document file could not be verified for this student."
                )
            _set_status(db, document, "extracting")
            data = storage.download(document.storage_path)
            extracted = extract_document(data, document.file_type)
            document.page_count = extracted.page_count
            document.slide_count = extracted.slide_count
            db.commit()

            # ---- chunking ---------------------------------------------------
            _set_status(db, document, "chunking")
            drafts = chunk_document(
                extracted,
                chunk_size=resolved.document_chunk_size,
                chunk_overlap=resolved.document_chunk_overlap,
            )
            if not drafts:
                raise InvalidDocumentError(
                    "No readable text could be extracted from this document."
                )
            db.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
            )
            db.flush()
            for draft in drafts:
                db.add(
                    DocumentChunk(
                        document_id=document.id,
                        chunk_index=draft.chunk_index,
                        content=draft.content,
                        token_count=draft.token_count,
                        page_number=draft.page_number,
                        slide_number=draft.slide_number,
                        section_title=draft.section_title,
                        embedding=None,
                    )
                )
            document.chunk_count = len(drafts)
            db.commit()

            # ---- embedding --------------------------------------------------
            _set_status(db, document, "embedding")
            vectors = embedding_provider.embed_batch(
                [draft.content for draft in drafts], task_type="RETRIEVAL_DOCUMENT"
            )
            if len(vectors) != len(drafts):
                raise AIInvalidResponseError(
                    "The embedding service returned an unexpected number of vectors."
                )
            declared_dimension = embedding_provider.dimension
            expected_dimension = resolved.embedding_dimension
            if declared_dimension != expected_dimension:
                raise AIInvalidResponseError(
                    "The embedding service returned a vector with an unexpected "
                    "dimension."
                )
            chunks = list(
                db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == document.id)
                    .order_by(DocumentChunk.chunk_index.asc())
                ).all()
            )
            if len(chunks) != len(drafts):
                raise InvalidDocumentError("Document chunks could not be saved.")
            for chunk, vector in zip(chunks, vectors):
                if len(vector) != expected_dimension:
                    raise AIInvalidResponseError(
                        "The embedding service returned a vector with an unexpected "
                        "dimension."
                    )
                chunk.embedding = [float(component) for component in vector]

            document.embedding_model = embedding_provider.model_name[:64]
            document.embedding_dimension = expected_dimension
            document.status = "ready"
            document.error_code = None
            document.error_message = None
            document.processed_at = _now()
            document.updated_at = _now()
            db.commit()
        except AppError as exc:
            logger.info(
                "Document processing failed (document_id=%s, code=%s)",
                document_id,
                exc.code,
            )
            _record_failure(db, document_id, exc.code, exc.message)
        except Exception:
            logger.exception(
                "Unexpected document processing failure (document_id=%s)", document_id
            )
            _record_failure(
                db,
                document_id,
                "processing_failed",
                "The document could not be processed. Please try again.",
            )
    finally:
        db.close()
