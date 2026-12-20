"""Document RAG tests: retrieval, prompt bounds, citations, Q&A and assistant grounding.

Everything runs against the in-memory SQLite test database and fake embedding/AI
providers. The pgvector SQL path is checked with a recording fake session and
compiled PostgreSQL SQL; it is NOT executed against a live pgvector database.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import (
    get_ai_provider,
    get_embedding_provider,
    get_optional_embedding_provider,
)
from app.core.errors import (
    AIInvalidResponseError,
    AIProviderRateLimitError,
    DocumentNotReadyError,
    EmbeddingProviderNotConfiguredError,
    NotFoundError,
)
from app.models.assistant import Conversation, Message
from app.models.document import Document, DocumentChunk
from app.models.profile import Profile
from app.schemas.ai import MAX_SYSTEM_INSTRUCTION_CHARS, AIMessage
from app.schemas.documents import DocumentQaRequest
from app.services.documents.qa import answer_with_documents
from app.services.documents.rag import (
    build_context,
    cosine_similarity,
    extract_citations,
    retrieve_chunks,
    select_context_budget,
    sources_from_chunks,
)
from app.services.documents.rag_prompt import build_rag_system_instruction
from tests.conftest import build_client
from tests.document_helpers import (
    FakeEmbeddingProvider,
    ScriptedAIProvider,
    build_pdf_bytes,
    make_settings,
    override_document_deps,
    seed_profile,
    seed_ready_document,
    seed_study_document,
    text_response,
)
from app.services.storage import LocalDocumentStorage

STUDENT_A = "11111111-1111-1111-1111-111111111111"


# ---------------------------------------------------------------------------
# Pure helpers: similarity, context, citations, prompt
# ---------------------------------------------------------------------------


class TestCosineSimilarity:
    def test_identical_vectors_have_similarity_one(self) -> None:
        assert cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) == pytest.approx(1.0)

    def test_orthogonal_vectors_have_similarity_zero(self) -> None:
        assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    def test_opposite_vectors_are_negative(self) -> None:
        assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)

    @pytest.mark.parametrize(
        ("left", "right"),
        [([], []), ([1.0, 0.0], [1.0]), ([0.0, 0.0], [1.0, 0.0]), ([1.0, 2.0], [])],
    )
    def test_mismatched_or_zero_vectors_return_zero(
        self, left: list[float], right: list[float]
    ) -> None:
        assert cosine_similarity(left, right) == 0.0


def _retrieved(
    *,
    content: str,
    page_number: int | None = 1,
    slide_number: int | None = None,
    document_name: str = "biology.pdf",
    document_id: str = "doc-1",
    file_type: str = "pdf",
    chunk_index: int = 0,
    similarity: float = 0.9,
    section_title: str | None = None,
) -> Any:
    from app.services.documents.rag import RetrievedChunk

    return RetrievedChunk(
        document_id=document_id,
        document_name=document_name,
        file_type=file_type,
        chunk_index=chunk_index,
        content=content,
        page_number=page_number,
        slide_number=slide_number,
        section_title=section_title,
        similarity=similarity,
    )


class TestCitationLabels:
    def test_pdf_label_uses_page(self) -> None:
        chunk = _retrieved(content="x", page_number=12)
        assert chunk.citation_label == "[biology.pdf, Page 12]"
        assert chunk.as_citation()["label"] == "[biology.pdf, Page 12]"

    def test_pptx_label_uses_slide(self) -> None:
        chunk = _retrieved(
            content="x",
            document_name="lecture.pptx",
            document_id="doc-2",
            file_type="pptx",
            page_number=None,
            slide_number=8,
        )
        assert chunk.citation_label == "[lecture.pptx, Slide 8]"


class TestBuildContext:
    def test_includes_excerpts_with_their_citation_header(self) -> None:
        chunks = [
            _retrieved(content="Photosynthesis converts light energy.", page_number=2),
            _retrieved(content="Respiration releases energy.", page_number=5, chunk_index=1),
        ]
        context, included = build_context(chunks, max_chars=1000)
        assert included == chunks
        assert "[biology.pdf, Page 2]\nPhotosynthesis converts light energy." in context
        assert "[biology.pdf, Page 5]\nRespiration releases energy." in context

    def test_omits_excerpts_that_do_not_fit_whole(self) -> None:
        first = _retrieved(content="A" * 60, page_number=1, chunk_index=0)
        second = _retrieved(content="B" * 60, page_number=2, chunk_index=1)
        third = _retrieved(content="C" * 60, page_number=3, chunk_index=2)
        context, included = build_context([first, second, third], max_chars=120)
        # Each block is "[biology.pdf, Page N]\n" (22 chars) + 60 = 82 chars.
        # First fits (82), second would be 82+2+82 = 166 > 120, third also does not.
        assert included == [first]
        assert "AAAA" in context
        assert "BBBB" not in context
        assert "CCCC" not in context

    def test_non_positive_budget_returns_nothing(self) -> None:
        chunk = _retrieved(content="Some text")
        assert build_context([chunk], max_chars=0) == ("", [])
        assert build_context([chunk], max_chars=-10) == ("", [])

    def test_skips_too_large_block_but_can_include_later_smaller_block(self) -> None:
        big = _retrieved(content="X" * 500, page_number=1, chunk_index=0)
        small = _retrieved(content="small", page_number=2, chunk_index=1)
        context, included = build_context([big, small], max_chars=100)
        assert included == [small]
        assert "small" in context and "XXXX" not in context

    def test_select_context_budget_respects_schema_cap(self) -> None:
        budget = select_context_budget("x" * 1000, configured_context_chars=8000)
        assert 0 < budget <= 8000
        assert budget + 1000 + 300 <= MAX_SYSTEM_INSTRUCTION_CHARS
        assert select_context_budget("x" * (MAX_SYSTEM_INSTRUCTION_CHARS + 100), configured_context_chars=8000) == 0


class TestExtractCitations:
    def test_valid_citation_is_canonicalised(self) -> None:
        chunk = _retrieved(content="Plants make glucose.", page_number=3)
        text, citations = extract_citations(
            "Plants make glucose [BIOLOGY.PDF, page 3].", [chunk]
        )
        assert text == "Plants make glucose [biology.pdf, Page 3]."
        assert citations == [chunk.as_citation()]

    def test_invented_page_citation_is_removed(self) -> None:
        chunk = _retrieved(content="Water moves by osmosis.", page_number=3)
        text, citations = extract_citations(
            "Water moves by osmosis [biology.pdf, Page 9].", [chunk]
        )
        assert citations == []
        assert "Page 9" not in text and "[" not in text
        assert text == "Water moves by osmosis."

    def test_invented_document_name_is_removed(self) -> None:
        chunk = _retrieved(content="Cells contain DNA.", page_number=1)
        text, citations = extract_citations(
            "Cells contain DNA [physics.pdf, Page 1].", [chunk]
        )
        assert citations == []
        assert "physics.pdf" not in text

    def test_wrong_source_kind_is_removed(self) -> None:
        chunk = _retrieved(content="Cells contain DNA.", page_number=1)
        text, citations = extract_citations(
            "Cells contain DNA [biology.pdf, Slide 1].", [chunk]
        )
        assert citations == []
        assert "Slide 1" not in text

    def test_citation_for_a_chunk_not_included_is_removed(self) -> None:
        included = _retrieved(content="Included", page_number=1, chunk_index=0)
        other = _retrieved(content="Not included", page_number=2, chunk_index=1)
        text, citations = extract_citations(
            "Fact one [biology.pdf, Page 1]. Fact two [biology.pdf, Page 2].",
            [included],
        )
        assert [c["page_number"] for c in citations] == [1]
        assert "Page 2" not in text and "Page 1" in text
        assert text == "Fact one [biology.pdf, Page 1]. Fact two."

    def test_duplicate_citations_are_deduplicated(self) -> None:
        chunk = _retrieved(content="Cells contain DNA.", page_number=1)
        text, citations = extract_citations(
            "DNA is in cells [biology.pdf, Page 1]. DNA stores information "
            "[biology.pdf, Page 1].",
            [chunk],
        )
        assert citations == [chunk.as_citation()]
        assert text.count("[biology.pdf, Page 1]") == 2

    def test_slide_citations_for_pptx(self) -> None:
        chunk = _retrieved(
            content="Mitochondria make ATP.",
            document_name="cells.pptx",
            file_type="pptx",
            page_number=None,
            slide_number=4,
        )
        text, citations = extract_citations(
            "Mitochondria make ATP [cells.pptx, Slide 4].", [chunk]
        )
        assert text == "Mitochondria make ATP [cells.pptx, Slide 4]."
        assert citations[0]["slide_number"] == 4

    def test_non_citation_brackets_are_untouched(self) -> None:
        chunk = _retrieved(content="x")
        text, citations = extract_citations("Values [1] and [note] stay.", [chunk])
        assert text == "Values [1] and [note] stay."
        assert citations == []

    def test_returns_multiple_citations_in_order_of_appearance(self) -> None:
        first = _retrieved(content="A", page_number=1, chunk_index=0)
        second = _retrieved(content="B", page_number=2, chunk_index=1)
        text, citations = extract_citations(
            "B [biology.pdf, Page 2] and A [biology.pdf, Page 1] and B again "
            "[biology.pdf, Page 2].",
            [first, second],
        )
        assert [c["page_number"] for c in citations] == [2, 1]
        assert text.count("Page 2") == 2 and text.count("Page 1") == 1


class TestSourcesFromChunks:
    def test_unique_sources_by_page_or_slide(self) -> None:
        a = _retrieved(content="a", page_number=1, chunk_index=0)
        b = _retrieved(content="b", page_number=1, chunk_index=1)
        c = _retrieved(content="c", page_number=2, chunk_index=2)
        sources = sources_from_chunks([a, b, c])
        assert [s["page_number"] for s in sources] == [1, 2]


class TestRagPrompt:
    def test_includes_rules_and_excerpts(self) -> None:
        chunk = _retrieved(content="Photosynthesis uses light.", page_number=1)
        instruction = build_rag_system_instruction("BASE", "[biology.pdf, Page 1]\nPhotosynthesis uses light.", [chunk])
        assert instruction.startswith("BASE")
        assert "Document-grounded answering rules" in instruction
        assert "[biology.pdf, Page 1]\nPhotosynthesis uses light." in instruction
        assert "Never invent" in instruction
        assert "general explanation" in instruction

    def test_no_excerpts_rule_forbids_citations(self) -> None:
        instruction = build_rag_system_instruction("BASE", "", [])
        assert "No relevant excerpts were found" in instruction
        assert "do not cite any document" in instruction
        assert "Never invent citations" in instruction
        assert "EXCERPTS" not in instruction


# ---------------------------------------------------------------------------
# Retrieval against the test database (SQLite similarity in Python)
# ---------------------------------------------------------------------------


@pytest.fixture()
def rag_client(
    session_factory: sessionmaker[Session],
    tmp_path: Path,
    student_a: Any,
) -> tuple[TestClient, FakeEmbeddingProvider, ScriptedAIProvider, Document, Profile]:
    student_id = getattr(student_a, "id", STUDENT_A)
    with session_factory() as db:
        profile = seed_profile(db, student_id, email="a@example.edu")
        bio = seed_study_document(
            db,
            profile_id=profile.id,
            filename="biology.pdf",
            chunk_texts=[
                "Photosynthesis converts light energy into chemical energy inside chloroplasts.",
                "Cellular respiration releases energy from glucose in the mitochondria.",
            ],
            section_titles=["Photosynthesis", "Respiration"],
        )
        profile_id = profile.id
        doc_id = bio.id
    storage = LocalDocumentStorage(base_dir=tmp_path, bucket="study-materials")
    embedding = FakeEmbeddingProvider()
    provider = ScriptedAIProvider()
    client = build_client(session_factory, student_a)
    settings = make_settings(
        rag_top_k=5,
        rag_similarity_threshold=0.2,
        rag_max_context_chars=4000,
        embedding_dimension=768,
    )
    override_document_deps(
        client,
        storage=storage,
        embedding_provider=embedding,
        settings=settings,
        ai_provider=provider,
    )
    with session_factory() as db:
        profile = db.get(Profile, profile_id)
        document = db.get(Document, doc_id)
        assert profile is not None and document is not None
    return client, embedding, provider, document, profile


class TestRetrieveChunks:
    def test_ranks_by_similarity_with_top_k_and_threshold(
        self, session_factory: sessionmaker[Session], rag_client: Any
    ) -> None:
        _, embedding, _, document, profile = rag_client
        query_text = "photosynthesis light energy chloroplasts"
        query_vector = embedding.embed_text(query_text)
        with session_factory() as db:
            results = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=query_vector,
                top_k=5,
                similarity_threshold=0.0,
            )
        assert len(results) == 2
        assert "Photosynthesis" in results[0].content
        assert results[0].similarity >= results[1].similarity
        assert results[0].page_number == 1 and results[1].page_number == 2
        assert results[0].document_name == "biology.pdf"
        assert results[0].section_title == "Photosynthesis"

        with session_factory() as db:
            top_one = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=query_vector,
                top_k=1,
                similarity_threshold=0.0,
            )
        assert len(top_one) == 1 and top_one[0].content == results[0].content

        with session_factory() as db:
            strict = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=query_vector,
                top_k=5,
                similarity_threshold=0.999999,
            )
        assert strict == []

    def test_scoped_to_profile_ready_status_and_selected_documents(
        self, session_factory: sessionmaker[Session], rag_client: Any
    ) -> None:
        _, embedding, _, document, profile = rag_client
        query_vector = embedding.embed_text("photosynthesis light energy")
        with session_factory() as db:
            other_profile = seed_profile(db, "22222222-2222-2222-2222-222222222222", email="b@example.edu")
            other_doc = seed_study_document(
                db,
                profile_id=other_profile.id,
                filename="other-biology.pdf",
                chunk_texts=["Photosynthesis light energy chloroplasts in another student's notes."],
            )
            unselected = seed_study_document(
                db,
                profile_id=profile.id,
                filename="chemistry.pdf",
                chunk_texts=["Photosynthesis light energy chloroplasts mentioned in chemistry."],
            )
            other_id, unselected_id = other_doc.id, unselected.id

        with session_factory() as db:
            results = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=query_vector,
                top_k=10,
                similarity_threshold=0.0,
            )
            assert {r.document_id for r in results} == {document.id}
            assert all("another student" not in r.content for r in results)
            assert all("chemistry" not in r.content for r in results)

            # Requesting another student's document id returns nothing.
            foreign = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[other_id],
                query_vector=query_vector,
                top_k=10,
                similarity_threshold=0.0,
            )
            assert foreign == []

            # Selecting an own ready document searches that document's chunks.
            selected = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[unselected_id],
                query_vector=query_vector,
                top_k=10,
                similarity_threshold=0.0,
            )
            assert {r.document_id for r in selected} == {unselected_id}

            # A document that is not ready is never searched.
            doc = db.get(Document, document.id)
            doc.status = "queued"
            db.commit()
            assert (
                retrieve_chunks(
                    db,
                    profile_id=profile.id,
                    document_ids=[document.id],
                    query_vector=query_vector,
                    top_k=10,
                    similarity_threshold=0.0,
                )
                == []
            )

    def test_skips_chunks_without_matching_vectors(
        self, session_factory: sessionmaker[Session], rag_client: Any
    ) -> None:
        from app.models.document import EmbeddingVector

        _, embedding, _, document, profile = rag_client
        with session_factory() as db:
            chunk = db.scalar(
                select(DocumentChunk)
                .where(DocumentChunk.document_id == document.id)
                .order_by(DocumentChunk.chunk_index.asc())
            )
            # A different query dimension matches no stored 768-dim chunk.
            assert (
                retrieve_chunks(
                    db,
                    profile_id=profile.id,
                    document_ids=[document.id],
                    query_vector=[0.1] * 10,
                    top_k=10,
                    similarity_threshold=0.0,
                )
                == []
            )
            chunk.embedding = None
            db.commit()
            results = retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=embedding.embed_text("photosynthesis"),
                top_k=10,
                similarity_threshold=0.0,
            )
            assert len(results) == 1
            assert results[0].chunk_index == 1

        # The column rejects vectors with the wrong configured dimension at write time.
        with pytest.raises(ValueError):
            EmbeddingVector(768).process_bind_param([0.1], None)
        assert len(EmbeddingVector(768).process_bind_param([0.0] * 768, None)) == 768

    def test_invalid_inputs_return_empty(
        self, session_factory: sessionmaker[Session], rag_client: Any
    ) -> None:
        _, embedding, _, document, profile = rag_client
        with session_factory() as db:
            assert retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=embedding.embed_text("photosynthesis"),
                top_k=0,
                similarity_threshold=0.0,
            ) == []
            assert retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[],
                query_vector=embedding.embed_text("photosynthesis"),
                top_k=5,
                similarity_threshold=0.0,
            ) == []
            assert retrieve_chunks(
                db,
                profile_id=profile.id,
                document_ids=[document.id],
                query_vector=[],
                top_k=5,
                similarity_threshold=0.0,
            ) == []


class _FakePostgresBinding:
    class _Dialect:
        name = "postgresql"

    dialect = _Dialect()


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def all(self) -> list[Any]:
        return list(self._rows)


class _RecordingPostgresSession:
    """Captures the statement that ``_retrieve_postgres`` would run on Postgres."""

    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows
        self.statements: list[Any] = []

    def get_bind(self) -> Any:
        return _FakePostgresBinding()

    def execute(self, statement: Any) -> _FakeResult:
        self.statements.append(statement)
        return _FakeResult(self.rows)


class TestPostgresPgvectorPath:
    def test_builds_cosine_distance_query_with_owner_scope_limit_and_threshold(self) -> None:
        chunk = DocumentChunk(
            id="chunk-1",
            document_id="doc-1",
            chunk_index=4,
            content="Photosynthesis excerpt",
            token_count=5,
            page_number=2,
            section_title="Photosynthesis",
            embedding=[0.1, 0.2, 0.3],
        )
        fake_db = _RecordingPostgresSession([(chunk, "biology.pdf", "pdf", 0.25)])
        results = retrieve_chunks(
            fake_db,  # type: ignore[arg-type]
            profile_id="profile-1",
            document_ids=["doc-1"],
            query_vector=[0.5, 0.5, 0.5],
            top_k=7,
            similarity_threshold=0.3,
        )
        assert len(results) == 1
        result = results[0]
        assert result.document_id == "doc-1"
        assert result.document_name == "biology.pdf"
        assert result.page_number == 2
        assert result.chunk_index == 4
        assert result.similarity == pytest.approx(0.75)

        assert len(fake_db.statements) == 1
        statement = fake_db.statements[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        # pgvector cosine distance operator, ordered and limited in SQL.
        assert "<=>" in sql
        assert "ORDER BY" in sql
        assert "LIMIT" in sql
        # Scope filters are part of the SQL, not applied afterwards.
        assert "documents.profile_id" in sql
        assert "documents.status" in sql
        assert "document_chunks.embedding IS NOT NULL" in sql
        values = list(compiled.params.values())
        assert 7 in values
        assert any(
            isinstance(value, float) and value == pytest.approx(1.0 - 0.3)
            for value in values
        )

    def test_returns_empty_when_sql_returns_no_rows(self) -> None:
        fake_db = _RecordingPostgresSession([])
        assert (
            retrieve_chunks(
                fake_db,  # type: ignore[arg-type]
                profile_id="profile-1",
                document_ids=["doc-1"],
                query_vector=[0.1, 0.2],
                top_k=5,
                similarity_threshold=0.3,
            )
            == []
        )


# ---------------------------------------------------------------------------
# Service-level grounded answering
# ---------------------------------------------------------------------------


class TestAnswerWithDocuments:
    def _conversation(self, content: str = "What is photosynthesis?") -> list[AIMessage]:
        return [AIMessage(role="user", content=content)]

    def test_embeds_query_grounds_prompt_and_validates_citations(
        self, session_factory: sessionmaker[Session], tmp_path: Path
    ) -> None:
        embedding = FakeEmbeddingProvider()
        provider = ScriptedAIProvider()
        provider.generate_hook = lambda request: (
            "Photosynthesis converts light energy into chemical energy "
            "[biology.pdf, Page 1]. It also happens in kitchens [biology.pdf, Page 9]."
        )
        settings = make_settings(rag_top_k=5, rag_similarity_threshold=0.2)
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            document = seed_study_document(
                db,
                profile_id=profile.id,
                filename="biology.pdf",
                chunk_texts=[
                    "Photosynthesis converts light energy into chemical energy inside chloroplasts.",
                ],
            )
            other = seed_study_document(
                db,
                profile_id=profile.id,
                filename="unselected.pdf",
                chunk_texts=["Secret unselected facts about photosynthesis in volcanoes."],
            )
            profile_id, doc_id = profile.id, document.id

        matching_query = "photosynthesis converts light energy into chemical energy chloroplasts"
        with session_factory() as db:
            profile = db.get(Profile, profile_id)
            document = db.get(Document, doc_id)
            messages = self._conversation(matching_query)
            grounded = answer_with_documents(
                db=db,
                profile=profile,
                documents=[document],
                conversation_messages=messages,
                query=matching_query,
                language="en",
                ai_provider=provider,
                embedding_provider=embedding,
                settings=settings,
            )

        assert len(embedding.calls) == 1
        texts, task_type = embedding.calls[0]
        assert texts == [matching_query]
        assert task_type == "RETRIEVAL_QUERY"

        assert len(provider.requests) == 1
        request = provider.requests[0]
        assert request.messages == messages
        assert "Document-grounded answering rules" in request.system_instruction
        assert "[biology.pdf, Page 1]\nPhotosynthesis converts light energy" in request.system_instruction
        assert "unselected.pdf" not in request.system_instruction
        assert "volcanoes" not in request.system_instruction
        assert request.temperature == 0.3
        assert request.max_output_tokens == 2048

        assert grounded.text == (
            "Photosynthesis converts light energy into chemical energy "
            "[biology.pdf, Page 1]. It also happens in kitchens."
        )
        assert [c["page_number"] for c in grounded.citations] == [1]
        assert grounded.citations[0]["document_id"] == doc_id
        assert grounded.sources == grounded.citations
        assert grounded.raw_response.provider == "fake"

    def test_no_retrieved_excerpts_uses_no_excerpt_prompt_and_strips_markers(
        self, session_factory: sessionmaker[Session]
    ) -> None:
        embedding = FakeEmbeddingProvider()
        provider = ScriptedAIProvider(
            text=(
                "The selected materials do not cover photosynthesis "
                "[biology.pdf, Page 1].\n\nGeneral explanation: plants use light."
            )
        )
        settings = make_settings(rag_similarity_threshold=0.999)
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            document = seed_study_document(
                db,
                profile_id=profile.id,
                chunk_texts=["Algebraic geometry studies polynomial equations."],
            )
            grounded = answer_with_documents(
                db=db,
                profile=profile,
                documents=[document],
                conversation_messages=self._conversation(),
                query="What is photosynthesis?",
                language="en",
                ai_provider=provider,
                embedding_provider=embedding,
                settings=settings,
            )
        request = provider.requests[0]
        assert "No relevant excerpts were found" in request.system_instruction
        assert "Algebraic geometry" not in request.system_instruction
        assert "EXCERPTS" not in request.system_instruction
        assert grounded.citations == [] and grounded.sources == []
        assert "biology.pdf" not in grounded.text and "Page 1" not in grounded.text
        assert "General explanation" in grounded.text

    def test_answer_consisting_only_of_invented_citation_is_rejected(
        self, session_factory: sessionmaker[Session]
    ) -> None:
        embedding = FakeEmbeddingProvider()
        provider = ScriptedAIProvider(text="[biology.pdf, Page 99]")
        settings = make_settings(rag_similarity_threshold=0.999)
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            document = seed_study_document(
                db, profile_id=profile.id, chunk_texts=["Algebra notes about groups."]
            )
            with pytest.raises(AIInvalidResponseError):
                answer_with_documents(
                    db=db,
                    profile=profile,
                    documents=[document],
                    conversation_messages=self._conversation(),
                    query="What is photosynthesis?",
                    language="en",
                    ai_provider=provider,
                    embedding_provider=embedding,
                    settings=settings,
                )

    def test_missing_embedding_provider_fails_before_ai_call(
        self, session_factory: sessionmaker[Session]
    ) -> None:
        provider = ScriptedAIProvider()
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            document = seed_study_document(
                db, profile_id=profile.id, chunk_texts=["Photosynthesis notes."]
            )
            with pytest.raises(EmbeddingProviderNotConfiguredError):
                answer_with_documents(
                    db=db,
                    profile=profile,
                    documents=[document],
                    conversation_messages=self._conversation(),
                    query="What is photosynthesis?",
                    language="en",
                    ai_provider=provider,
                    embedding_provider=None,
                    settings=make_settings(),
                )
        assert provider.requests == []

    def test_embedding_dimension_mismatch_is_rejected(self, session_factory: sessionmaker[Session]) -> None:
        class WrongDimensionEmbedding(FakeEmbeddingProvider):
            def embed_text(self, text: str, *, task_type: Any = "RETRIEVAL_QUERY") -> list[float]:
                self.calls.append(([text], task_type))
                return [0.1, 0.2]

        provider = ScriptedAIProvider()
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            document = seed_study_document(
                db, profile_id=profile.id, chunk_texts=["Photosynthesis notes."]
            )
            with pytest.raises(AIInvalidResponseError):
                answer_with_documents(
                    db=db,
                    profile=profile,
                    documents=[document],
                    conversation_messages=self._conversation(),
                    query="What is photosynthesis?",
                    language="en",
                    ai_provider=provider,
                    embedding_provider=WrongDimensionEmbedding(),
                    settings=make_settings(),
                )
        assert provider.requests == []

    def test_embedding_and_ai_failures_propagate(
        self, session_factory: sessionmaker[Session]
    ) -> None:
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            document = seed_study_document(
                db, profile_id=profile.id, chunk_texts=["Photosynthesis notes."]
            )
            with pytest.raises(AIProviderRateLimitError):
                answer_with_documents(
                    db=db,
                    profile=profile,
                    documents=[document],
                    conversation_messages=self._conversation(),
                    query="What is photosynthesis?",
                    language="en",
                    ai_provider=ScriptedAIProvider(),
                    embedding_provider=FakeEmbeddingProvider(error=AIProviderRateLimitError()),
                    settings=make_settings(),
                )

    def test_context_budget_bounds_prompt_and_citations_to_included_chunks(
        self, session_factory: sessionmaker[Session]
    ) -> None:
        embedding = FakeEmbeddingProvider()
        provider = ScriptedAIProvider()
        settings = make_settings(
            rag_top_k=10,
            rag_similarity_threshold=0.0,
            rag_max_context_chars=1000,
        )

        captured: dict[str, Any] = {}

        def hook(request: Any) -> str:
            captured["instruction"] = request.system_instruction
            return "Answer [biology.pdf, Page 1] and [biology.pdf, Page 9]."

        provider.generate_hook = hook
        long_text = "Photosynthesis converts light energy into chemical energy. " * 16  # ~1000 chars
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            chunks = [
                {"content": f"Page {i} fact: {long_text}", "page_number": i}
                for i in range(1, 10)
            ]
            document = seed_ready_document(
                db,
                profile_id=profile.id,
                chunks=chunks,
                filename="biology.pdf",
                page_count=9,
            )
            grounded = answer_with_documents(
                db=db,
                profile=profile,
                documents=[document],
                conversation_messages=self._conversation(),
                query="photosynthesis light energy chemical energy",
                language="en",
                ai_provider=provider,
                embedding_provider=embedding,
                settings=settings,
            )

        instruction = captured["instruction"]
        assert len(instruction) <= MAX_SYSTEM_INSTRUCTION_CHARS
        included_pages = [c["page_number"] for c in grounded.sources]
        assert 1 <= len(included_pages) < 9  # bounded, not the whole document
        # Only included pages can be cited; the invented Page 9 is stripped if
        # it was not in the excerpt budget.
        cited_pages = [c["page_number"] for c in grounded.citations]
        assert set(cited_pages) <= set(included_pages)
        assert 9 not in cited_pages
        for page in included_pages:
            assert f"[biology.pdf, Page {page}]" in instruction
        for page in set(range(1, 10)) - set(included_pages):
            assert f"[biology.pdf, Page {page}]\n" not in instruction

    def test_language_instruction_is_passed_through(self, session_factory: sessionmaker[Session]) -> None:
        embedding = FakeEmbeddingProvider()
        provider = ScriptedAIProvider(text="பதில்")
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu", preferred_language="ta")
            document = seed_study_document(
                db, profile_id=profile.id, chunk_texts=["Photosynthesis notes about light energy."]
            )
            answer_with_documents(
                db=db,
                profile=profile,
                documents=[document],
                conversation_messages=self._conversation(),
                query="What is photosynthesis?",
                language="ta",
                ai_provider=provider,
                embedding_provider=embedding,
                settings=make_settings(),
            )
        assert "Tamil (தமிழ்)" in provider.requests[0].system_instruction

    def test_requires_documents_and_user_message(self, session_factory: sessionmaker[Session]) -> None:
        with session_factory() as db:
            profile = seed_profile(db, STUDENT_A, email="a@example.edu")
            with pytest.raises(ValueError):
                answer_with_documents(
                    db=db,
                    profile=profile,
                    documents=[],
                    conversation_messages=self._conversation(),
                    query="q",
                    language="en",
                    ai_provider=ScriptedAIProvider(),
                    embedding_provider=FakeEmbeddingProvider(),
                    settings=make_settings(),
                )
            document = seed_study_document(db, profile_id=profile.id, chunk_texts=["text"])
            with pytest.raises(ValueError):
                answer_with_documents(
                    db=db,
                    profile=profile,
                    documents=[document],
                    conversation_messages=[AIMessage(role="assistant", content="hi")],
                    query="q",
                    language="en",
                    ai_provider=ScriptedAIProvider(),
                    embedding_provider=FakeEmbeddingProvider(),
                    settings=make_settings(),
                )


# ---------------------------------------------------------------------------
# HTTP API: POST /documents/qa
# ---------------------------------------------------------------------------


def _qa(client: TestClient, question: str, ids: list[str], **extra: Any) -> Any:
    return client.post(
        "/api/v1/documents/qa",
        json={"question": question, "document_ids": ids, **extra},
    )


class TestDocumentQaEndpoint:
    def test_answers_with_citations_and_sources(self, rag_client: Any) -> None:
        client, embedding, provider, document, _ = rag_client
        provider.generate_hook = lambda request: (
            "Photosynthesis converts light energy into chemical energy inside "
            "chloroplasts [biology.pdf, Page 1]. Invented fact [biology.pdf, Page 77]."
        )
        response = _qa(
            client,
            "How does photosynthesis convert light energy into chemical energy inside chloroplasts?",
            [document.id],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["answer"] == (
            "Photosynthesis converts light energy into chemical energy inside "
            "chloroplasts [biology.pdf, Page 1]. Invented fact."
        )
        assert [c["page_number"] for c in body["citations"]] == [1]
        assert body["citations"][0]["document_id"] == document.id
        assert body["citations"][0]["label"] == "[biology.pdf, Page 1]"
        assert "chunk_index" in body["citations"][0]
        assert [s["page_number"] for s in body["sources"]] == [1]
        assert body["provider"] == "fake" and body["model"] == "fake-model"
        assert len(embedding.calls) == 1
        assert embedding.calls[0][1] == "RETRIEVAL_QUERY"

    def test_pptx_document_qa_citations(
        self, rag_client: Any, session_factory: sessionmaker[Session]
    ) -> None:
        client, embedding, provider, pdf_doc, profile = rag_client
        with session_factory() as db:
            pptx_doc = seed_study_document(
                db,
                profile_id=profile.id,
                filename="cells.pptx",
                file_type="pptx",
                chunk_texts=[
                    "Plant and animal cell organelles.",
                    "Mitochondria produce ATP energy for the cell through respiration.",
                ],
            )
            pptx_id = pptx_doc.id
        provider.generate_hook = lambda request: (
            "Mitochondria produce ATP [cells.pptx, Slide 2]."
        )
        response = _qa(
            client,
            "What do mitochondria produce?",
            [pdf_doc.id, pptx_id],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["answer"] == "Mitochondria produce ATP [cells.pptx, Slide 2]."
        assert body["citations"][0]["document_name"] == "cells.pptx"
        assert body["citations"][0]["slide_number"] == 2
        assert body["citations"][0]["page_number"] is None
        assert body["citations"][0]["file_type"] == "pptx"
        # The last AI request contained the PPTX slide marker.
        assert "[cells.pptx, Slide 2]" in provider.requests[-1].system_instruction

    def test_no_relevant_excerpts_returns_general_answer_without_citations(
        self, rag_client: Any
    ) -> None:
        client, _, provider, document, _ = rag_client
        provider.generate_hook = lambda request: (
            "The selected materials do not cover this. "
            "General explanation: cells store genetic information."
        )
        response = _qa(client, "Explain quantum chromodynamics.", [document.id])
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["citations"] == [] and body["sources"] == []
        assert "Document-grounded answering rules" in provider.requests[0].system_instruction
        assert "No relevant excerpts were found" in provider.requests[0].system_instruction

    def test_language_option_is_passed_to_grounded_prompt(
        self, rag_client: Any
    ) -> None:
        client, _, provider, document, _ = rag_client
        provider.generate_hook = lambda request: "Materials do not cover this."
        response = _qa(client, "photosynthesis", [document.id], language="ta")
        assert response.status_code == 200
        assert "Tamil (தமிழ்)" in provider.requests[0].system_instruction

    def test_embedding_provider_unconfigured_returns_503_before_ai(
        self, rag_client: Any
    ) -> None:
        client, _, provider, document, _ = rag_client

        def _raise() -> Any:
            raise EmbeddingProviderNotConfiguredError()

        client.app.dependency_overrides[get_embedding_provider] = _raise  # type: ignore[attr-defined]
        response = _qa(client, "What is photosynthesis?", [document.id])
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "embeddings_not_configured"
        assert provider.requests == []

    def test_embedding_and_ai_errors_map_to_safe_http_errors(
        self, rag_client: Any
    ) -> None:
        client, embedding, provider, document, _ = rag_client
        original_error = embedding.error
        embedding.error = AIProviderRateLimitError()
        response = _qa(client, "What is photosynthesis?", [document.id])
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "ai_rate_limited"
        assert provider.requests == []
        embedding.error = original_error

        provider.generate_hook = lambda request: AIInvalidResponseError("bad")
        response = _qa(client, "What is photosynthesis?", [document.id])
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "ai_invalid_response"

    def test_missing_foreign_and_unready_documents(
        self, rag_client: Any, session_factory: sessionmaker[Session]
    ) -> None:
        client, _, provider, document, profile = rag_client
        missing = _qa(client, "What?", ["does-not-exist"])
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "document_not_found"

        with session_factory() as db:
            other = seed_profile(db, "22222222-2222-2222-2222-222222222222", email="b@example.edu")
            other_doc = seed_study_document(db, profile_id=other.id, chunk_texts=["Other student's notes."])
            foreign_id = other_doc.id
            ready = db.get(Document, document.id)
            ready.status = "failed"
            db.commit()
        assert _qa(client, "What?", [foreign_id]).status_code == 404

        not_ready = _qa(client, "What?", [document.id])
        assert not_ready.status_code == 409
        assert not_ready.json()["error"]["code"] == "document_not_ready"
        assert provider.requests == []

    @pytest.mark.parametrize(
        "payload",
        [
            {"question": "   ", "document_ids": ["x"]},
            {"question": "x" * 4001, "document_ids": ["x"]},
            {"question": "What?", "document_ids": []},
            {"question": "What?", "document_ids": ["x"], "language": "fr"},
            {"question": "What?", "document_ids": ["x"], "extra": True},
            {"question": "What?", "document_ids": [1]},
            {"question": "What?", "document_ids": ["x"] * 11},
        ],
    )
    def test_invalid_payloads_are_rejected(self, rag_client: Any, payload: dict[str, Any]) -> None:
        client, _, provider, _, _ = rag_client
        response = client.post("/api/v1/documents/qa", json=payload)
        assert response.status_code == 422
        assert provider.requests == []

    def test_duplicate_document_ids_are_deduplicated(self, rag_client: Any) -> None:
        client, embedding, provider, document, _ = rag_client
        provider.generate_hook = lambda request: "Grounded [biology.pdf, Page 1]."
        response = _qa(client, "photosynthesis light energy", [document.id, f" {document.id} "])
        assert response.status_code == 200, response.text
        # Deduplicated list is accepted (not counted twice).
        assert len(embedding.calls) == 1
        request = DocumentQaRequest.model_validate(
            {"question": "q", "document_ids": [document.id, document.id]}
        )
        assert request.document_ids == [document.id]

    def test_per_student_rate_limit_returns_429_on_21st_question(
        self, rag_client: Any
    ) -> None:
        client, _, provider, document, _ = rag_client
        provider.generate_hook = lambda request: "Materials do not cover this."
        for _ in range(20):
            response = _qa(client, "What is photosynthesis?", [document.id])
            assert response.status_code == 200, response.text
        limited = _qa(client, "What is photosynthesis?", [document.id])
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert len(provider.requests) == 20


# ---------------------------------------------------------------------------
# Assistant integration: document selection, follow-ups, clearing
# ---------------------------------------------------------------------------


@pytest.fixture()
def assistant_env(
    session_factory: sessionmaker[Session],
    tmp_path: Path,
    student_a: Any,
) -> Any:
    student_id = getattr(student_a, "id", STUDENT_A)
    with session_factory() as db:
        profile = seed_profile(db, student_id, email="a@example.edu")
        document = seed_study_document(
            db,
            profile_id=profile.id,
            filename="biology.pdf",
            chunk_texts=[
                "Photosynthesis converts light energy into chemical energy inside chloroplasts.",
                "Cellular respiration releases energy from glucose in the mitochondria.",
            ],
        )
        pptx = seed_study_document(
            db,
            profile_id=profile.id,
            filename="cells.pptx",
            file_type="pptx",
            chunk_texts=["Mitochondria produce ATP energy for the cell."],
        )
        doc_id, pptx_id, profile_id = document.id, pptx.id, profile.id

    embedding = FakeEmbeddingProvider()
    provider = ScriptedAIProvider()
    client = build_client(session_factory, student_a)
    settings = make_settings(rag_top_k=5, rag_similarity_threshold=0.0, rag_max_context_chars=4000)
    override_document_deps(
        client,
        storage=LocalDocumentStorage(base_dir=tmp_path, bucket="study-materials"),
        embedding_provider=embedding,
        settings=settings,
        ai_provider=provider,
    )
    return SimpleNamespace(
        client=client,
        provider=provider,
        embedding=embedding,
        factory=session_factory,
        doc_id=doc_id,
        pptx_id=pptx_id,
        profile_id=profile_id,
    )


def _new_conversation(client: TestClient, **payload: Any) -> dict[str, Any]:
    response = client.post("/api/v1/assistant/conversations", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _send(client: TestClient, conversation_id: str, **payload: Any) -> Any:
    return client.post(
        f"/api/v1/assistant/conversations/{conversation_id}/messages", json=payload
    )


class TestAssistantDocumentGrounding:
    def test_message_with_documents_is_grounded_and_stores_citations(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: (
            "Photosynthesis converts light energy into chemical energy "
            "[biology.pdf, Page 1]. Unsupported [biology.pdf, Page 4]."
        )
        conversation = _new_conversation(env.client)
        assert conversation["active_document_ids"] == []

        response = _send(
            env.client,
            conversation["id"],
            content="What does photosynthesis do?",
            document_ids=[env.doc_id],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["conversation"]["active_document_ids"] == [env.doc_id]
        assert body["conversation"]["message_count"] == 2
        assistant = body["assistant_message"]
        assert assistant["content"] == (
            "Photosynthesis converts light energy into chemical energy "
            "[biology.pdf, Page 1]. Unsupported."
        )
        assert [c["page_number"] for c in assistant["citations"]] == [1]
        assert len(assistant["sources"]) == 2
        assert body["user_message"]["citations"] == []
        assert "biology.pdf" in env.provider.requests[-1].system_instruction
        assert env.provider.requests[-1].system_instruction.index("Document-grounded") >= 0
        assert env.embedding.calls[-1][1] == "RETRIEVAL_QUERY"

        detail = env.client.get(
            f"/api/v1/assistant/conversations/{conversation['id']}"
        )
        assert detail.status_code == 200
        detail_body = detail.json()
        assert detail_body["active_document_ids"] == [env.doc_id]
        assert len(detail_body["messages"]) == 2
        stored = detail_body["messages"][1]
        assert stored["role"] == "assistant"
        assert stored["citations"][0]["label"] == "[biology.pdf, Page 1]"
        assert len(stored["sources"]) == 2

        with env.factory() as db:
            messages = list(db.scalars(select(Message)).all())
            assert len(messages) == 2
            assert messages[1].citations is not None

    def test_follow_up_keeps_active_selection_and_history(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        responses = iter(
            [
                "First grounded answer [biology.pdf, Page 1].",
                "Second grounded answer [biology.pdf, Page 2].",
            ]
        )
        env.provider.generate_hook = lambda request: next(responses)
        conversation = _new_conversation(env.client)

        first = _send(
            env.client,
            conversation["id"],
            content="What does photosynthesis do?",
            document_ids=[env.doc_id],
        )
        assert first.status_code == 200
        calls_after_first = len(env.embedding.calls)

        follow_up = _send(
            env.client,
            conversation["id"],
            content="And what about respiration?",
        )
        assert follow_up.status_code == 200, follow_up.text
        body = follow_up.json()
        assert body["conversation"]["active_document_ids"] == [env.doc_id]
        assert body["conversation"]["message_count"] == 4
        assert body["assistant_message"]["content"] == (
            "Second grounded answer [biology.pdf, Page 2]."
        )
        # Selection persisted, so the follow-up was embedded and grounded again.
        assert len(env.embedding.calls) == calls_after_first + 1
        request = env.provider.requests[-1]
        assert [(m.role, m.content) for m in request.messages] == [
            ("user", "What does photosynthesis do?"),
            ("assistant", "First grounded answer [biology.pdf, Page 1]."),
            ("user", "And what about respiration?"),
        ]
        assert "Document-grounded answering rules" in request.system_instruction

    def test_empty_document_list_clears_selection_for_plain_chat(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: "Plain help."
        conversation = _new_conversation(env.client)
        grounded = _send(
            env.client,
            conversation["id"],
            content="What is photosynthesis?",
            document_ids=[env.doc_id],
        )
        assert grounded.status_code == 200
        embedding_calls = len(env.embedding.calls)

        plain = _send(
            env.client,
            conversation["id"],
            content="Give me a study tip.",
            document_ids=[],
        )
        assert plain.status_code == 200, plain.text
        body = plain.json()
        assert body["conversation"]["active_document_ids"] == []
        assert body["assistant_message"]["citations"] == []
        assert body["assistant_message"]["sources"] == []
        assert body["assistant_message"]["content"] == "Plain help."
        assert len(env.embedding.calls) == embedding_calls
        assert "Document-grounded answering rules" not in env.provider.requests[-1].system_instruction
        assert "EXCERPTS" not in env.provider.requests[-1].system_instruction

        # Subsequent message has no selection and stays plain.
        again = _send(env.client, conversation["id"], content="Another tip.")
        assert again.status_code == 200
        assert again.json()["conversation"]["active_document_ids"] == []
        assert len(env.embedding.calls) == embedding_calls

    def test_multi_document_selection_is_supported(self, assistant_env: Any) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: (
            "Energy is released [biology.pdf, Page 2] and ATP is made [cells.pptx, Slide 1]."
        )
        conversation = _new_conversation(env.client)
        response = _send(
            env.client,
            conversation["id"],
            content="energy ATP mitochondria",
            document_ids=[env.doc_id, env.pptx_id],
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["conversation"]["active_document_ids"] == [env.doc_id, env.pptx_id]
        labels = [c["label"] for c in body["assistant_message"]["citations"]]
        assert "[biology.pdf, Page 2]" in labels
        assert "[cells.pptx, Slide 1]" in labels
        instruction = env.provider.requests[-1].system_instruction
        assert "[biology.pdf, Page 2]" in instruction
        assert "[cells.pptx, Slide 1]" in instruction

    def test_foreign_or_missing_document_is_rejected_without_writes(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: "ok"
        with env.factory() as db:
            other = seed_profile(db, "22222222-2222-2222-2222-222222222222", email="b@example.edu")
            foreign = seed_study_document(db, profile_id=other.id, chunk_texts=["Foreign notes."])
            foreign_id = foreign.id
        conversation = _new_conversation(env.client)

        for bad_id, expected in ((foreign_id, 404), ("missing-id", 404)):
            response = _send(
                env.client,
                conversation["id"],
                content="What do my notes say?",
                document_ids=[bad_id],
            )
            assert response.status_code == expected
        # Active selection unchanged and no AI or message writes happened.
        detail = env.client.get(f"/api/v1/assistant/conversations/{conversation['id']}").json()
        assert detail["active_document_ids"] == []
        assert detail["messages"] == []
        assert env.provider.requests == []
        assert env.embedding.calls == []
        with env.factory() as db:
            assert db.scalar(select(Conversation).where(Conversation.id == conversation["id"])) is not None

    def test_unready_document_is_rejected_with_409(self, assistant_env: Any) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: "ok"
        with env.factory() as db:
            doc = db.get(Document, env.doc_id)
            doc.status = "embedding"
            db.commit()
        conversation = _new_conversation(env.client)
        response = _send(
            env.client,
            conversation["id"],
            content="What do my notes say?",
            document_ids=[env.doc_id],
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "document_not_ready"
        assert env.provider.requests == []
        detail = env.client.get(f"/api/v1/assistant/conversations/{conversation['id']}").json()
        assert detail["messages"] == [] and detail["active_document_ids"] == []

    def test_document_grounding_without_embeddings_returns_503_but_plain_chat_works(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: "Plain answer."
        # Simulate the real optional dependency when embeddings are unconfigured.
        env.client.app.dependency_overrides[get_optional_embedding_provider] = lambda: None  # type: ignore[attr-defined]
        conversation = _new_conversation(env.client)

        grounded = _send(
            env.client,
            conversation["id"],
            content="What is photosynthesis?",
            document_ids=[env.doc_id],
        )
        assert grounded.status_code == 503
        assert grounded.json()["error"]["code"] == "embeddings_not_configured"
        assert env.provider.requests == []

        plain = _send(env.client, conversation["id"], content="Hello")
        assert plain.status_code == 200, plain.text
        assert plain.json()["assistant_message"]["content"] == "Plain answer."
        assert plain.json()["conversation"]["active_document_ids"] == []

    def test_ai_failure_on_grounded_turn_writes_nothing(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: AIProviderRateLimitError()
        conversation = _new_conversation(env.client)
        response = _send(
            env.client,
            conversation["id"],
            content="What is photosynthesis?",
            document_ids=[env.doc_id],
        )
        assert response.status_code == 429
        detail = env.client.get(f"/api/v1/assistant/conversations/{conversation['id']}").json()
        assert detail["messages"] == []
        assert detail["active_document_ids"] == []
        with env.factory() as db:
            assert db.scalar(select(Message)) is None

    def test_invalid_document_ids_payload_rejected(self, assistant_env: Any) -> None:
        env = assistant_env
        conversation = _new_conversation(env.client)
        for ids in ([123], ["  "], ["x" * 65], ["id"] * 11):
            response = _send(env.client, conversation["id"], content="Hi", document_ids=ids)
            assert response.status_code == 422, (ids, response.text)

    def test_document_citation_survives_reload_from_database(
        self, assistant_env: Any
    ) -> None:
        env = assistant_env
        env.provider.generate_hook = lambda request: (
            "Respirations happens in mitochondria [biology.pdf, Page 2]."
        )
        conversation = _new_conversation(env.client, language="en")
        assert _send(
            env.client,
            conversation["id"],
            content="Where does respiration happen?",
            document_ids=[env.doc_id],
        ).status_code == 200
        # A brand new client (fresh dependency graph, same database) sees the
        # persisted selection, citations and sources.
        fresh = build_client(env.factory, SimpleNamespace(id=STUDENT_A, email="a@example.edu"))
        detail = fresh.get(f"/api/v1/assistant/conversations/{conversation['id']}").json()
        assert detail["active_document_ids"] == [env.doc_id]
        message = detail["messages"][1]
        assert message["citations"][0]["label"] == "[biology.pdf, Page 2]"
        assert message["citations"][0]["document_name"] == "biology.pdf"
        assert message["sources"][0]["page_number"] == 2
