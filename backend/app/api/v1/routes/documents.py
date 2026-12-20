"""Study documents, document Q&A and generated study-material endpoints."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Query,
    Response,
    UploadFile,
    status,
)

from app.api.deps import (
    AIProviderDep,
    CurrentProfile,
    CurrentUser,
    DbSession,
    DocumentServiceDep,
    DocumentStorageDep,
    EmbeddingProviderDep,
    FlashcardServiceDep,
    PracticeServiceDep,
    SettingsDep,
    SummaryServiceDep,
)
from app.core.config import get_settings
from app.core.errors import DocumentTooLargeError
from app.core.rate_limit import limiter, rate_limit
from app.schemas.ai import AIMessage
from app.schemas.documents import (
    CitationOut,
    DocumentContentOut,
    DocumentListOut,
    DocumentOut,
    DocumentQaRequest,
    DocumentQaResponse,
    DocumentStatus,
    DocumentStatusOut,
)
from app.schemas.study import (
    FlashcardGenerateRequest,
    FlashcardGenerateResponse,
    FlashcardListOut,
    FlashcardOut,
    PracticeQuestionGenerateRequest,
    PracticeQuestionGenerateResponse,
    PracticeQuestionListOut,
    PracticeQuestionOut,
    PracticeSubmitRequest,
    PracticeSubmitResponse,
    SummaryGenerateRequest,
    SummaryGenerateResponse,
    SummaryListOut,
    SummaryOut,
)
from app.services.documents.processor import (
    background_session_factory,
    process_document,
)
from app.services.documents.qa import answer_with_documents

router = APIRouter(prefix="/documents", tags=["documents"])

# AI-backed per-student limits (in-process sliding window; see core/rate_limit).
QA_RATE_LIMIT = 20
SUMMARY_RATE_LIMIT = 30
FLASHCARD_RATE_LIMIT = 15
PRACTICE_RATE_LIMIT = 15


def _enforce_user_limit(
    user: CurrentUser, *, scope: str, limit: int, window_seconds: int = 60
) -> None:
    if not get_settings().rate_limit_enabled:
        return
    limiter.check(f"{scope}:{user.id}", limit=limit, window_seconds=window_seconds)


def _schedule_processing(
    background_tasks: BackgroundTasks,
    db: DbSession,
    document_id: str,
    storage: DocumentStorageDep,
    embedding_provider: EmbeddingProviderDep,
    settings: SettingsDep,
) -> None:
    background_tasks.add_task(
        process_document,
        document_id,
        session_factory=background_session_factory(db),
        storage=storage,
        embedding_provider=embedding_provider,
        settings=settings,
    )


# ---------------------------------------------------------------------------
# Document upload / list / detail / lifecycle
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF or PPTX study document",
    dependencies=[Depends(rate_limit(limit=20, window_seconds=60, scope="documents-upload"))],
)
async def upload_document(
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    profile: CurrentProfile,
    db: DbSession,
    storage: DocumentStorageDep,
    embedding_provider: EmbeddingProviderDep,
    settings: SettingsDep,
    service: DocumentServiceDep,
    file: UploadFile = File(...),
) -> DocumentOut:
    """Validate and store an upload, then process it in the background.

    Only PDF and PPTX files within the configured size limit are accepted.
    The content type, magic signature and file size are verified before the
    file is stored or parsed.
    """
    max_bytes = settings.document_max_size_bytes
    try:
        data = await file.read(max_bytes + 1)
        filename = file.filename
        content_type = file.content_type
    finally:
        await file.close()

    if len(data) > max_bytes:
        raise DocumentTooLargeError(
            f"The file is larger than the {settings.document_max_size_mb} MB upload limit."
        )

    document = service.create_document(
        profile_id=profile.id,
        user_id=user.id,
        filename=filename,
        content_type=content_type,
        data=data,
        storage=storage,
    )
    response = DocumentOut.model_validate(document)
    _schedule_processing(
        background_tasks, db, document.id, storage, embedding_provider, settings
    )
    return response


@router.get("", response_model=DocumentListOut, summary="List the student's documents")
def list_documents(
    profile: CurrentProfile,
    service: DocumentServiceDep,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    status: DocumentStatus | None = Query(default=None),
) -> DocumentListOut:
    return service.list_documents(
        profile.id, limit=limit, offset=offset, status=status
    )


@router.post(
    "/qa",
    response_model=DocumentQaResponse,
    summary="Ask a question grounded in selected study documents",
)
def document_qa(
    payload: DocumentQaRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    ai_provider: AIProviderDep,
    embedding_provider: EmbeddingProviderDep,
    settings: SettingsDep,
    service: DocumentServiceDep,
) -> DocumentQaResponse:
    _enforce_user_limit(user, scope="document-qa", limit=QA_RATE_LIMIT)
    documents = service.require_owned_ready_documents(profile.id, payload.document_ids)
    language = payload.language or profile.preferred_language or "en"
    grounded = answer_with_documents(
        db=service.db,
        profile=profile,
        documents=documents,
        conversation_messages=[AIMessage(role="user", content=payload.question)],
        query=payload.question,
        language=language,
        ai_provider=ai_provider,
        embedding_provider=embedding_provider,
        settings=settings,
    )
    return DocumentQaResponse(
        answer=grounded.text,
        citations=[CitationOut.model_validate(item) for item in grounded.citations],
        sources=[CitationOut.model_validate(item) for item in grounded.sources],
        provider=grounded.raw_response.provider,
        model=grounded.raw_response.model,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentOut,
    summary="Get one document, including processing status",
)
def get_document(
    document_id: str, profile: CurrentProfile, service: DocumentServiceDep
) -> DocumentOut:
    return service.get_document_out(profile.id, document_id)


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusOut,
    summary="Poll a document's processing status",
)
def get_document_status(
    document_id: str, profile: CurrentProfile, service: DocumentServiceDep
) -> DocumentStatusOut:
    return service.get_status(profile.id, document_id)


@router.get(
    "/{document_id}/content",
    response_model=DocumentContentOut,
    summary="Preview extracted text chunks of a ready document",
)
def get_document_content(
    document_id: str,
    profile: CurrentProfile,
    service: DocumentServiceDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> DocumentContentOut:
    return service.get_content(profile.id, document_id, limit=limit, offset=offset)


@router.post(
    "/{document_id}/retry",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry processing for a failed document",
    dependencies=[Depends(rate_limit(limit=20, window_seconds=60, scope="documents-retry"))],
)
def retry_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    profile: CurrentProfile,
    db: DbSession,
    storage: DocumentStorageDep,
    embedding_provider: EmbeddingProviderDep,
    settings: SettingsDep,
    service: DocumentServiceDep,
) -> DocumentOut:
    document = service.mark_queued_for_retry(profile.id, document_id)
    response = DocumentOut.model_validate(document)
    _schedule_processing(
        background_tasks, db, document.id, storage, embedding_provider, settings
    )
    return response


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a document, its stored file and all generated study material",
    dependencies=[Depends(rate_limit(limit=30, window_seconds=60, scope="documents-delete"))],
)
def delete_document(
    document_id: str,
    profile: CurrentProfile,
    storage: DocumentStorageDep,
    service: DocumentServiceDep,
) -> Response:
    service.delete_document(profile.id, document_id, storage)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/summaries",
    response_model=SummaryGenerateResponse,
    summary="Generate (or return cached) structured summary material",
)
def generate_summary(
    document_id: str,
    payload: SummaryGenerateRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    provider: AIProviderDep,
    service: SummaryServiceDep,
) -> SummaryGenerateResponse:
    _enforce_user_limit(user, scope="document-summary", limit=SUMMARY_RATE_LIMIT)
    return service.generate(profile, document_id, payload, provider)


@router.get(
    "/{document_id}/summaries",
    response_model=SummaryListOut,
    summary="List saved summaries, key points, definitions and revision notes",
)
def list_summaries(
    document_id: str, profile: CurrentProfile, service: SummaryServiceDep
) -> SummaryListOut:
    return service.list_summaries(profile, document_id)


@router.get(
    "/{document_id}/summaries/{summary_id}",
    response_model=SummaryOut,
    summary="Get one saved summary",
)
def get_summary(
    document_id: str,
    summary_id: str,
    profile: CurrentProfile,
    service: SummaryServiceDep,
) -> SummaryOut:
    return service.get_summary(profile, document_id, summary_id)


@router.post(
    "/{document_id}/summaries/{summary_id}/regenerate",
    response_model=SummaryOut,
    summary="Regenerate a saved summary from the document",
)
def regenerate_summary(
    document_id: str,
    summary_id: str,
    user: CurrentUser,
    profile: CurrentProfile,
    provider: AIProviderDep,
    service: SummaryServiceDep,
) -> SummaryOut:
    _enforce_user_limit(user, scope="document-summary", limit=SUMMARY_RATE_LIMIT)
    return service.regenerate(profile, document_id, summary_id, provider)


@router.delete(
    "/{document_id}/summaries/{summary_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a saved summary",
    dependencies=[Depends(rate_limit(limit=60, window_seconds=60, scope="summaries-delete"))],
)
def delete_summary(
    document_id: str,
    summary_id: str,
    profile: CurrentProfile,
    service: SummaryServiceDep,
) -> Response:
    service.delete_summary(profile, document_id, summary_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/flashcards",
    response_model=FlashcardGenerateResponse,
    summary="Generate grounded flashcards from a ready document",
)
def generate_flashcards(
    document_id: str,
    payload: FlashcardGenerateRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    provider: AIProviderDep,
    service: FlashcardServiceDep,
) -> FlashcardGenerateResponse:
    _enforce_user_limit(user, scope="document-flashcards", limit=FLASHCARD_RATE_LIMIT)
    return service.generate(profile, document_id, payload, provider)


@router.get(
    "/{document_id}/flashcards",
    response_model=FlashcardListOut,
    summary="List saved flashcards for a document",
)
def list_flashcards(
    document_id: str,
    profile: CurrentProfile,
    service: FlashcardServiceDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> FlashcardListOut:
    return service.list_flashcards(profile, document_id, limit=limit, offset=offset)


@router.get(
    "/{document_id}/flashcards/{flashcard_id}",
    response_model=FlashcardOut,
    summary="Get one flashcard",
)
def get_flashcard(
    document_id: str,
    flashcard_id: str,
    profile: CurrentProfile,
    service: FlashcardServiceDep,
) -> FlashcardOut:
    return service.get_flashcard(profile, document_id, flashcard_id)


@router.delete(
    "/{document_id}/flashcards/{flashcard_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="Delete a flashcard",
    dependencies=[Depends(rate_limit(limit=60, window_seconds=60, scope="flashcards-delete"))],
)
def delete_flashcard(
    document_id: str,
    flashcard_id: str,
    profile: CurrentProfile,
    service: FlashcardServiceDep,
) -> Response:
    service.delete_flashcard(profile, document_id, flashcard_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Practice questions
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/practice-questions",
    response_model=PracticeQuestionGenerateResponse,
    summary="Generate practice questions / MCQs from a ready document",
)
def generate_practice_questions(
    document_id: str,
    payload: PracticeQuestionGenerateRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    provider: AIProviderDep,
    service: PracticeServiceDep,
) -> PracticeQuestionGenerateResponse:
    _enforce_user_limit(user, scope="document-practice", limit=PRACTICE_RATE_LIMIT)
    return service.generate(profile, document_id, payload, provider)


@router.get(
    "/{document_id}/practice-questions",
    response_model=PracticeQuestionListOut,
    summary="List practice questions (answers hidden until submission)",
)
def list_practice_questions(
    document_id: str,
    profile: CurrentProfile,
    service: PracticeServiceDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PracticeQuestionListOut:
    return service.list_questions(profile, document_id, limit=limit, offset=offset)


@router.post(
    "/{document_id}/practice-questions/submit",
    response_model=PracticeSubmitResponse,
    summary="Submit answers and reveal explanations for grading",
    dependencies=[
        Depends(rate_limit(limit=60, window_seconds=60, scope="practice-submit"))
    ],
)
def submit_practice_answers(
    document_id: str,
    payload: PracticeSubmitRequest,
    profile: CurrentProfile,
    service: PracticeServiceDep,
) -> PracticeSubmitResponse:
    return service.submit(profile, document_id, payload)


@router.get(
    "/{document_id}/practice-questions/{question_id}",
    response_model=PracticeQuestionOut,
    summary="Get one practice question (answer hidden)",
)
def get_practice_question(
    document_id: str,
    question_id: str,
    profile: CurrentProfile,
    service: PracticeServiceDep,
) -> PracticeQuestionOut:
    return service.get_question(profile, document_id, question_id)
