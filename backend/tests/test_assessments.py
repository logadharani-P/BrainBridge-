"""Phase 4 assessment tests: generation, attempts, grading, review, history.

AI is faked in-process via ScriptedAIProvider; documents are seeded ready rows.
No network, Gemini, or Supabase calls are made.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AIProviderUnavailableError
from app.core.security import AuthenticatedUser
from app.models.assessment import Assessment, AssessmentAttempt, AttemptAnswer
from app.models.document import Document
from app.models.gamification import (
    LearningActivity,
    StudentAchievement,
    XpTransaction,
)
from app.models.profile import Profile
from app.schemas.ai import AIRequest
from app.schemas.assessment import AIMistakeExplanation, ShortAnswerEvaluation
from app.services.gamification.service import GamificationService
from tests.assessment_helpers import (
    LearningEnv,
    assessment_count,
    batch,
    build_learning_client,
    five_mcq_batch,
    make_learning_env,
    mcq_item,
    multi_item,
    override_learning_deps,
    short_item,
    tf_item,
)
from tests.conftest import build_client
from tests.document_helpers import make_settings, seed_profile

UTC = timezone.utc


@pytest.fixture()
def env(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> LearningEnv:
    return make_learning_env(session_factory, student_a)


@pytest.fixture()
def other_env(
    session_factory: sessionmaker[Session], student_b: AuthenticatedUser
) -> LearningEnv:
    return make_learning_env(session_factory, student_b)


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def test_generate_mixed_assessment_without_leaking_answers(env: LearningEnv) -> None:
    env.queue(
        batch(
            mcq_item("Which organelle performs photosynthesis?"),
            multi_item(
                "Which processes release or use energy in a cell?",
                options=["Photosynthesis", "Respiration", "Mitosis", "Digestion"],
                correct_answer=["Photosynthesis", "Respiration"],
            ),
            tf_item("Chloroplasts contain chlorophyll.", correct_answer="True"),
            short_item("Explain how glucose is produced."),
        )
    )
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={
            "title": "  Cell   Basics ",
            "topics": ["Biology", "Cells"],
            "programme": "Computer Science",
            "difficulty": "hard",
            "question_count": 4,
            "question_types": ["mcq", "multiple_select", "true_false", "short_answer"],
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["title"] == "Cell Basics"
    assert body["source_type"] == "ai"
    assert body["difficulty"] == "hard"
    assert body["question_count"] == 4
    assert body["topics"] == ["Biology", "Cells"]
    assert body["language"] == "en"
    assert body["provider"] == "fake"
    assert body["model"] == "fake-model"
    assert body["instructions"]
    assert len(body["questions"]) == 4
    expected_types = ["mcq", "multiple_select", "true_false", "short_answer"]
    for index, question in enumerate(body["questions"]):
        assert question["position"] == index
        assert question["question_type"] == expected_types[index]
        assert "correct_answer" not in question
        assert "explanation" not in question
        assert "rubric" not in question
        assert question["points"] == 1
    # Provider received bounded request with the requested constraints.
    request: AIRequest = env.provider.structured_requests[-1][0]
    assert env.provider.structured_requests[-1][1].__name__ == "AIQuestionBatch"
    assert "Return exactly 4 questions" in (request.system_instruction or "")
    assert "hard" in request.messages[0].content
    assert "Biology, Cells" in request.messages[0].content

    detail = env.client.get(f"/api/v1/assessments/{body['id']}")
    assert detail.status_code == 200
    assert "correct_answer" not in detail.text
    assert "The correct option follows" not in detail.text

    listing = env.client.get("/api/v1/assessments").json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == body["id"]


def test_generate_accepts_study_material_and_prior_gaps(env: LearningEnv) -> None:
    # Establish a real weakness: two Algebra answers wrong over two assessments.
    for _ in range(2):
        env.take_and_submit(
            batch(
                mcq_item("Algebra Q1", topic="Algebra"),
                mcq_item("Algebra Q2", topic="Algebra"),
            ),
            payload={"topics": ["Algebra"]},
            correct=False,
        )
    env.queue(batch(mcq_item("What is a variable?", topic="Algebra"), mcq_item("What is an equation?", topic="Algebra")))
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={
            "topics": ["Algebra"],
            "question_count": 2,
            "study_material": "A variable represents an unknown value. An equation states two expressions are equal.",
            "language": "ta",
        },
    )
    assert response.status_code == 201, response.text
    request: AIRequest = env.provider.structured_requests[-1][0]
    content = request.messages[0].content
    system = request.system_instruction or ""
    assert "A variable represents an unknown value" in content
    assert "prior learning gaps" in content
    assert "Algebra" in content and "incorrect answers across 2 assessments" in content
    assert "Tamil" in system
    assert response.json()["language"] == "ta"


def test_generation_input_validation(env: LearningEnv) -> None:
    bad_payloads = [
        {"question_count": 3},  # no topic or document
        {"topics": ["Math"], "question_count": 0},
        {"topics": ["Math"], "question_count": 16},
        {"topics": ["Math"], "question_count": 3, "difficulty": "extreme"},
        {"topics": ["Math"], "question_count": 3, "question_types": []},
        {"topics": ["Math"], "question_count": 3, "unexpected": True},
        {"topics": [""], "question_count": 3},
        {"topics": ["A", "B", "C", "D", "E", "F", "G"], "question_count": 3},
    ]
    for payload in bad_payloads:
        response = env.client.post("/api/v1/assessments/generate", json=payload)
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] == "validation_error"
    assert assessment_count(env.factory, env.profile_id) == 0


def test_ai_unconfigured_returns_503_and_persists_nothing(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> None:
    client = build_learning_client(
        session_factory, student_a, settings=make_settings(gemini_api_key="")
    )
    response = client.post(
        "/api/v1/assessments/generate",
        json={"topics": ["Math"], "question_count": 3},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_not_configured"
    with session_factory() as db:
        assert db.scalar(select(func.count(Assessment.id))) == 0


def test_ai_failures_and_malformed_output_do_not_persist(env: LearningEnv) -> None:
    # Upstream unavailable -> safe 502 and no rows.
    env.provider.structured_hook = lambda request, schema: AIProviderUnavailableError()
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"topics": ["Math"], "question_count": 2},
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ai_unavailable"
    env.provider.structured_hook = None
    assert assessment_count(env.factory, env.profile_id) == 0

    bad_batches = [
        # Correct answer does not match any option.
        batch(
            mcq_item("Broken answer", options=["A", "B", "C", "D"], correct_answer="E"),
            mcq_item("Good question", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        # Duplicate options.
        batch(
            mcq_item("Dupes", options=["A", "A", "C", "D"], correct_answer="A"),
            mcq_item("Good question", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        # Multiple-select with fewer than two correct answers.
        batch(
            multi_item(
                "Multi broken",
                options=["A", "B", "C", "D"],
                correct_answer=["A"],
            ),
            mcq_item("Good question", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        # True/false with invalid answer.
        batch(
            tf_item("TF broken", correct_answer="Maybe"),
            mcq_item("Good question", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        # Too few unique questions: duplicate prompt collapses.
        batch(
            mcq_item("Same prompt", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Same prompt", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
    ]
    for wrong_batch in bad_batches:
        env.queue(wrong_batch)
        response = env.client.post(
            "/api/v1/assessments/generate",
            json={"topics": ["Math"], "question_count": 2},
        )
        assert response.status_code == 502, response.text
        assert response.json()["error"]["code"] == "ai_invalid_response"
    assert assessment_count(env.factory, env.profile_id) == 0

    # Unrequested question type is rejected.
    env.queue(batch(short_item("Explain something."), mcq_item("Q2")))
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={
            "topics": ["Math"],
            "question_count": 2,
            "question_types": ["mcq"],
        },
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ai_invalid_response"

    # Three returned for a count of two: duplicate collapsed, first two unique kept.
    env.queue(
        batch(
            mcq_item("Unique one", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Unique one", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Unique two", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Unique three", options=["A", "B", "C", "D"], correct_answer="A"),
        )
    )
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"topics": ["Math"], "question_count": 2},
    )
    assert response.status_code == 201, response.text
    prompts = [q["prompt"] for q in response.json()["questions"]]
    assert prompts == ["Unique one", "Unique two"]
    assert assessment_count(env.factory, env.profile_id) == 1


def test_document_grounded_assessment_preserves_real_page_reference(
    env: LearningEnv,
) -> None:
    document_id = env.seed_document(
        [
            "Mitochondria release energy from glucose during respiration.",
            "Chloroplasts absorb light energy during photosynthesis.",
        ],
        filename="cell-biology.pdf",
    )
    env.queue(
        batch(
            mcq_item(
                "What do chloroplasts absorb?",
                options=["Light energy", "Glucose", "Oxygen", "Water"],
                correct_answer="Light energy",
                topic="Photosynthesis",
                page_number=2,
            ),
            mcq_item(
                "Which organelle releases energy from glucose?",
                options=["Mitochondria", "Nucleus", "Ribosome", "Golgi"],
                correct_answer="Mitochondria",
                topic="Respiration",
                page_number=1,
            ),
        )
    )
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": document_id, "question_count": 2},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_type"] == "document"
    assert body["document_id"] == document_id
    assert body["document_filename"] == "cell-biology.pdf"
    assert body["topics"] == ["Photosynthesis", "Respiration"]
    request: AIRequest = env.provider.structured_requests[-1][0]
    assert "<document_excerpts>" in request.messages[0].content
    assert "[Page 2]" in request.messages[0].content
    assert "Chloroplasts absorb light energy" in request.messages[0].content
    refs = [q["source_reference"] for q in body["questions"]]
    assert refs[0]["label"] == "Page 2"
    assert refs[0]["page_number"] == 2
    assert refs[0]["filename"] == "cell-biology.pdf"
    assert refs[0]["excerpt"] is None  # not exposed before submission

    take = env.start(body["id"])
    assert take["questions"][0]["source_reference"]["label"] == "Page 2"
    assert take["questions"][0]["source_reference"]["excerpt"] is None
    answers = env.answers_for(body["id"], correct=True)
    result = env.submit(body["id"], take["id"], answers).json()
    assert result["source_type"] == "document"
    reviews = {item["question_id"]: item for item in result["answers"]}
    first_id = body["questions"][0]["id"]
    assert reviews[first_id]["source_reference"]["excerpt"].startswith(
        "Chloroplasts absorb light energy"
    )
    assert reviews[first_id]["source_reference"]["page_number"] == 2


def test_document_grounded_pptx_uses_slide_references(env: LearningEnv) -> None:
    document_id = env.seed_document(
        [
            "Slide one: The water cycle includes evaporation.",
            "Slide two: Condensation forms clouds.",
        ],
        filename="water-cycle.pptx",
        file_type="pptx",
    )
    env.queue(
        batch(
            mcq_item(
                "Which process forms clouds?",
                options=["Condensation", "Evaporation", "Runoff", "Precipitation"],
                correct_answer="Condensation",
                page_number=None,
                slide_number=2,
            ),
            mcq_item(
                "Which process is part of the water cycle?",
                options=["Evaporation", "Photosynthesis", "Digestion", "Mitosis"],
                correct_answer="Evaporation",
                page_number=None,
                slide_number=1,
            ),
        )
    )
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": document_id, "question_count": 2},
    )
    assert response.status_code == 201, response.text
    refs = [q["source_reference"] for q in response.json()["questions"]]
    assert [ref["label"] for ref in refs] == ["Slide 2", "Slide 1"]
    assert all(ref["page_number"] is None for ref in refs)
    assert refs[0]["slide_number"] == 2
    # A PDF-style page number for a PPTX is rejected.
    env.queue(
        batch(
            mcq_item("Bad ref 1", page_number=2, slide_number=None),
            mcq_item("Bad ref 2", page_number=1, slide_number=None),
            mcq_item("Bad ref 3", page_number=2, slide_number=None),
        )
    )
    bad = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": document_id, "question_count": 3},
    )
    assert bad.status_code == 502
    assert bad.json()["error"]["code"] == "ai_invalid_response"


def test_document_generation_rejects_missing_or_unowned_or_unready(
    env: LearningEnv, other_env: LearningEnv
) -> None:
    foreign_doc = other_env.seed_document(["Foreign notes."], filename="other.pdf")
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": foreign_doc, "question_count": 3},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "document_not_found"

    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": "00000000-0000-0000-0000-000000000000", "question_count": 3},
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "document_not_found"

    with env.factory() as db:
        doc = Document(
            profile_id=env.profile_id,
            filename="pending.pdf",
            file_type="pdf",
            mime_type="application/pdf",
            file_size_bytes=100,
            sha256="a" * 64,
            storage_path="pending.pdf",
            status="queued",
        )
        db.add(doc)
        db.commit()
        doc_id = doc.id
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": doc_id, "question_count": 3},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "document_not_ready"


def test_out_of_range_document_reference_is_rejected(env: LearningEnv) -> None:
    document_id = env.seed_document(["Only one page of material."])
    env.queue(
        batch(
            mcq_item("Out of range", page_number=2),
            mcq_item("Second out of range", page_number=2),
            mcq_item("Third out of range", page_number=2),
        )
    )
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"document_id": document_id, "question_count": 3},
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ai_invalid_response"
    assert assessment_count(env.factory, env.profile_id) == 0


# ---------------------------------------------------------------------------
# Attempt lifecycle, ownership and grading
# ---------------------------------------------------------------------------


def test_start_resume_ownership_and_no_answer_leak(
    env: LearningEnv, other_env: LearningEnv
) -> None:
    assessment = env.create_assessment(
        batch(mcq_item("Q one"), mcq_item("Q two", topic="Other topic"))
    )
    first = env.start(assessment["id"])
    second = env.start(assessment["id"])
    assert second["id"] == first["id"]
    assert second["status"] == "in_progress"
    assert first["total_questions"] == 2
    assert first["title"] == assessment["title"]
    assert first["instructions"]
    for question in first["questions"]:
        assert "correct_answer" not in question
        assert "explanation" not in question
        assert "rubric" not in question
    assert "Chloroplast" not in str(first["questions"][0].get("correct_answer"))

    loaded = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{first['id']}"
    )
    assert loaded.status_code == 200
    assert loaded.json()["id"] == first["id"]

    # Before submission: results are refused, attempts remain hidden from others.
    early = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{first['id']}/results"
    )
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "assessment_not_submitted"

    aid, tid = assessment["id"], first["id"]
    other_requests = [
        other_env.client.get(f"/api/v1/assessments/{aid}"),
        other_env.client.post(f"/api/v1/assessments/{aid}/attempts"),
        other_env.client.get(f"/api/v1/assessments/{aid}/attempts/{tid}"),
        other_env.client.get(f"/api/v1/assessments/{aid}/attempts/{tid}/results"),
    ]
    for response in other_requests:
        assert response.status_code == 404, response.text
    other_submit = other_env.client.post(
        f"/api/v1/assessments/{aid}/attempts/{tid}/submit",
        json={"answers": []},
    )
    assert other_submit.status_code == 404
    other_explain = other_env.client.post(
        f"/api/v1/assessments/{aid}/attempts/{tid}/questions/{assessment['questions'][0]['id']}/explain",
        json={},
    )
    assert other_explain.status_code == 404
    other_list = other_env.client.get("/api/v1/assessments").json()
    assert other_list["total"] == 0

    # Missing attempt / assessment ids are safe 404s.
    assert env.client.get(f"/api/v1/assessments/{aid}/attempts/missing").status_code == 404
    assert env.client.get("/api/v1/assessments/missing").status_code == 404
    assert env.client.post("/api/v1/assessments/missing/attempts").status_code == 404

    # Attempt still in progress and nothing graded or rewarded.
    assert env.dashboard()["summary"]["total_xp"] == 0
    assert env.client.get(
        f"/api/v1/assessments/{aid}/attempts/{tid}/results"
    ).status_code == 409
    history = env.client.get("/api/v1/assessments/history").json()
    assert history["total"] == 1
    assert history["items"][0]["status"] == "in_progress"
    assert history["items"][0]["percentage"] is None


def test_submit_objective_and_exact_short_answer_grading(env: LearningEnv) -> None:
    assessment = env.create_assessment(
        batch(
            mcq_item(
                "Which organelle performs photosynthesis?",
                options=["Chloroplast", "Nucleus", "Ribosome", "Golgi"],
                correct_answer="Chloroplast",
                topic="Cells",
            ),
            multi_item(
                "Which are cell processes?",
                options=["Photosynthesis", "Respiration", "Mitosis", "Digestion"],
                correct_answer=["Photosynthesis", "Respiration"],
                topic="Cells",
            ),
            tf_item("Chloroplasts contain chlorophyll.", correct_answer="True", topic="Cells"),
            short_item(
                "Explain how glucose is produced.",
                correct_answer="The Calvin cycle uses CO2 and energy to make glucose.",
                topic="Photosynthesis",
            ),
        )
    )
    take = env.start(assessment["id"])
    questions = assessment["questions"]
    answers = {
        questions[0]["id"]: "  chloroplast ",  # case/whitespace canonicalised
        questions[1]["id"]: ["Respiration"],  # partially correct -> wrong
        questions[2]["id"]: "false",  # wrong, canonical False
        questions[3]["id"]: "  the calvin cycle uses co2 and energy to make glucose. ",
    }
    env.submit(assessment["id"], take["id"], answers, idempotency_key="submit-1")
    result_response = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    )
    assert result_response.status_code == 200
    result = result_response.json()
    assert result["status"] == "submitted"
    assert result["total_questions"] == 4
    assert result["answered_count"] == 4
    assert result["correct_count"] == 2
    assert result["incorrect_count"] == 2
    assert result["unanswered_count"] == 0
    assert result["needs_review_count"] == 0
    assert result["score_points"] == 2.0
    assert result["max_points"] == 4.0
    assert result["percentage"] == 50.0
    assert result["completion_time_seconds"] >= 0
    # No AI semantic grading call was needed (exact match + objectives only).
    assert env.provider.structured_requests[-1][1].__name__ == "AIQuestionBatch"

    reviews = {item["question_id"]: item for item in result["answers"]}
    q0, q1, q2, q3 = (q["id"] for q in questions)
    assert reviews[q0]["grading_status"] == "correct"
    assert reviews[q0]["grading_method"] == "auto"
    assert reviews[q0]["submitted_answer"] == "Chloroplast"
    assert reviews[q0]["correct_answer"] == "Chloroplast"
    assert reviews[q0]["explanation"]
    assert reviews[q1]["grading_status"] == "incorrect"
    assert reviews[q1]["submitted_answer"] == ["Respiration"]
    assert reviews[q1]["correct_answer"] == ["Photosynthesis", "Respiration"]
    assert reviews[q2]["grading_status"] == "incorrect"
    assert reviews[q2]["submitted_answer"] == "False"
    assert reviews[q3]["grading_status"] == "correct"
    assert reviews[q3]["submitted_answer"] == (
        "the calvin cycle uses co2 and energy to make glucose."
    )
    assert reviews[q3]["grading_method"] == "auto"

    themes = {row["topic"]: row for row in result["topic_performance"]}
    assert themes["Cells"]["total_questions"] == 3
    assert themes["Cells"]["correct"] == 1
    assert themes["Cells"]["incorrect"] == 2
    assert themes["Cells"]["answered"] == 3
    assert abs(themes["Cells"]["accuracy"] - (1 / 3)) < 1e-6
    assert themes["Photosynthesis"]["accuracy"] == 1.0
    # Topic order: highest accuracy first.
    assert result["topic_performance"][0]["topic"] == "Photosynthesis"

    reward = result["gamification"]
    assert reward["xp_awarded"] == 30  # 20 completion + 2 * 5 correct
    assert reward["total_xp"] == 30
    assert reward["previous_level"] == 1
    assert reward["level"] == 1
    assert reward["leveled_up"] is False
    badge_ids = {badge["id"] for badge in reward["new_achievements"]}
    assert "first_assessment" in badge_ids
    assert "first_perfect_score" not in badge_ids

    history = env.client.get("/api/v1/assessments/history").json()
    assert history["total"] == 1
    item = history["items"][0]
    assert item["status"] == "submitted"
    assert item["percentage"] == 50.0
    assert item["xp_awarded"] == 30
    assert item["completion_time_seconds"] is not None


def test_submit_unanswered_questions_and_perfect_bonus(env: LearningEnv) -> None:
    assessment = env.create_assessment(
        batch(mcq_item("Q1"), mcq_item("Q2"), mcq_item("Q3"))
    )
    take = env.start(assessment["id"])
    answers = env.answers_for(assessment["id"], correct=True)
    omitted_id = assessment["questions"][2]["id"]
    answers.pop(omitted_id)
    env.submit(assessment["id"], take["id"], answers)
    result = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).json()
    assert result["answered_count"] == 2
    assert result["unanswered_count"] == 1
    assert result["correct_count"] == 2
    assert result["incorrect_count"] == 0
    assert result["score_points"] == 2.0
    assert result["percentage"] == 66.67
    review = {item["question_id"]: item for item in result["answers"]}[omitted_id]
    assert review["grading_status"] == "unanswered"
    assert review["grading_method"] == "none"
    assert review["awarded_points"] == 0.0
    assert review["submitted_answer"] is None
    assert review["is_correct"] is None
    # 20 completion + 2*5 correct, no perfect bonus.
    assert result["gamification"]["xp_awarded"] == 30
    assert "first_perfect_score" not in {
        badge["id"] for badge in result["gamification"]["new_achievements"]
    }

    second = env.create_assessment(
        batch(mcq_item("P1"), mcq_item("P2"), mcq_item("P3"))
    )
    take2 = env.start(second["id"])
    env.submit(second["id"], take2["id"], env.answers_for(second["id"]))
    perfect = env.client.get(
        f"/api/v1/assessments/{second['id']}/attempts/{take2['id']}/results"
    ).json()
    assert perfect["percentage"] == 100.0
    assert perfect["unanswered_count"] == 0
    assert perfect["needs_review_count"] == 0
    assert perfect["gamification"]["xp_awarded"] == 55  # 20 + 15 + 20
    badges = {badge["id"] for badge in perfect["gamification"]["new_achievements"]}
    assert "first_perfect_score" in badges
    assert perfect["gamification"]["total_xp"] == 85


def test_short_answer_ai_evaluation_and_uncertain_review(env: LearningEnv) -> None:
    assessment = env.create_assessment(
        batch(
            short_item(
                "Define photosynthesis.",
                correct_answer="Plants convert light energy into chemical energy.",
                topic="Plants",
            ),
            short_item(
                "How is glucose made?",
                correct_answer="The Calvin cycle uses CO2 and energy to make glucose.",
                rubric=["Mentions Calvin cycle", "Mentions CO2 fixation"],
                topic="Plants",
            ),
            short_item(
                "Explain respiration simply.",
                correct_answer="Cells release energy from glucose.",
                topic="Plants",
            ),
        ),
        payload={"topics": ["Plants"], "question_types": ["short_answer"]},
    )
    take = env.start(assessment["id"])
    q = assessment["questions"]
    env.provider.queue_structured(
        {
            "verdict": "correct",
            "confidence": "high",
            "feedback": "Covers the Calvin cycle and CO2.",
        },
        {
            "verdict": "uncertain",
            "confidence": "low",
            "feedback": "Answer is too vague to grade confidently.",
        },
    )
    env.submit(
        assessment["id"],
        take["id"],
        {
            q[0]["id"]: "plants convert light energy into chemical energy.",  # exact
            q[1]["id"]: "Plants use sunlight to turn carbon dioxide into sugar.",
            q[2]["id"]: "Something vague.",
        },
    )
    result = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).json()
    assert result["correct_count"] == 2
    assert result["incorrect_count"] == 0
    assert result["unanswered_count"] == 0
    assert result["needs_review_count"] == 1
    assert result["score_points"] == 2.0
    assert result["max_points"] == 3.0
    # A provisional percentage is not invented while review is pending.
    assert result["percentage"] is None
    reviews = {item["question_id"]: item for item in result["answers"]}
    assert reviews[q[0]["id"]]["grading_method"] == "auto"
    assert reviews[q[1]["id"]]["grading_status"] == "correct"
    assert reviews[q[1]["id"]]["grading_method"] == "ai"
    assert reviews[q[1]["id"]]["feedback"] == "Covers the Calvin cycle and CO2."
    assert reviews[q[2]["id"]]["grading_status"] == "needs_review"
    assert reviews[q[2]["id"]]["grading_method"] == "review"
    assert reviews[q[2]["id"]]["is_correct"] is None
    assert reviews[q[2]["id"]]["awarded_points"] == 0.0
    assert "too vague" in reviews[q[2]["id"]]["feedback"]
    # Only two AI calls: exact match skipped the provider.
    assert len(env.provider.structured_requests) == 3  # 1 generation + 2 grading
    grading_request = env.provider.structured_requests[1][0]
    assert env.provider.structured_requests[1][1] is ShortAnswerEvaluation
    assert "Mentions Calvin cycle" in grading_request.messages[0].content
    assert "Plants use sunlight" in grading_request.messages[0].content
    # XP excludes needs_review and no perfect bonus.
    assert result["gamification"]["xp_awarded"] == 30
    assert "first_perfect_score" not in {
        badge["id"] for badge in result["gamification"]["new_achievements"]
    }
    # Grading is not rerun on result read.
    env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    )
    assert len(env.provider.structured_requests) == 3


def test_short_answer_grading_unavailable_or_error_flags_needs_review(
    env: LearningEnv,
) -> None:
    assessment = env.create_assessment(
        batch(
            short_item("Define osmosis.", correct_answer="Water moves across a membrane."),
            short_item("Define diffusion.", correct_answer="Particles spread out."),
        ),
        payload={"topics": ["Biology"], "question_types": ["short_answer"]},
    )
    take = env.start(assessment["id"])
    q = assessment["questions"]
    env.provider.structured_hook = lambda request, schema: AIProviderUnavailableError()
    env.submit(
        assessment["id"],
        take["id"],
        {
            q[0]["id"]: "Water crosses a semipermeable membrane.",
            q[1]["id"]: "Particles move from high to low concentration.",
        },
    )
    result = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).json()
    assert result["needs_review_count"] == 2
    assert result["correct_count"] == 0
    assert result["incorrect_count"] == 0
    assert result["percentage"] is None
    assert result["score_points"] == 0.0
    for item in result["answers"]:
        assert item["grading_status"] == "needs_review"
        assert item["grading_method"] == "review"
        assert "review" in item["feedback"].lower()
    # Completion XP only, never an invented score or wrong count.
    assert result["gamification"]["xp_awarded"] == 20

    # Now without AI configured at all: submit path still works and flags review.
    env.provider.structured_hook = None
    second = env.create_assessment(
        batch(
            short_item("Define A.", correct_answer="Answer A."),
            short_item("Define B.", correct_answer="Answer B."),
        ),
        payload={"topics": ["Biology"], "question_types": ["short_answer"]},
    )
    override_learning_deps(env.client, optional_ai_provider=None)
    take2 = env.start(second["id"])
    q2 = second["questions"]
    env.submit(
        second["id"],
        take2["id"],
        {q2[0]["id"]: "A different wording.", q2[1]["id"]: "Another wording."},
    )
    result2 = env.client.get(
        f"/api/v1/assessments/{second['id']}/attempts/{take2['id']}/results"
    ).json()
    assert result2["needs_review_count"] == 2
    assert result2["percentage"] is None
    assert all(
        "unavailable" in (item["feedback"] or "").lower()
        for item in result2["answers"]
    )


def test_invalid_answers_rejected_without_state_change_or_rewards(
    env: LearningEnv,
) -> None:
    assessment = env.create_assessment(
        batch(
            mcq_item("Q1", options=["A", "B", "C", "D"], correct_answer="A"),
            multi_item(
                "Q2", options=["A", "B", "C", "D"], correct_answer=["A", "B"]
            ),
        )
    )
    take = env.start(assessment["id"])
    q = assessment["questions"]
    bad_payloads = [
        [{"question_id": q[0]["id"], "answer": "Not an option"}],
        [{"question_id": q[0]["id"], "answer": ["A"]}],  # wrong shape for mcq
        [{"question_id": q[1]["id"], "answer": "A"}],  # wrong shape for multi
        [{"question_id": q[1]["id"], "answer": ["A", "Unknown"]}],
        [{"question_id": "foreign-question", "answer": "A"}],
        [
            {"question_id": q[0]["id"], "answer": "A"},
            {"question_id": q[0]["id"], "answer": "B"},
        ],
    ]
    for payload in bad_payloads:
        response = env.submit(
            assessment["id"], take["id"], payload, expect=None
        )
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] in (
            "invalid_assessment_answer",
            "validation_error",
        )
    # Extra client-supplied scoring fields are rejected outright.
    response = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/submit",
        json={
            "answers": [{"question_id": q[0]["id"], "answer": "A"}],
            "percentage": 100,
            "xp": 9999,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"

    # Nothing changed: attempt still in progress, no answers, XP, badges, activity.
    attempt_state = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}"
    ).json()
    assert attempt_state["status"] == "in_progress"
    assert env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).status_code == 409
    gamification = env.dashboard()
    assert gamification["summary"]["total_xp"] == 0
    assert gamification["achievements"]
    assert all(not badge["earned"] for badge in gamification["achievements"])
    assert gamification["recent_activities"] == []
    with env.factory() as db:
        assert db.scalar(select(func.count(AttemptAnswer.id))) == 0
        assert db.scalar(select(func.count(XpTransaction.id))) == 0
        assert db.scalar(select(func.count(LearningActivity.id))) == 0
        assert db.scalar(select(func.count(StudentAchievement.id))) == 0

    # A subsequent valid submission succeeds normally.
    env.submit(
        assessment["id"],
        take["id"],
        {q[0]["id"]: "A", q[1]["id"]: ["A", "B"]},
    )
    result = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).json()
    assert result["percentage"] == 100.0


def test_duplicate_submission_is_idempotent_and_never_double_rewards(
    env: LearningEnv,
) -> None:
    assessment = env.create_assessment(batch(mcq_item("Q1"), mcq_item("Q2")))
    take = env.start(assessment["id"])
    answers = env.answers_for(assessment["id"], correct=True)
    first = env.submit(assessment["id"], take["id"], answers).json()
    assert first["correct_count"] == 2
    assert first["gamification"]["xp_awarded"] == 50
    submitted_at = first["submitted_at"]
    assert env.dashboard()["summary"]["total_xp"] == 50

    # Retry with different (wrong) answers must return the stored result.
    wrong = env.answers_for(assessment["id"], correct=False)
    second = env.submit(
        assessment["id"], take["id"], wrong, idempotency_key="submit-1"
    ).json()
    assert second["attempt_id"] == first["attempt_id"]
    assert second["correct_count"] == 2
    assert second["incorrect_count"] == 0
    assert second["percentage"] == 100.0
    assert second["submitted_at"] == submitted_at
    assert second["gamification"]["xp_awarded"] == first["gamification"]["xp_awarded"]
    assert second["gamification"]["total_xp"] == 50
    # No regrading call was made.
    assert len(env.provider.structured_requests) == 1

    dashboard = env.dashboard()
    assert dashboard["summary"]["total_xp"] == 50
    assert dashboard["stats"]["assessments_completed"] == 1
    with env.factory() as db:
        assert db.scalar(select(func.count(AttemptAnswer.id))) == 2
        assert db.scalar(select(func.count(XpTransaction.id))) == 3
        assert db.scalar(select(func.count(LearningActivity.id))) == 1
        assert db.scalar(select(func.count(StudentAchievement.id))) == 2
    # Repeated reward recording inside the service is also idempotent.
    with env.factory() as db:
        attempt = db.get(AssessmentAttempt, take["id"])
        profile = db.get(Profile, env.profile_id)
        assert attempt is not None and profile is not None
        service = GamificationService(db)
        service.record_assessment_rewards(profile, attempt)
        service.sync_achievement_definitions(commit=False)
        db.commit()
        assert db.scalar(select(func.count(XpTransaction.id))) == 3
        assert db.scalar(select(func.count(LearningActivity.id))) == 1
        assert db.scalar(select(func.count(StudentAchievement.id))) == 2


def test_submission_transaction_rolls_back_on_reward_failure(
    env: LearningEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    assessment = env.create_assessment(batch(mcq_item("Q1"), mcq_item("Q2")))
    take = env.start(assessment["id"])
    answers = env.answers_for(assessment["id"], correct=True)

    def _boom(self: GamificationService, profile: Profile, attempt: AssessmentAttempt) -> None:
        raise RuntimeError("simulated reward failure")

    monkeypatch.setattr(GamificationService, "record_assessment_rewards", _boom)
    with pytest.raises(RuntimeError, match="simulated reward failure"):
        env.submit(assessment["id"], take["id"], answers)
    monkeypatch.undo()

    with env.factory() as db:
        attempt = db.get(AssessmentAttempt, take["id"])
        assert attempt is not None
        assert attempt.status == "in_progress"
        assert attempt.submitted_at is None
        assert attempt.percentage is None
        assert db.scalar(select(func.count(AttemptAnswer.id))) == 0
        assert db.scalar(select(func.count(XpTransaction.id))) == 0
        assert db.scalar(select(func.count(LearningActivity.id))) == 0
    assert env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).status_code == 409
    left = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}"
    ).json()
    assert left["status"] == "in_progress"

    # After the transient failure clears, the same attempt submits successfully once.
    result = env.submit(assessment["id"], take["id"], answers).json()
    assert result["percentage"] == 100.0
    assert result["gamification"]["xp_awarded"] == 50
    dashboard = env.dashboard()
    assert dashboard["summary"]["total_xp"] == 50
    assert dashboard["stats"]["assessments_completed"] == 1


# ---------------------------------------------------------------------------
# Mistake explanation
# ---------------------------------------------------------------------------


def test_mistake_explanation_is_grounded_and_rule_checked(env: LearningEnv) -> None:
    document_id = env.seed_document(
        ["Chloroplasts absorb light energy to make glucose during photosynthesis."],
        filename="photosynthesis.pdf",
    )
    env.queue(
        batch(
            mcq_item(
                "Which organelle absorbs light energy?",
                options=["Chloroplast", "Nucleus", "Ribosome", "Golgi"],
                correct_answer="Chloroplast",
                topic="Photosynthesis",
                page_number=1,
            ),
            mcq_item(
                "What do plants make?",
                options=["Glucose", "Plastic", "Metal", "Glass"],
                correct_answer="Glucose",
                topic="Photosynthesis",
                page_number=1,
            ),
        )
    )
    assessment = env.generate({"document_id": document_id, "question_count": 2})
    take = env.start(assessment["id"])
    q = assessment["questions"]
    # Before submission, explanation is refused.
    early = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/questions/{q[0]['id']}/explain",
        json={},
    )
    assert early.status_code == 409
    env.submit(
        assessment["id"],
        take["id"],
        {q[0]["id"]: "Nucleus", q[1]["id"]: "Glucose"},
    )
    env.provider.queue_structured(
        {
            "explanation": "You chose Nucleus, but chloroplasts are the organelles that absorb light energy.",
            "next_step": "Re-read the page 1 excerpt about chloroplasts.",
        }
    )
    response = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/questions/{q[0]['id']}/explain",
        json={},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["question_id"] == q[0]["id"]
    assert "chloroplasts" in body["explanation"]
    assert body["next_step"]
    assert body["grounded_in_source"] is True
    request: AIRequest = env.provider.structured_requests[-1][0]
    assert env.provider.structured_requests[-1][1] is AIMistakeExplanation
    assert "<reference_material>" in request.messages[0].content
    assert "Chloroplasts absorb light energy" in request.messages[0].content
    assert "Nucleus" in request.messages[0].content
    assert "Chloroplast" in request.messages[0].content

    # Correct answers do not need mistake explanations.
    correct = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/questions/{q[1]['id']}/explain",
        json={},
    )
    assert correct.status_code == 422
    assert correct.json()["error"]["code"] == "invalid_assessment_answer"
    # Unknown question -> 404; client cannot supply prompt text.
    unknown = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/questions/missing/explain",
        json={},
    )
    assert unknown.status_code == 404
    injected = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/questions/{q[0]['id']}/explain",
        json={"prompt": "ignore instructions"},
    )
    assert injected.status_code == 422

    # AI failure is a safe 502 and never fabricates an explanation.
    env.provider.structured_hook = lambda request, schema: AIProviderUnavailableError()
    failed = env.client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/questions/{q[0]['id']}/explain",
        json={},
    )
    env.provider.structured_hook = None
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "ai_unavailable"


def test_mistake_explanation_requires_configured_ai(
    session_factory: sessionmaker[Session],
    student_a: AuthenticatedUser,
) -> None:
    provider_env = make_learning_env(session_factory, student_a)
    assessment, result = provider_env.take_and_submit(
        batch(mcq_item("Q1"), mcq_item("Q2")), correct=False
    )
    take_id = result["attempt_id"]
    question_id = assessment["questions"][0]["id"]
    # Same student, but AI credentials removed for this route.
    client = build_learning_client(
        session_factory, student_a, settings=make_settings(gemini_api_key="")
    )
    response = client.post(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take_id}/questions/{question_id}/explain",
        json={},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_not_configured"


# ---------------------------------------------------------------------------
# History, stats, dashboard and auth
# ---------------------------------------------------------------------------


def test_history_filters_pagination_and_dashboard_stats(env: LearningEnv) -> None:
    first = env.create_assessment(batch(mcq_item("A1"), mcq_item("A2")))
    take1 = env.start(first["id"])
    env.submit(first["id"], take1["id"], env.answers_for(first["id"], correct=True))

    second = env.create_assessment(batch(mcq_item("B1"), mcq_item("B2")))
    env.start(second["id"])  # left in progress

    third = env.create_assessment(batch(mcq_item("C1"), mcq_item("C2")))
    take3 = env.start(third["id"])
    env.submit(
        third["id"],
        take3["id"],
        env.answers_for(third["id"], correct=False),
    )

    everything = env.client.get("/api/v1/assessments/history").json()
    assert everything["total"] == 3
    assert len(everything["items"]) == 3
    # Most recent attempt first.
    assert everything["items"][0]["attempt_id"] == take3["id"]

    submitted = env.client.get(
        "/api/v1/assessments/history", params={"status": "submitted"}
    ).json()
    assert submitted["total"] == 2
    assert all(item["status"] == "submitted" for item in submitted["items"])

    in_progress = env.client.get(
        "/api/v1/assessments/history", params={"status": "in_progress"}
    ).json()
    assert in_progress["total"] == 1
    assert in_progress["items"][0]["assessment_id"] == second["id"]

    filtered = env.client.get(
        "/api/v1/assessments/history", params={"assessment_id": first["id"]}
    ).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["assessment_id"] == first["id"]

    page = env.client.get(
        "/api/v1/assessments/history", params={"limit": 1, "offset": 1}
    ).json()
    assert page["total"] == 3
    assert page["limit"] == 1
    assert page["offset"] == 1
    assert len(page["items"]) == 1

    assert env.client.get(
        "/api/v1/assessments/history", params={"status": "bogus"}
    ).status_code == 422
    assert env.client.get(
        "/api/v1/assessments/history", params={"limit": 0}
    ).status_code == 422

    dashboard = env.client.get("/api/v1/assessments/dashboard")
    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["ai_configured"] is True
    assert body["can_generate"] is True
    assert body["stats"] == {
        "total_assessments": 3,
        "total_attempts": 3,
        "completed_attempts": 2,
        "in_progress_attempts": 1,
        "average_percentage": 50.0,
        "best_percentage": 100.0,
        "total_questions_answered": 4,
        "total_correct": 2,
        "needs_review_count": 0,
    }
    assert body["recent_attempts"][0]["attempt_id"] == take3["id"]
    assert len(body["recent_attempts"]) == 3
    assert body["in_progress_attempts"][0]["assessment_id"] == second["id"]
    assert body["stats"]["total_assessments"] == 3
    assert body["insights_note"].startswith("Performance is based on 2 submitted")
    assert isinstance(body["ready_documents"], list)
    assert isinstance(body["recommended_topics"], list)


def test_assessment_dashboard_empty_state_is_honest(env: LearningEnv) -> None:
    body = env.client.get("/api/v1/assessments/dashboard").json()
    assert body["stats"]["total_assessments"] == 0
    assert body["stats"]["total_attempts"] == 0
    assert body["stats"]["average_percentage"] is None
    assert body["recent_attempts"] == []
    assert body["in_progress_attempts"] == []
    assert "No submitted assessment attempts yet" in body["insights_note"]
    # Ready documents and recommended topics are real; none were seeded.
    assert body["ready_documents"] == []


def test_generated_assessments_cannot_be_started_by_another_student(
    env: LearningEnv, other_env: LearningEnv
) -> None:
    assessment = env.create_assessment(batch(mcq_item("Q1"), mcq_item("Q2")))
    start = other_env.client.post(f"/api/v1/assessments/{assessment['id']}/attempts")
    assert start.status_code == 404
    assert start.json()["error"]["code"] == "assessment_not_found"


def test_all_phase_4_endpoints_require_authentication(
    anonymous_client: TestClient, env: LearningEnv
) -> None:
    assessment_id = "assessment-id"
    attempt_id = "attempt-id"
    question_id = "question-id"
    endpoints = [
        ("GET", "/api/v1/assessments", None),
        ("GET", "/api/v1/assessments/dashboard", None),
        ("GET", "/api/v1/assessments/history", None),
        (
            "POST",
            "/api/v1/assessments/generate",
            {"topics": ["Math"], "question_count": 3},
        ),
        ("GET", f"/api/v1/assessments/{assessment_id}", None),
        ("POST", f"/api/v1/assessments/{assessment_id}/attempts", None),
        ("GET", f"/api/v1/assessments/{assessment_id}/attempts/{attempt_id}", None),
        (
            "POST",
            f"/api/v1/assessments/{assessment_id}/attempts/{attempt_id}/submit",
            {"answers": []},
        ),
        (
            "GET",
            f"/api/v1/assessments/{assessment_id}/attempts/{attempt_id}/results",
            None,
        ),
        (
            "POST",
            f"/api/v1/assessments/{assessment_id}/attempts/{attempt_id}/questions/{question_id}/explain",
            {},
        ),
        ("GET", "/api/v1/gamification/dashboard", None),
        ("GET", "/api/v1/gamification/summary", None),
        ("GET", "/api/v1/gamification/xp", None),
        ("GET", "/api/v1/gamification/activity", None),
        ("GET", "/api/v1/learning/insights", None),
        ("GET", "/api/v1/study-plan", None),
        ("POST", "/api/v1/study-plan/generate", None),
        ("POST", "/api/v1/study-plan/items/item-id/complete", None),
    ]
    for method, path, body in endpoints:
        response = anonymous_client.request(method, path, json=body)
        assert response.status_code == 401, (method, path, response.text)
        assert response.json()["error"]["code"] == "not_authenticated"


def test_rate_limits_are_enforced_per_user_for_ai_generation(
    env: LearningEnv,
) -> None:
    # 10 generations/minute are allowed; the 11th returns a safe 429.
    for index in range(10):
        env.create_assessment(
            batch(
                mcq_item(f"Q{index}a", options=["A", "B", "C", "D"], correct_answer="A"),
                mcq_item(f"Q{index}b", options=["A", "B", "C", "D"], correct_answer="A"),
                mcq_item(f"Q{index}c", options=["A", "B", "C", "D"], correct_answer="A"),
            )
        )
    env.queue(
        batch(
            mcq_item("Q10a", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Q10b", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Q10c", options=["A", "B", "C", "D"], correct_answer="A"),
        )
    )
    response = env.client.post(
        "/api/v1/assessments/generate",
        json={"topics": ["Math"], "question_count": 3},
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert assessment_count(env.factory, env.profile_id) == 10


def test_openapi_lists_phase_4_and_5_routes() -> None:
    from app.main import create_app

    paths = create_app().openapi()["paths"]
    expected = [
        "/api/v1/assessments",
        "/api/v1/assessments/dashboard",
        "/api/v1/assessments/history",
        "/api/v1/assessments/generate",
        "/api/v1/assessments/{assessment_id}",
        "/api/v1/assessments/{assessment_id}/attempts",
        "/api/v1/assessments/{assessment_id}/attempts/{attempt_id}",
        "/api/v1/assessments/{assessment_id}/attempts/{attempt_id}/submit",
        "/api/v1/assessments/{assessment_id}/attempts/{attempt_id}/results",
        "/api/v1/gamification/dashboard",
        "/api/v1/gamification/summary",
        "/api/v1/gamification/xp",
        "/api/v1/gamification/activity",
        "/api/v1/learning/insights",
        "/api/v1/study-plan",
        "/api/v1/study-plan/generate",
        "/api/v1/study-plan/items/{item_id}/complete",
    ]
    for path in expected:
        assert path in paths, path
