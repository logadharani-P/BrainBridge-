"""Study-material tests: summaries, flashcards, practice questions, grading.

All AI output comes from ``ScriptedAIProvider`` (in memory); no test calls Gemini.
Documents are seeded directly as ready rows with real chunk rows so these tests
focus on generation validation, caching, dedupe, ownership and grading.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import (
    AIInvalidResponseError,
    AIProviderRateLimitError,
    AIProviderUnavailableError,
    DocumentNotReadyError,
    DocumentTooLargeToSummarizeError,
    SectionStructureUnavailableError,
)
from app.models.document import (
    Document,
    DocumentSummary,
    Flashcard,
    PracticeQuestion,
)
from app.models.profile import Profile
from app.schemas.ai import MAX_MESSAGE_CHARS
from app.schemas.study import (
    FlashcardGenerateRequest,
    PracticeQuestionGenerateRequest,
    PracticeSubmitRequest,
    SegmentNotes,
    ShortSummaryContent,
    SummaryGenerateRequest,
)
from app.services.storage import LocalDocumentStorage
from app.services.study import summaries as summaries_module
from app.services.study.flashcards import FlashcardService
from app.services.study.grounding import pack_chunks
from app.services.study.practice import PracticeQuestionService
from app.services.study.prompts import build_summary_final_request
from app.services.study.summaries import SummaryService
from tests.conftest import build_client
from tests.document_helpers import (
    FakeEmbeddingProvider,
    ScriptedAIProvider,
    make_settings,
    override_document_deps,
    seed_profile,
    seed_study_document,
)

STUDENT_A = "11111111-1111-1111-1111-111111111111"
STUDENT_B = "22222222-2222-2222-2222-222222222222"


def short_summary_dict(title: str = "Photosynthesis", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "title": title,
        "overview": "Plants turn light energy into chemical energy.",
        "key_points": ["Light energy is absorbed by chlorophyll.", "Glucose is produced."],
    }
    data.update(overrides)
    return data


def summary_section_dict(heading: str = "Photosynthesis", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "heading": heading,
        "summary": "This section explains how plants use light.",
        "key_points": ["Chloroplasts absorb light."],
    }
    data.update(overrides)
    return data


def flashcard_dict(question: str = "What is photosynthesis?", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "question": question,
        "answer": "Converting light energy into chemical energy.",
        "explanation": "It happens in chloroplasts.",
        "topic": "Plants",
        "page_number": 1,
        "slide_number": None,
    }
    data.update(overrides)
    return data


def mcq_dict(question: str = "Which organelle performs photosynthesis?", **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "question_type": "mcq",
        "question": question,
        "options": ["Nucleus", "Chloroplast", "Mitochondria", "Ribosome"],
        "correct_answer": "Chloroplast",
        "explanation": "Chloroplasts contain chlorophyll and absorb light.",
        "difficulty": "medium",
        "topic": "Cells",
        "page_number": 1,
        "slide_number": None,
    }
    data.update(overrides)
    return data


def open_dict(
    question: str = "Explain how glucose is produced.",
    question_type: str = "short_answer",
    **overrides: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "question_type": question_type,
        "question": question,
        "options": None,
        "correct_answer": "The Calvin cycle uses CO2 and energy to make glucose.",
        "explanation": "The Calvin cycle fixes carbon dioxide using ATP and NADPH.",
        "difficulty": "hard",
        "topic": "Photosynthesis",
        "page_number": 2,
        "slide_number": None,
    }
    data.update(overrides)
    return data


def error_body(response: Any) -> dict[str, Any]:
    return response.json()["error"]


# ---------------------------------------------------------------------------
# Shared test environment
# ---------------------------------------------------------------------------


class StudyEnv(SimpleNamespace):
    def seed_document(
        self,
        chunk_texts: list[str],
        *,
        filename: str = "biology.pdf",
        file_type: str = "pdf",
        section_titles: list[str | None] | None = None,
    ) -> str:
        with self.factory() as db:
            document = seed_study_document(
                db,
                profile_id=self.profile_id,
                chunk_texts=chunk_texts,
                filename=filename,
                file_type=file_type,
                section_titles=section_titles,
            )
            return document.id

    def make_second_client(self) -> TestClient:
        client = build_client(
            self.factory, SimpleNamespace(id=STUDENT_B, email="b@example.edu")
        )
        override_document_deps(
            client,
            storage=self.storage,
            embedding_provider=self.embedding,
            settings=self.settings,
            ai_provider=self.provider,
        )
        return client

    def db_count(self, model: Any) -> int:
        with self.factory() as db:
            return int(db.scalar(select(func.count(model.id))) or 0)


@pytest.fixture()
def env(
    session_factory: sessionmaker[Session],
    tmp_path: Path,
    student_a: Any,
) -> StudyEnv:
    student_id = getattr(student_a, "id", STUDENT_A)
    with session_factory() as db:
        profile = seed_profile(db, student_id, email="a@example.edu")
        profile_id = profile.id
    storage = LocalDocumentStorage(base_dir=tmp_path, bucket="study-materials")
    embedding = FakeEmbeddingProvider()
    provider = ScriptedAIProvider()
    settings = make_settings(
        summary_segment_chars=2000,
        summary_max_segments=40,
        rag_max_context_chars=4000,
    )
    client = build_client(session_factory, student_a)
    override_document_deps(
        client,
        storage=storage,
        embedding_provider=embedding,
        settings=settings,
        ai_provider=provider,
    )
    return StudyEnv(
        client=client,
        provider=provider,
        embedding=embedding,
        storage=storage,
        settings=settings,
        factory=session_factory,
        profile_id=profile_id,
        student_id=student_id,
    )


def service_env(env: StudyEnv, model: Any, **settings_overrides: Any) -> tuple[Any, Profile, Any]:
    """Build a service + detached profile + settings for direct service tests."""
    settings = make_settings(
        **{
            "summary_segment_chars": 2000,
            "summary_max_segments": 40,
            **settings_overrides,
        }
    )
    db = env.factory()
    profile = db.get(Profile, env.profile_id)
    assert profile is not None
    return model(db, settings), profile, settings


# ===========================================================================
# SUMMARIES — service-level generation strategies and validation
# ===========================================================================


class TestSummaryGeneration:
    def test_short_summary_single_pass_saves_sanitised_content(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            ["Photosynthesis converts light energy into chemical energy in chloroplasts."],
            section_titles=["Photosynthesis"],
        )
        env.provider.queue_structured(short_summary_dict(title="  Photosynthesis  "))

        service, profile, _ = service_env(env, SummaryService)
        try:
            result = service.generate(
                profile,
                doc_id,
                SummaryGenerateRequest(summary_type="short"),
                env.provider,
            )
        finally:
            service.db.close()

        assert result.cached is False
        assert result.summary.language == "en"
        assert result.summary.summary_type == "short"
        assert result.summary.content == {
            "title": "Photosynthesis",
            "overview": "Plants turn light energy into chemical energy.",
            "key_points": ["Light energy is absorbed by chlorophyll.", "Glucose is produced."],
        }
        assert result.summary.provider == "fake"
        assert result.summary.model == "fake-model"

        assert len(env.provider.structured_requests) == 1
        request, schema = env.provider.structured_requests[0]
        assert schema is ShortSummaryContent
        user_content = request.messages[-1].content
        assert "Document: biology.pdf" in user_content
        assert "[Page 1 | Section: Photosynthesis]" in user_content
        assert "Photosynthesis converts light energy" in user_content
        assert "write a SHORT summary" in request.system_instruction
        assert "Write everything in clear, natural English." in request.system_instruction
        assert "Use only facts supported by the excerpts" in request.system_instruction
        assert len(user_content) <= MAX_MESSAGE_CHARS
        # The full stored summary exists exactly once.
        assert env.db_count(DocumentSummary) == 1

    def test_language_defaults_to_profile_and_tamil_instruction(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis uses light energy."])
        with env.factory() as db:
            profile = db.get(Profile, env.profile_id)
            profile.preferred_language = "ta"
            db.commit()
        service, profile, _ = service_env(env, SummaryService)
        try:
            env.provider.queue_structured(short_summary_dict(title="ஒளிச்சேர்க்கை"))
            result = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
            )
            assert result.summary.language == "ta"
            assert "Tamil (தமிழ்)" in env.provider.structured_requests[-1][0].system_instruction

            env.provider.queue_structured(short_summary_dict(title="English title"))
            second = service.generate(
                profile,
                doc_id,
                SummaryGenerateRequest(summary_type="short", language="en"),
                env.provider,
            )
            assert second.summary.language == "en"
            assert second.summary.id != result.summary.id
        finally:
            service.db.close()

    def test_all_summary_types_are_sanitised_and_stored(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            [
                "Photosynthesis converts light energy into chemical energy in chloroplasts.",
                "Respiration releases energy from glucose in mitochondria.",
            ],
            section_titles=["Photosynthesis", "Respiration"],
        )
        cases: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
            (
                "detailed",
                {
                    "title": "Cell Energy",
                    "overview": "Two key processes.",
                    "sections": [
                        summary_section_dict("Photosynthesis"),
                        summary_section_dict("Respiration", key_points=["  ", "ATP is made."]),
                    ],
                },
                {
                    "title": "Cell Energy",
                    "overview": "Two key processes.",
                    "sections": [
                        {
                            "heading": "Photosynthesis",
                            "summary": "This section explains how plants use light.",
                            "key_points": ["Chloroplasts absorb light."],
                        },
                        {
                            "heading": "Respiration",
                            "summary": "This section explains how plants use light.",
                            "key_points": ["ATP is made."],
                        },
                    ],
                },
            ),
            (
                "key_points",
                {
                    "title": "Key Points",
                    "key_points": [
                        {"text": "Light is absorbed.", "page_number": 1, "slide_number": None},
                        {"text": "No page reference.", "page_number": None, "slide_number": None},
                        {"text": "Second page fact.", "page_number": 2},
                    ],
                },
                {
                    "title": "Key Points",
                    "key_points": [
                        {"text": "Light is absorbed.", "page_number": 1, "slide_number": None},
                        {"text": "No page reference.", "page_number": None, "slide_number": None},
                        {"text": "Second page fact.", "page_number": 2, "slide_number": None},
                    ],
                },
            ),
            (
                "definitions",
                {
                    "title": "Definitions",
                    "definitions": [
                        {"term": "Photosynthesis", "definition": "Making glucose from light.", "page_number": 1},
                        {"term": "Respiration", "definition": "Releasing energy.", "slide_number": None},
                    ],
                },
                {
                    "title": "Definitions",
                    "definitions": [
                        {
                            "term": "Photosynthesis",
                            "definition": "Making glucose from light.",
                            "page_number": 1,
                            "slide_number": None,
                        },
                        {
                            "term": "Respiration",
                            "definition": "Releasing energy.",
                            "page_number": None,
                            "slide_number": None,
                        },
                    ],
                },
            ),
            (
                "revision_notes",
                {
                    "title": "Revision Notes",
                    "quick_review": ["Chloroplasts absorb light.", "  "],
                    "sections": [
                        {"heading": "Energy", "notes": ["ATP stores energy.", "  "]},
                    ],
                },
                {
                    "title": "Revision Notes",
                    "quick_review": ["Chloroplasts absorb light."],
                    "sections": [{"heading": "Energy", "notes": ["ATP stores energy."]}],
                },
            ),
        ]
        service, profile, _ = service_env(env, SummaryService)
        try:
            for summary_type, ai_data, expected in cases:
                env.provider.queue_structured(ai_data)
                result = service.generate(
                    profile,
                    doc_id,
                    SummaryGenerateRequest(summary_type=summary_type),
                    env.provider,
                )
                assert result.summary.summary_type == summary_type
                assert result.summary.content == expected, summary_type
        finally:
            service.db.close()
        assert env.db_count(DocumentSummary) == len(cases)

    def test_summary_source_references_are_validated(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Page one text.", "Page two text."])
        bad_key_point_batches = [
            {"title": "T", "key_points": [{"text": "Fact", "page_number": 3}]},
            {"title": "T", "key_points": [{"text": "Fact", "page_number": 0}]},
            {"title": "T", "key_points": [{"text": "Fact", "page_number": 1, "slide_number": 1}]},
            {"title": "T", "key_points": [{"text": "Fact", "slide_number": 1}]},
            {"title": "T", "key_points": [{"text": "   "}]},
            {"title": "   ", "key_points": [{"text": "Fact"}]},
        ]
        service, profile, _ = service_env(env, SummaryService)
        try:
            for batch in bad_key_point_batches:
                env.provider.queue_structured(batch)
                with pytest.raises(AIInvalidResponseError):
                    service.generate(
                        profile,
                        doc_id,
                        SummaryGenerateRequest(summary_type="key_points"),
                        env.provider,
                    )
            bad_definitions = [
                {"title": "D", "definitions": [{"term": "A", "definition": "B", "page_number": 9}]},
                {"title": "D", "definitions": [{"term": "A", "definition": "B", "slide_number": 2}]},
                {"title": "D", "definitions": [{"term": "A", "definition": "   "}]},
            ]
            for batch in bad_definitions:
                env.provider.queue_structured(batch)
                with pytest.raises(AIInvalidResponseError):
                    service.generate(
                        profile,
                        doc_id,
                        SummaryGenerateRequest(summary_type="definitions"),
                        env.provider,
                    )
            # Validation failures never save a summary row.
            service.db.rollback()
            assert (
                service.db.scalar(
                    select(func.count(DocumentSummary.id)).where(
                        DocumentSummary.document_id == doc_id
                    )
                )
                == 0
            )
        finally:
            service.db.close()

    def test_summary_sanitisation_rejects_blank_content(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Cell text about mitochondria."])
        bad_batches = [
            ("short", short_summary_dict(title="   ")),
            ("short", short_summary_dict(overview="  ")),
            ("short", short_summary_dict(key_points=["  ", ""])),
            (
                "detailed",
                {"title": "T", "overview": "O", "sections": [summary_section_dict(summary="  ")]},
            ),
            ("revision_notes", {"title": "T", "quick_review": [" "], "sections": [{"heading": "H", "notes": ["n"]}]}),
            ("revision_notes", {"title": "T", "quick_review": ["q"], "sections": [{"heading": "H", "notes": [" "]}]}),
        ]
        service, profile, _ = service_env(env, SummaryService)
        try:
            for summary_type, batch in bad_batches:
                env.provider.queue_structured(batch)
                with pytest.raises(AIInvalidResponseError):
                    service.generate(
                        profile,
                        doc_id,
                        SummaryGenerateRequest(summary_type=summary_type),
                        env.provider,
                    )
        finally:
            service.db.close()
        assert env.db_count(DocumentSummary) == 0

    def test_cache_and_regenerate_keep_one_row_per_type_and_language(
        self, env: StudyEnv
    ) -> None:
        doc_id = env.seed_document(["Photosynthesis text."])
        service, profile, _ = service_env(env, SummaryService)
        try:
            env.provider.queue_structured(short_summary_dict(title="First"))
            first = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
            )
            assert first.cached is False
            calls = len(env.provider.structured_requests)

            cached = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
            )
            assert cached.cached is True
            assert cached.summary.id == first.summary.id
            assert cached.summary.content["title"] == "First"
            assert len(env.provider.structured_requests) == calls

            env.provider.queue_structured(short_summary_dict(title="Second"))
            regenerated = service.generate(
                profile,
                doc_id,
                SummaryGenerateRequest(summary_type="short", regenerate=True),
                env.provider,
            )
            assert regenerated.cached is False
            assert regenerated.summary.id == first.summary.id
            assert regenerated.summary.content["title"] == "Second"
            assert len(env.provider.structured_requests) == calls + 1
            assert env.db_count(DocumentSummary) == 1

            # Explicit regenerate endpoint path uses the same service rule.
            env.provider.queue_structured(short_summary_dict(title="Third"))
            out = service.regenerate(profile, doc_id, first.summary.id, env.provider)
            assert out.id == first.summary.id and out.content["title"] == "Third"
            assert env.db_count(DocumentSummary) == 1
        finally:
            service.db.close()


class TestSummaryMapReduce:
    def test_long_document_uses_map_then_reduce_covering_every_segment(
        self, env: StudyEnv
    ) -> None:
        # Three chunks of ~1400 chars each pack into three 2000-char segments.
        chunks = [
            f"SEGMENT-{index} " + ("photosynthesis light energy chloroplasts " * 34)
            for index in range(3)
        ]
        doc_id = env.seed_document(chunks)
        env.provider.queue_structured(
            SegmentNotes(notes=["note from segment one"]).model_dump(),
            SegmentNotes(notes=["note from segment two"]).model_dump(),
            SegmentNotes(notes=["note from segment three"]).model_dump(),
            short_summary_dict(title="Reduced summary"),
        )
        service, profile, _ = service_env(env, SummaryService)
        try:
            result = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
            )
        finally:
            service.db.close()

        assert result.summary.content["title"] == "Reduced summary"
        calls = env.provider.structured_requests
        assert [schema for _, schema in calls] == [
            SegmentNotes,
            SegmentNotes,
            SegmentNotes,
            ShortSummaryContent,
        ]
        map_requests = [request for request, _ in calls[:3]]
        for index, request in enumerate(map_requests, start=1):
            content = request.messages[-1].content
            assert f"Segment {index} of 3" in content
            assert f"SEGMENT-{index - 1}" in content
            assert len(content) <= MAX_MESSAGE_CHARS
        reduce_content = calls[-1][0].messages[-1].content
        assert "Intermediate notes extracted from the document" in reduce_content
        for note in (
            "note from segment one",
            "note from segment two",
            "note from segment three",
        ):
            assert f"- {note}" in reduce_content

    def test_notes_are_hierarchically_condensed_without_dropping_any(
        self, env: StudyEnv, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(summaries_module, "REDUCE_NOTES_MAX_CHARS", 250)
        monkeypatch.setattr(summaries_module, "REDUCE_GROUP_CHARS", 100)
        monkeypatch.setattr(summaries_module, "MAX_CONDENSE_ROUNDS", 6)
        doc_id = env.seed_document(
            [
                "ALPHA " + ("photosynthesis light energy chloroplasts " * 34),
                "BETA " + ("respiration glucose mitochondria " * 36),
            ]
        )
        map_call_count = 0
        condense_requests: list[Any] = []
        final_requests: list[Any] = []

        def hook(request: Any, schema: type[Any]) -> Any:
            nonlocal map_call_count
            content = request.messages[-1].content
            if schema is SegmentNotes:
                if "Segment " in content:
                    map_call_count += 1
                    return {
                        "notes": [
                            f"long map note {index} " + ("z" * 45) for index in range(4)
                        ]
                    }
                condense_requests.append(request)
                return {"notes": ["short"]}
            if schema is ShortSummaryContent:
                final_requests.append(request)
                return short_summary_dict(title="Condensed")
            raise AssertionError(f"unexpected schema {schema}")

        env.provider.structured_hook = hook
        service, profile, _ = service_env(env, SummaryService)
        try:
            result = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
            )
        finally:
            service.db.close()

        assert result.summary.content["title"] == "Condensed"
        # 2 segments -> 2 map calls, 8 long notes total, each exceeds the
        # monkeypatched 250-char reduce budget so all 8 notes are grouped and
        # condensed (1 note per group with a 100-char group budget).
        assert map_call_count == 2
        assert len(condense_requests) == 8
        assert len(final_requests) == 1
        for index, request in enumerate(condense_requests, start=1):
            content = request.messages[-1].content
            assert f"Note group {index} of 8" in content
            assert len(content) <= MAX_MESSAGE_CHARS
            assert "long map note" in content
        # Every one of the 8 map notes was included in a condense request.
        all_condense_text = "\n".join(r.messages[-1].content for r in condense_requests)
        assert all_condense_text.count("long map note") == 8
        # Final reduce step only sees the condensed notes (which fit the budget).
        final_material = final_requests[0].messages[-1].content
        assert final_material.count("- short") == 8
        assert "long map note" not in final_material

    def test_condense_that_makes_no_progress_fails_honestly(
        self, env: StudyEnv, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(summaries_module, "REDUCE_NOTES_MAX_CHARS", 200)
        monkeypatch.setattr(summaries_module, "REDUCE_GROUP_CHARS", 100)
        doc_id = env.seed_document(
            [
                "ALPHA " + ("photosynthesis light energy chloroplasts " * 34),
                "BETA " + ("respiration glucose mitochondria " * 36),
            ]
        )
        condense_calls = 0

        def hook(request: Any, schema: type[Any]) -> Any:
            nonlocal condense_calls
            content = request.messages[-1].content
            if schema is SegmentNotes:
                if "Segment " in content:
                    return {"notes": ["A" * 60, "B" * 60]}
                condense_calls += 1
                # Same size/count output -> no progress, must not loop forever.
                return {"notes": ["C" * 60]}
            raise AssertionError("final summary should not be reached")

        env.provider.structured_hook = hook
        service, profile, _ = service_env(env, SummaryService)
        try:
            with pytest.raises(DocumentTooLargeToSummarizeError):
                service.generate(
                    profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
                )
        finally:
            service.db.close()
        assert condense_calls >= 1
        assert env.db_count(DocumentSummary) == 0

    def test_document_exceeding_max_segments_is_rejected_before_ai(
        self, env: StudyEnv
    ) -> None:
        doc_id = env.seed_document(
            [
                "ALPHA " + ("photosynthesis light energy chloroplasts " * 34),
                "BETA " + ("respiration glucose mitochondria " * 36),
            ]
        )
        service, profile, _ = service_env(env, SummaryService, summary_max_segments=1)
        try:
            with pytest.raises(DocumentTooLargeToSummarizeError) as excinfo:
                service.generate(
                    profile, doc_id, SummaryGenerateRequest(summary_type="short"), env.provider
                )
            assert excinfo.value.code == "document_too_large_for_summary"
        finally:
            service.db.close()
        assert env.provider.structured_requests == []

    def test_pack_chunks_respects_segment_budget_and_order(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            [
                "One " + ("word " * 100),
                "Two " + ("terms " * 100),
                "Three " + ("facts " * 100),
            ]
        )
        with env.factory() as db:
            document = db.get(Document, doc_id)
            chunks = list(document.chunks) if document is not None else []
            ordered = sorted(chunks, key=lambda c: c.chunk_index)
            segments = pack_chunks(ordered, document, max_chars=700, max_segments=10)
        assert len(segments) == 3
        assert all(len(segment.text) <= 700 for segment in segments)
        assert [s.text.splitlines()[1].split()[0] for s in segments] == ["One", "Two", "Three"]
        for segment in segments:
            assert len(segment.chunks) == 1


class TestSectionSummary:
    def test_section_summary_summarises_each_titled_section(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            [
                "Photosynthesis converts light energy into chemical energy in chloroplasts.",
                "Cellular respiration releases energy from glucose in mitochondria.",
            ],
            section_titles=["Photosynthesis", "Respiration"],
        )
        env.provider.queue_structured(
            summary_section_dict("Photosynthesis", summary="Plants use light."),
            summary_section_dict("Respiration", summary="Cells release energy."),
        )
        service, profile, _ = service_env(env, SummaryService)
        try:
            result = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="section"), env.provider
            )
        finally:
            service.db.close()

        assert result.summary.content == {
            "sections": [
                {
                    "heading": "Photosynthesis",
                    "summary": "Plants use light.",
                    "key_points": ["Chloroplasts absorb light."],
                },
                {
                    "heading": "Respiration",
                    "summary": "Cells release energy.",
                    "key_points": ["Chloroplasts absorb light."],
                },
            ]
        }
        calls = env.provider.structured_requests
        assert len(calls) == 2
        assert "Section heading: Photosynthesis" in calls[0][0].messages[-1].content
        assert "Photosynthesis converts light energy" in calls[0][0].messages[-1].content
        assert "Respiration releases energy" not in calls[0][0].messages[-1].content
        assert "Section heading: Respiration" in calls[1][0].messages[-1].content
        assert "summarise ONLY the supplied section" in calls[0][0].system_instruction

    def test_section_summary_requires_section_titles(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Untitled text about cells and their organelles."])
        service, profile, _ = service_env(env, SummaryService)
        try:
            with pytest.raises(SectionStructureUnavailableError) as excinfo:
                service.generate(
                    profile, doc_id, SummaryGenerateRequest(summary_type="section"), env.provider
                )
            assert excinfo.value.status_code == 422
            assert excinfo.value.code == "section_structure_unavailable"
        finally:
            service.db.close()
        assert env.provider.structured_requests == []

    def test_section_summary_ignores_untitled_chunks_when_some_sections_exist(
        self, env: StudyEnv
    ) -> None:
        doc_id = env.seed_document(
            ["Untitled preface text.", "Section body text."],
            section_titles=[None, "Chapter One"],
        )
        env.provider.queue_structured(summary_section_dict("Chapter One"))
        service, profile, _ = service_env(env, SummaryService)
        try:
            result = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="section"), env.provider
            )
        finally:
            service.db.close()
        assert [s["heading"] for s in result.summary.content["sections"]] == ["Chapter One"]
        assert len(env.provider.structured_requests) == 1
        assert "Untitled preface" not in env.provider.structured_requests[0][0].messages[-1].content

    def test_more_than_fifteen_sections_is_rejected(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            [f"Content for section {i}." for i in range(16)],
            section_titles=[f"Section {i}" for i in range(16)],
        )
        service, profile, _ = service_env(env, SummaryService)
        try:
            with pytest.raises(DocumentTooLargeToSummarizeError) as excinfo:
                service.generate(
                    profile, doc_id, SummaryGenerateRequest(summary_type="section"), env.provider
                )
            assert "15 sections" in excinfo.value.message
        finally:
            service.db.close()
        assert env.provider.structured_requests == []

    def test_long_section_is_mapped_condensed_then_summarised(self, env: StudyEnv) -> None:
        section_a = "ALPHA " + ("photosynthesis light energy chloroplasts " * 34)
        section_b = "BETA " + ("respiration glucose mitochondria " * 36)
        doc_id = env.seed_document(
            [section_a, section_b], section_titles=["Long Section", "Long Section"]
        )
        seen: list[tuple[type[Any], Any]] = []

        def hook(request: Any, schema: type[Any]) -> Any:
            seen.append((schema, request))
            if schema is SegmentNotes:
                content = request.messages[-1].content
                if "Segment " in content:
                    return {"notes": ["section evidence note"]}
                return {"notes": ["condensed note"]}
            if schema is summaries_module.SummarySection:
                return summary_section_dict(
                    "Long Section", summary="  A long section summary.  ", key_points=["  ", "Point one."]
                )
            raise AssertionError(f"unexpected schema {schema}")

        env.provider.structured_hook = hook
        service, profile, _ = service_env(env, SummaryService)
        try:
            result = service.generate(
                profile, doc_id, SummaryGenerateRequest(summary_type="section"), env.provider
            )
        finally:
            service.db.close()

        assert result.summary.content["sections"] == [
            {
                "heading": "Long Section",
                "summary": "A long section summary.",
                "key_points": ["Point one."],
            }
        ]
        schemas = [schema for schema, _ in seen]
        assert schemas == [SegmentNotes, SegmentNotes, summaries_module.SummarySection]
        final_request = seen[-1][1]
        final_content = final_request.messages[-1].content
        assert "Intermediate notes extracted from this section" in final_content
        assert final_content.count("- section evidence note") == 2

    def test_section_with_oversized_single_chunk_is_rejected(self, env: StudyEnv) -> None:
        # A single formatted chunk larger than SUMMARY_SEGMENT_CHARS is rejected
        # rather than silently truncated.
        doc_id = env.seed_document(
            ["X" * 1950], section_titles=["Oversized"]
        )
        # 1950 content + "[Page 1 | Section: Oversized]\n" = 1985 < 2000, so use
        # a 5-digit-style long section title to push it over the 2000 budget.
        with env.factory() as db:
            doc = db.get(Document, doc_id)
            chunk = doc.chunks[0]
            chunk.section_title = "S" * 120
            chunk.content = "X" * 1900
            db.commit()
            assert len(f"[Page 1 | Section: {'S' * 120}]\n" + "X" * 1900) > 2000
        service, profile, _ = service_env(env, SummaryService)
        try:
            with pytest.raises(DocumentTooLargeToSummarizeError):
                service.generate(
                    profile, doc_id, SummaryGenerateRequest(summary_type="section"), env.provider
                )
        finally:
            service.db.close()
        assert env.provider.structured_requests == []


# ===========================================================================
# STUDY MATERIAL HTTP API — summaries
# ===========================================================================


class TestSummaryApi:
    def test_generate_cache_regenerate_list_get_delete(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis converts light energy in chloroplasts."])
        env.provider.queue_structured(short_summary_dict(title="First"))
        first = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert first.status_code == 200, first.text
        first_body = first.json()
        assert first_body["cached"] is False
        summary = first_body["summary"]
        assert summary["summary_type"] == "short"
        assert summary["language"] == "en"
        assert summary["content"]["title"] == "First"
        assert summary["provider"] == "fake" and summary["model"] == "fake-model"
        summary_id = summary["id"]
        assert len(env.provider.structured_requests) == 1

        cached = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert cached.status_code == 200
        assert cached.json()["cached"] is True
        assert cached.json()["summary"]["id"] == summary_id
        assert len(env.provider.structured_requests) == 1

        env.provider.queue_structured(short_summary_dict(title="Regenerated"))
        regen = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries",
            json={"summary_type": "short", "regenerate": True},
        )
        assert regen.status_code == 200
        assert regen.json()["cached"] is False
        assert regen.json()["summary"]["id"] == summary_id
        assert regen.json()["summary"]["content"]["title"] == "Regenerated"
        assert len(env.provider.structured_requests) == 2

        # Explicit regenerate endpoint.
        env.provider.queue_structured(short_summary_dict(title="Again"))
        again = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries/{summary_id}/regenerate"
        )
        assert again.status_code == 200, again.text
        assert again.json()["id"] == summary_id
        assert again.json()["content"]["title"] == "Again"

        # A different language is stored separately.
        env.provider.queue_structured(short_summary_dict(title="தமிழ்"))
        tamil = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries",
            json={"summary_type": "short", "language": "ta"},
        )
        assert tamil.status_code == 200
        tamil_summary = tamil.json()["summary"]
        assert tamil_summary["language"] == "ta"
        assert tamil_summary["id"] != summary_id
        assert "Tamil (தமிழ்)" in env.provider.structured_requests[-1][0].system_instruction

        listing = env.client.get(f"/api/v1/documents/{doc_id}/summaries")
        assert listing.status_code == 200
        assert listing.json()["total"] == 2
        assert {item["language"] for item in listing.json()["items"]} == {"en", "ta"}

        got = env.client.get(f"/api/v1/documents/{doc_id}/summaries/{summary_id}")
        assert got.status_code == 200 and got.json()["content"]["title"] == "Again"
        assert (
            env.client.get(f"/api/v1/documents/{doc_id}/summaries/missing").status_code
            == 404
        )

        deleted = env.client.delete(f"/api/v1/documents/{doc_id}/summaries/{summary_id}")
        assert deleted.status_code == 204 and deleted.content == b""
        assert (
            env.client.get(f"/api/v1/documents/{doc_id}/summaries/{summary_id}").status_code
            == 404
        )
        assert env.client.get(f"/api/v1/documents/{doc_id}/summaries").json()["total"] == 1
        assert env.db_count(DocumentSummary) == 1

        # Deleting a summary through another document's path is a 404.
        other_doc = env.seed_document(["Other document text about cells."])
        assert (
            env.client.delete(
                f"/api/v1/documents/{other_doc}/summaries/{tamil_summary['id']}"
            ).status_code
            == 404
        )

    @pytest.mark.parametrize(
        "payload",
        [
            {"summary_type": "bogus"},
            {},
            {"summary_type": "short", "language": "fr"},
            {"summary_type": "short", "extra": 1},
            {"summary_type": "short", "language": "en", "regenerate": "maybe"},
        ],
    )
    def test_summary_request_validation(self, env: StudyEnv, payload: dict[str, Any]) -> None:
        doc_id = env.seed_document(["Cell text."])
        response = env.client.post(f"/api/v1/documents/{doc_id}/summaries", json=payload)
        assert response.status_code == 422
        assert env.provider.structured_requests == []

    def test_summary_on_unready_unknown_or_foreign_document(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Cell text about energy."])
        with env.factory() as db:
            doc = db.get(Document, doc_id)
            doc.status = "queued"
            db.commit()
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert response.status_code == 409
        assert error_body(response)["code"] == "document_not_ready"

        assert (
            env.client.post(
                "/api/v1/documents/nope/summaries", json={"summary_type": "short"}
            ).status_code
            == 404
        )
        assert env.client.get("/api/v1/documents/nope/summaries").status_code == 404
        other_client = env.make_second_client()
        assert (
            other_client.post(
                f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
            ).status_code
            == 404
        )
        assert other_client.get(f"/api/v1/documents/{doc_id}/summaries").status_code == 404
        assert env.provider.structured_requests == []

    def test_invalid_ai_output_returns_502_and_saves_nothing(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Cell text about mitochondria."])
        env.provider.structured_hook = lambda request, schema: AIInvalidResponseError()
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert response.status_code == 502
        assert error_body(response)["code"] == "ai_invalid_response"
        assert error_body(response)["message"] == AIInvalidResponseError.message
        assert "Traceback" not in response.text
        assert env.db_count(DocumentSummary) == 0
        assert env.client.get(f"/api/v1/documents/{doc_id}/summaries").json()["total"] == 0

        # Content that passes JSON parsing but fails semantic sanitising is also rejected.
        env.provider.structured_hook = None
        env.provider.queue_structured(short_summary_dict(title="   "))
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert response.status_code == 502
        assert env.db_count(DocumentSummary) == 0

    def test_section_summary_without_structure_returns_422(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Plain text with no headings."])
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "section"}
        )
        assert response.status_code == 422
        assert error_body(response)["code"] == "section_structure_unavailable"
        assert env.provider.structured_requests == []

    def test_summary_per_student_rate_limit(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Cell text about chloroplasts."])
        env.provider.queue_structured(short_summary_dict())
        for index in range(30):
            response = env.client.post(
                f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
            )
            assert response.status_code == 200, (index, response.text)
        blocked = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        )
        assert blocked.status_code == 429
        assert error_body(blocked)["code"] == "rate_limited"
        assert len(env.provider.structured_requests) == 1


# ===========================================================================
# FLASHCARDS
# ===========================================================================


class TestFlashcardApi:
    def test_generate_list_get_delete(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            [
                "Photosynthesis converts light energy into chemical energy in chloroplasts.",
                "Cellular respiration releases energy from glucose in mitochondria.",
            ]
        )
        env.provider.queue_structured(
            {
                "flashcards": [
                    flashcard_dict("What is photosynthesis?", page_number=1),
                    flashcard_dict(
                        "Where does respiration happen?",
                        answer="In the mitochondria.",
                        explanation=None,
                        topic=None,
                        page_number=2,
                    ),
                ]
            }
        )
        created = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 2}
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["created_count"] == 2
        assert body["skipped_count"] == 0
        assert body["total_count"] == 2
        cards = body["flashcards"]
        assert [c["question"] for c in cards] == [
            "What is photosynthesis?",
            "Where does respiration happen?",
        ]
        assert cards[0]["answer"] == "Converting light energy into chemical energy."
        assert cards[0]["explanation"] == "It happens in chloroplasts."
        assert cards[0]["topic"] == "Plants"
        assert cards[0]["page_number"] == 1 and cards[0]["slide_number"] is None
        assert cards[1]["explanation"] is None and cards[1]["topic"] is None
        assert cards[1]["page_number"] == 2
        assert all(c["language"] == "en" for c in cards)
        assert all("provider" not in c and "model" not in c for c in cards)
        assert env.db_count(Flashcard) == 2

        request, schema = env.provider.structured_requests[0]
        from app.schemas.study import FlashcardBatch

        assert schema is FlashcardBatch
        assert "create exactly 2 flashcards" in request.system_instruction
        assert "[Page N]" in request.system_instruction
        assert "[Page 1]" in request.messages[-1].content
        assert "[Page 2]" in request.messages[-1].content
        assert "Create 2 flashcards." in request.messages[-1].content

        listing = env.client.get(f"/api/v1/documents/{doc_id}/flashcards")
        assert listing.status_code == 200
        assert listing.json()["total"] == 2
        assert listing.json()["limit"] == 50 and listing.json()["offset"] == 0

        page = env.client.get(
            f"/api/v1/documents/{doc_id}/flashcards", params={"limit": 1, "offset": 1}
        )
        assert page.status_code == 200
        assert page.json()["total"] == 2 and len(page.json()["items"]) == 1
        assert page.json()["limit"] == 1 and page.json()["offset"] == 1
        first_page = env.client.get(
            f"/api/v1/documents/{doc_id}/flashcards", params={"limit": 1, "offset": 0}
        ).json()
        assert {first_page["items"][0]["id"], page.json()["items"][0]["id"]} == {
            cards[0]["id"],
            cards[1]["id"],
        }

        card_id = cards[0]["id"]
        fetched = env.client.get(f"/api/v1/documents/{doc_id}/flashcards/{card_id}")
        assert fetched.status_code == 200
        assert fetched.json()["question"] == "What is photosynthesis?"

        deleted = env.client.delete(f"/api/v1/documents/{doc_id}/flashcards/{card_id}")
        assert deleted.status_code == 204
        assert (
            env.client.get(f"/api/v1/documents/{doc_id}/flashcards/{card_id}").status_code
            == 404
        )
        assert env.client.get(f"/api/v1/documents/{doc_id}/flashcards").json()["total"] == 1
        assert env.db_count(Flashcard) == 1

        # Deleting an already deleted card reports 404.
        assert (
            env.client.delete(f"/api/v1/documents/{doc_id}/flashcards/{card_id}").status_code
            == 404
        )

    def test_tamil_language_and_prompt(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis uses light energy."])
        env.provider.queue_structured(
            {
                "flashcards": [
                    flashcard_dict(
                        "ஒளிச்சேர்க்கை என்றால் என்ன?",
                        answer="ஒளிச் சக்தியை வேதிச் சக்தியாக மாற்றுதல்.",
                        language=None,
                    )
                ]
            }
        )
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards",
            json={"count": 1, "language": "ta"},
        )
        assert response.status_code == 200, response.text
        card = response.json()["flashcards"][0]
        assert card["language"] == "ta"
        assert card["question"] == "ஒளிச்சேர்க்கை என்றால் என்ன?"
        assert "Tamil (தமிழ்)" in env.provider.structured_requests[0][0].system_instruction

    def test_deduplication_within_batch_existing_and_count_cap(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis converts light energy."])
        # First generation stores Q1.
        env.provider.queue_structured({"flashcards": [flashcard_dict("What is photosynthesis?")]})
        first = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        ).json()
        assert first["created_count"] == 1 and first["total_count"] == 1

        # Existing duplicate (different case/spacing) + 4 fresh candidates, but
        # count=3 caps how many new cards are stored.
        env.provider.queue_structured(
            {
                "flashcards": [
                    flashcard_dict("  what is   PHOTOSYNTHESIS? "),
                    flashcard_dict("What is cellular respiration?"),
                    flashcard_dict("What are chloroplasts?"),
                    flashcard_dict("Where is chlorophyll found?"),
                    flashcard_dict("What is glucose?"),
                ]
            }
        )
        second = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 3}
        ).json()
        assert second["created_count"] == 3
        assert second["skipped_count"] == 1
        assert second["total_count"] == 4
        assert [c["question"] for c in second["flashcards"]] == [
            "What is cellular respiration?",
            "What are chloroplasts?",
            "Where is chlorophyll found?",
        ]

        # Within-batch duplicates are skipped and existing ones still filtered.
        env.provider.queue_structured(
            {
                "flashcards": [
                    flashcard_dict("What are chloroplasts?"),
                    flashcard_dict("What is the stroma?"),
                    flashcard_dict("  WHAT IS THE STROMA?  "),
                    flashcard_dict("What is a thylakoid?"),
                ]
            }
        )
        third = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 5}
        ).json()
        assert third["created_count"] == 2
        assert third["skipped_count"] == 2
        assert third["total_count"] == 6
        assert [c["question"] for c in third["flashcards"]] == [
            "What is the stroma?",
            "What is a thylakoid?",
        ]
        stored_questions = [
            c["question"]
            for c in env.client.get(f"/api/v1/documents/{doc_id}/flashcards").json()["items"]
        ]
        assert len(stored_questions) == len(set(stored_questions)) == 6

    @pytest.mark.parametrize(
        "bad_card",
        [
            flashcard_dict(page_number=None),  # missing PDF page reference
            flashcard_dict(page_number=3),  # beyond the 2-page document
            flashcard_dict(page_number=0),
            flashcard_dict(slide_number=1),  # slide reference on a PDF
            flashcard_dict(question="   "),
            flashcard_dict(answer="   "),
            flashcard_dict(page_number=None, slide_number=None),
        ],
    )
    def test_invalid_flashcard_output_is_rejected_and_nothing_saved(
        self, env: StudyEnv, bad_card: dict[str, Any]
    ) -> None:
        doc_id = env.seed_document(["Page one text.", "Page two text."])
        env.provider.queue_structured({"flashcards": [bad_card]})
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        )
        assert response.status_code == 502, response.text
        assert error_body(response)["code"] == "ai_invalid_response"
        assert env.db_count(Flashcard) == 0
        assert env.client.get(f"/api/v1/documents/{doc_id}/flashcards").json()["total"] == 0

    def test_provider_errors_return_safe_statuses(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis text."])
        env.provider.structured_hook = lambda request, schema: AIProviderRateLimitError()
        limited = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        )
        assert limited.status_code == 429
        assert error_body(limited)["code"] == "ai_rate_limited"
        env.provider.structured_hook = lambda request, schema: AIProviderUnavailableError()
        down = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        )
        assert down.status_code == 502
        assert error_body(down)["code"] == "ai_unavailable"
        assert "Traceback" not in down.text
        assert env.db_count(Flashcard) == 0

    def test_pptx_flashcards_use_slide_references(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            ["Cell overview slide.", "Mitochondria make ATP energy."],
            filename="cells.pptx",
            file_type="pptx",
        )
        env.provider.queue_structured(
            {
                "flashcards": [
                    flashcard_dict(
                        "Which organelle makes ATP?",
                        answer="Mitochondria.",
                        page_number=None,
                        slide_number=2,
                    )
                ]
            }
        )
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        )
        assert response.status_code == 200, response.text
        card = response.json()["flashcards"][0]
        assert card["slide_number"] == 2 and card["page_number"] is None
        request = env.provider.structured_requests[0][0]
        assert "[Slide N]" in request.system_instruction
        assert "[Slide 2]" in request.messages[-1].content

        # A PDF-style page reference is rejected for presentations.
        env.provider.queue_structured(
            {
                "flashcards": [
                    flashcard_dict("Which organelle makes ATP?", page_number=1, slide_number=None)
                ]
            }
        )
        bad = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        )
        assert bad.status_code == 502
        assert env.db_count(Flashcard) == 1

    def test_multiple_segments_split_requested_count(self, env: StudyEnv) -> None:
        # Two ~1400 char chunks -> two segments -> count 3 split 2 + 1.
        doc_id = env.seed_document(
            [
                "ALPHA " + ("photosynthesis light energy " * 48),
                "BETA " + ("respiration glucose mitochondria " * 38),
            ]
        )

        def hook(request: Any, schema: type[Any]) -> Any:
            content = request.messages[-1].content
            if "[Page 1]" in content and "[Page 2]" in content:
                raise AssertionError("segments should not mix pages here")
            page = 1 if "[Page 1]" in content else 2
            requested = 2 if "Create 2 flashcards." in content else 1
            return {
                "flashcards": [
                    flashcard_dict(f"Page {page} question {i}", page_number=page)
                    for i in range(requested)
                ]
            }

        env.provider.structured_hook = hook
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 3}
        )
        assert response.status_code == 200, response.text
        assert response.json()["created_count"] == 3
        prompts = [r.messages[-1].content for r, _ in env.provider.structured_requests]
        assert len(prompts) == 2
        assert any("Create 2 flashcards." in p and "[Page 1]" in p for p in prompts)
        assert any("Create 1 flashcards." in p and "[Page 2]" in p for p in prompts)

    def test_flashcard_request_validation_and_unready(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis text."])
        with env.factory() as db:
            doc = db.get(Document, doc_id)
            doc.status = "failed"
            db.commit()
        not_ready = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        )
        assert not_ready.status_code == 409
        assert error_body(not_ready)["code"] == "document_not_ready"

        ready_doc = env.seed_document(["Another text about cells."])
        for payload in (
            {"count": 0},
            {"count": 31},
            {"count": 1, "language": "fr"},
            {"count": 1, "extra": True},
            {"count": "many"},
        ):
            assert (
                env.client.post(
                    f"/api/v1/documents/{ready_doc}/flashcards", json=payload
                ).status_code
                == 422
            ), payload
        assert env.provider.structured_requests == []
        assert env.client.get("/api/v1/documents/missing/flashcards").status_code == 404
        assert (
            env.client.get(f"/api/v1/documents/{ready_doc}/flashcards/missing").status_code
            == 404
        )
        assert (
            env.client.delete(f"/api/v1/documents/{ready_doc}/flashcards/missing").status_code
            == 404
        )

    def test_flashcard_per_student_rate_limit(self, env: StudyEnv) -> None:
        for index in range(15):
            response = env.client.post(
                "/api/v1/documents/missing/flashcards", json={"count": 1}
            )
            assert response.status_code == 404, (index, response.text)
        blocked = env.client.post(
            "/api/v1/documents/missing/flashcards", json={"count": 1}
        )
        assert blocked.status_code == 429
        assert error_body(blocked)["code"] == "rate_limited"


# ===========================================================================
# PRACTICE QUESTIONS
# ===========================================================================


class TestPracticeApi:
    def _generate_two(
        self, env: StudyEnv, doc_id: str, **request_overrides: Any
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        env.provider.queue_structured(
            {"questions": [mcq_dict(), open_dict()]}
        )
        payload = {"count": 2, **request_overrides}
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json=payload
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["created_count"] == 2
        assert body["skipped_count"] == 0
        assert body["total_count"] == 2
        questions = body["questions"]
        for question in questions:
            assert "correct_answer" not in question
            assert "explanation" not in question
        assert [q["question_type"] for q in questions] == ["mcq", "short_answer"]
        return questions[0], questions[1]

    def test_generate_hides_answers_until_submit_and_grades(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            [
                "Chloroplasts perform photosynthesis in plant cells.",
                "The Calvin cycle fixes carbon dioxide to produce glucose.",
            ]
        )
        mcq, open_q = self._generate_two(env, doc_id)
        assert mcq["options"] == ["Nucleus", "Chloroplast", "Mitochondria", "Ribosome"]
        assert mcq["difficulty"] == "medium" and mcq["topic"] == "Cells"
        assert mcq["page_number"] == 1 and mcq["slide_number"] is None
        assert open_q["options"] is None
        assert open_q["page_number"] == 2
        assert open_q["language"] == "en"
        assert all("correct_answer" not in q for q in (mcq, open_q))
        assert all("explanation" not in q for q in (mcq, open_q))

        request, schema = env.provider.structured_requests[0]
        from app.schemas.study import PracticeQuestionBatch

        assert schema is PracticeQuestionBatch
        assert "practice questions, not real exam questions" in request.system_instruction
        assert "Allowed question types for this request: mcq, short_answer" in request.system_instruction
        assert "exactly 4 plausible options" in request.system_instruction
        assert "[Page 1]" in request.messages[-1].content

        listing = env.client.get(f"/api/v1/documents/{doc_id}/practice-questions")
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 2 and len(body["items"]) == 2
        for item in body["items"]:
            assert "correct_answer" not in item and "explanation" not in item

        page_one = env.client.get(
            f"/api/v1/documents/{doc_id}/practice-questions",
            params={"limit": 1, "offset": 0},
        ).json()
        page_two = env.client.get(
            f"/api/v1/documents/{doc_id}/practice-questions",
            params={"limit": 1, "offset": 1},
        ).json()
        assert page_two["total"] == 2 and page_two["limit"] == 1 and page_two["offset"] == 1
        # Both generated questions were created in the same transaction, so
        # pagination is deterministic (created_at, id) rather than insertion order.
        assert {page_one["items"][0]["id"], page_two["items"][0]["id"]} == {
            mcq["id"],
            open_q["id"],
        }

        fetched = env.client.get(
            f"/api/v1/documents/{doc_id}/practice-questions/{mcq['id']}"
        )
        assert fetched.status_code == 200
        assert "correct_answer" not in fetched.json() and "explanation" not in fetched.json()
        assert fetched.json()["options"] == mcq["options"]

        submitted = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions/submit",
            json={
                "answers": [
                    {"question_id": mcq["id"], "answer": "  Chloroplast  "},
                    {"question_id": open_q["id"], "answer": "My attempt at the Calvin cycle."},
                ]
            },
        )
        assert submitted.status_code == 200, submitted.text
        result = submitted.json()
        assert result["total_submitted"] == 2
        assert result["auto_graded_total"] == 1
        assert result["auto_graded_correct"] == 1
        assert result["self_review_total"] == 1
        assert [r["question_id"] for r in result["results"]] == [mcq["id"], open_q["id"]]
        first, second = result["results"]
        assert first["question_type"] == "mcq"
        assert first["grading"] == "auto"
        assert first["is_correct"] is True
        assert first["submitted_answer"] == "Chloroplast"
        assert first["correct_answer"] == "Chloroplast"
        assert first["explanation"] == "Chloroplasts contain chlorophyll and absorb light."
        assert second["question_type"] == "short_answer"
        assert second["grading"] == "self_review"
        assert second["is_correct"] is None
        assert second["submitted_answer"] == "My attempt at the Calvin cycle."
        assert second["correct_answer"] == "The Calvin cycle uses CO2 and energy to make glucose."
        assert "Calvin cycle" in second["explanation"]

        # Wrong MCQ answer and blank open answer, submitted in reverse order.
        wrong = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions/submit",
            json={
                "answers": [
                    {"question_id": open_q["id"], "answer": ""},
                    {"question_id": mcq["id"], "answer": "Nucleus"},
                ]
            },
        )
        assert wrong.status_code == 200
        wrong_body = wrong.json()
        assert wrong_body["total_submitted"] == 2
        assert wrong_body["auto_graded_total"] == 1
        assert wrong_body["auto_graded_correct"] == 0
        assert wrong_body["self_review_total"] == 1
        assert [r["question_id"] for r in wrong_body["results"]] == [open_q["id"], mcq["id"]]
        assert wrong_body["results"][0]["submitted_answer"] == ""
        assert wrong_body["results"][0]["is_correct"] is None
        assert wrong_body["results"][1]["is_correct"] is False
        assert wrong_body["results"][1]["submitted_answer"] == "Nucleus"
        assert wrong_body["results"][1]["correct_answer"] == "Chloroplast"

        # Grading is case-sensitive against the option text.
        case_wrong = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions/submit",
            json={"answers": [{"question_id": mcq["id"], "answer": "chloroplast"}]},
        )
        assert case_wrong.json()["results"][0]["is_correct"] is False

    def test_submit_rejects_invalid_or_foreign_answers(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Chloroplasts perform photosynthesis."])
        other_doc_id = env.seed_document(["Mitochondria make ATP energy."])
        env.provider.queue_structured({"questions": [mcq_dict(page_number=1)]})
        mcq = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        ).json()["questions"][0]
        env.provider.queue_structured(
            {"questions": [mcq_dict("Other document question?", page_number=1)]}
        )
        other_q = env.client.post(
            f"/api/v1/documents/{other_doc_id}/practice-questions", json={"count": 1}
        ).json()["questions"][0]

        # Question from another document of the same student cannot be submitted here.
        from_other_doc = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions/submit",
            json={"answers": [{"question_id": other_q["id"], "answer": "Chloroplast"}]},
        )
        assert from_other_doc.status_code == 404
        assert error_body(from_other_doc)["code"] == "practice_question_not_found"

        # Unknown id alongside a valid one rejects the whole submission.
        mixed = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions/submit",
            json={
                "answers": [
                    {"question_id": mcq["id"], "answer": "Chloroplast"},
                    {"question_id": "unknown-id", "answer": "x"},
                ]
            },
        )
        assert mixed.status_code == 404

        # Duplicate question ids, empty answers, blank ids and extras are 422.
        for payload in (
            {
                "answers": [
                    {"question_id": mcq["id"], "answer": "Chloroplast"},
                    {"question_id": mcq["id"], "answer": "Nucleus"},
                ]
            },
            {"answers": []},
            {"answers": [{"question_id": "   ", "answer": "x"}]},
            {"answers": [{"question_id": mcq["id"], "answer": "x" * 4001}]},
            {"answers": [{"question_id": mcq["id"], "answer": "x", "extra": 1}]},
            {
                "answers": [
                    {"question_id": f"q{i}", "answer": "x"} for i in range(51)
                ]
            },
        ):
            response = env.client.post(
                f"/api/v1/documents/{doc_id}/practice-questions/submit", json=payload
            )
            assert response.status_code == 422, (payload, response.text)

        assert (
            env.client.get(
                f"/api/v1/documents/{doc_id}/practice-questions/unknown-id"
            ).status_code
            == 404
        )
        assert (
            env.client.get(
                f"/api/v1/documents/{doc_id}/practice-questions/{other_q['id']}"
            ).status_code
            == 404
        )

    def test_question_types_filter_dedupe_and_tamil_prompt(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Osmosis is water movement across a membrane."])
        env.provider.queue_structured(
            {
                "questions": [
                    open_dict(
                        "Define osmosis.",
                        question_type="conceptual",
                        difficulty="easy",
                        topic=None,
                        page_number=1,
                    )
                ]
            }
        )
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions",
            json={
                "count": 1,
                "language": "ta",
                "question_types": ["conceptual", "conceptual"],
            },
        )
        assert response.status_code == 200, response.text
        question = response.json()["questions"][0]
        assert question["question_type"] == "conceptual"
        assert question["options"] is None and question["language"] == "ta"
        request = env.provider.structured_requests[0][0]
        assert "Allowed question types for this request: conceptual." in request.system_instruction
        assert "Tamil (தமிழ்)" in request.system_instruction
        assert "Allowed question types for this request: conceptual, conceptual" not in request.system_instruction

        # Explicit empty options list is accepted for an open-ended question and
        # normalised to no options.
        env.provider.queue_structured(
            {"questions": [open_dict("Why is osmosis passive?", question_type="revision", options=[], page_number=1)]}
        )
        revision = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions",
            json={"count": 1, "question_types": ["revision"]},
        )
        assert revision.status_code == 200, revision.text
        assert revision.json()["questions"][0]["options"] is None

        for payload in (
            {"count": 0},
            {"count": 31},
            {"count": 1, "question_types": []},
            {"count": 1, "question_types": ["essay"]},
            {"count": 1, "question_types": ["mcq", "short_answer", "conceptual", "revision", "mcq"]},
            {"count": 1, "language": "fr"},
            {"count": 1, "extra": 1},
        ):
            assert (
                env.client.post(
                    f"/api/v1/documents/{doc_id}/practice-questions", json=payload
                ).status_code
                == 422
            ), payload

    @pytest.mark.parametrize(
        "bad_question",
        [
            mcq_dict(options=["Nucleus", "Chloroplast", "Mitochondria"]),  # only 3 options
            mcq_dict(options=["A", "B", "C", "D", "E"]),
            mcq_dict(options=["Chloroplast", "chloroplast", "Nucleus", "Ribosome"]),  # duplicate options
            mcq_dict(options=["Nucleus", "Mitochondria", "Ribosome", "Golgi"], correct_answer="Chloroplast"),
            mcq_dict(options=None),
            mcq_dict(explanation="   "),
            mcq_dict(question="  "),
            mcq_dict(page_number=3),  # document has 2 pages
            mcq_dict(page_number=None, slide_number=1),
            open_dict(options=["A", "B", "C", "D"]),  # options on open-ended question
            open_dict(question_type="conceptual"),  # not requested for this payload
            open_dict(correct_answer="   "),
            open_dict(page_number=None, slide_number=None),
            open_dict(page_number=0),
        ],
    )
    def test_invalid_ai_questions_are_rejected_and_nothing_saved(
        self, env: StudyEnv, bad_question: dict[str, Any]
    ) -> None:
        doc_id = env.seed_document(["Page one text.", "Page two text."])
        env.provider.queue_structured({"questions": [bad_question]})
        response = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        )
        assert response.status_code == 502, response.text
        assert error_body(response)["code"] == "ai_invalid_response"
        assert env.db_count(PracticeQuestion) == 0
        assert (
            env.client.get(f"/api/v1/documents/{doc_id}/practice-questions").json()["total"]
            == 0
        )

    def test_pptx_practice_questions_use_slide_references(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            ["Overview slide.", "Mitochondria produce ATP energy."],
            filename="cells.pptx",
            file_type="pptx",
        )
        env.provider.queue_structured(
            {
                "questions": [
                    mcq_dict(
                        "Which organelle produces ATP?",
                        options=["Nucleus", "Ribosome", "Mitochondria", "Golgi"],
                        correct_answer="Mitochondria",
                        page_number=None,
                        slide_number=2,
                    )
                ]
            }
        )
        created = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        )
        assert created.status_code == 200, created.text
        question = created.json()["questions"][0]
        assert question["slide_number"] == 2 and question["page_number"] is None
        request = env.provider.structured_requests[0][0]
        assert "[Slide N]" in request.system_instruction
        assert "[Slide 2]" in request.messages[-1].content

        env.provider.queue_structured(
            {"questions": [mcq_dict(page_number=1, slide_number=None)]}
        )
        bad = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        )
        assert bad.status_code == 502
        assert env.db_count(PracticeQuestion) == 1

    def test_practice_deduplication_batch_and_existing(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Chloroplasts perform photosynthesis."])
        env.provider.queue_structured({"questions": [mcq_dict()]})
        first = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        ).json()
        assert first["created_count"] == 1 and first["total_count"] == 1

        env.provider.queue_structured(
            {
                "questions": [
                    mcq_dict("  WHICH ORGANELLE   performs photosynthesis? "),
                    mcq_dict("Which organelle produces ATP?"),
                ]
            }
        )
        second = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 2}
        ).json()
        assert second["created_count"] == 1
        assert second["skipped_count"] == 1
        assert second["total_count"] == 2
        assert [q["question"] for q in second["questions"]] == [
            "Which organelle produces ATP?"
        ]

        env.provider.queue_structured(
            {
                "questions": [
                    mcq_dict("What is the stroma?"),
                    mcq_dict("  WHAT IS THE   STROMA? "),
                ]
            }
        )
        third = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 2}
        ).json()
        assert third["created_count"] == 1
        assert third["skipped_count"] == 1
        assert third["total_count"] == 3
        assert env.db_count(PracticeQuestion) == 3

    def test_unready_and_missing_documents(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(["Photosynthesis text."])
        with env.factory() as db:
            doc = db.get(Document, doc_id)
            doc.status = "extracting"
            db.commit()
        not_ready = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        )
        assert not_ready.status_code == 409
        assert error_body(not_ready)["code"] == "document_not_ready"
        assert not_ready.json()["error"]["message"]
        assert (
            env.client.post(
                "/api/v1/documents/missing/practice-questions", json={"count": 1}
            ).status_code
            == 404
        )
        assert (
            env.client.post(
                "/api/v1/documents/missing/practice-questions/submit",
                json={"answers": [{"question_id": "q", "answer": "a"}]},
            ).status_code
            == 404
        )
        assert env.provider.structured_requests == []

    def test_practice_per_student_rate_limit(self, env: StudyEnv) -> None:
        for index in range(15):
            response = env.client.post(
                "/api/v1/documents/missing/practice-questions", json={"count": 1}
            )
            assert response.status_code == 404, (index, response.text)
        blocked = env.client.post(
            "/api/v1/documents/missing/practice-questions", json={"count": 1}
        )
        assert blocked.status_code == 429
        assert error_body(blocked)["code"] == "rate_limited"


# ===========================================================================
# Cross-user ownership across every generated-material endpoint
# ===========================================================================


class TestStudyMaterialCrossUserIsolation:
    def test_other_student_gets_404_for_every_material_endpoint(self, env: StudyEnv) -> None:
        doc_id = env.seed_document(
            ["Photosynthesis converts light energy in chloroplasts.", "Page two text."]
        )
        env.provider.queue_structured(short_summary_dict())
        summary_id = env.client.post(
            f"/api/v1/documents/{doc_id}/summaries", json={"summary_type": "short"}
        ).json()["summary"]["id"]
        env.provider.queue_structured(
            {"flashcards": [flashcard_dict("What is photosynthesis?", page_number=1)]}
        )
        card_id = env.client.post(
            f"/api/v1/documents/{doc_id}/flashcards", json={"count": 1}
        ).json()["flashcards"][0]["id"]
        env.provider.queue_structured({"questions": [mcq_dict()]})
        question_id = env.client.post(
            f"/api/v1/documents/{doc_id}/practice-questions", json={"count": 1}
        ).json()["questions"][0]["id"]

        other = env.make_second_client()
        # A request from the other student first provisions *their* profile.
        assert other.get("/api/v1/documents").json()["total"] == 0
        calls_before = len(env.provider.structured_requests)

        requests_to_check = [
            ("GET", f"/api/v1/documents/{doc_id}/summaries", None),
            ("POST", f"/api/v1/documents/{doc_id}/summaries", {"summary_type": "short"}),
            ("GET", f"/api/v1/documents/{doc_id}/summaries/{summary_id}", None),
            ("POST", f"/api/v1/documents/{doc_id}/summaries/{summary_id}/regenerate", None),
            ("DELETE", f"/api/v1/documents/{doc_id}/summaries/{summary_id}", None),
            ("GET", f"/api/v1/documents/{doc_id}/flashcards", None),
            ("POST", f"/api/v1/documents/{doc_id}/flashcards", {"count": 1}),
            ("GET", f"/api/v1/documents/{doc_id}/flashcards/{card_id}", None),
            ("DELETE", f"/api/v1/documents/{doc_id}/flashcards/{card_id}", None),
            ("GET", f"/api/v1/documents/{doc_id}/practice-questions", None),
            ("POST", f"/api/v1/documents/{doc_id}/practice-questions", {"count": 1}),
            ("GET", f"/api/v1/documents/{doc_id}/practice-questions/{question_id}", None),
            (
                "POST",
                f"/api/v1/documents/{doc_id}/practice-questions/submit",
                {"answers": [{"question_id": question_id, "answer": "Chloroplast"}]},
            ),
        ]
        for method, url, body in requests_to_check:
            kwargs: dict[str, Any] = {}
            if body is not None:
                kwargs["json"] = body
            response = other.request(method, url, **kwargs)
            assert response.status_code == 404, (method, url, response.text)
            assert "answer" not in response.text.lower() or "not found" in response.text.lower()

        # No AI calls were triggered and the owner's material is untouched.
        assert len(env.provider.structured_requests) == calls_before
        assert env.client.get(f"/api/v1/documents/{doc_id}/summaries").json()["total"] == 1
        assert env.client.get(f"/api/v1/documents/{doc_id}/flashcards").json()["total"] == 1
        assert (
            env.client.get(f"/api/v1/documents/{doc_id}/practice-questions").json()["total"]
            == 1
        )
        # Foreign summary id under the owner's own doc path is also 404.
        assert (
            env.client.get(f"/api/v1/documents/{doc_id}/summaries/not-a-real-id").status_code
            == 404
        )
