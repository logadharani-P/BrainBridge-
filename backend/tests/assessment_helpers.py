"""Shared builders and fakes for Phase 4 + 5 assessment/gamification tests.

No test performs network I/O. AI output is supplied by ``ScriptedAIProvider``
from ``document_helpers``; documents are seeded ready rows owned by a profile.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import (
    get_ai_provider,
    get_optional_ai_provider,
    get_settings,
)
from app.core.security import AuthenticatedUser
from app.models.assessment import Assessment, AssessmentAttempt, AssessmentQuestion
from app.models.profile import Profile
from app.models.resource import SavedBook
from tests.conftest import build_client
from tests.document_helpers import (
    ScriptedAIProvider,
    make_settings,
    seed_profile,
    seed_study_document,
)

_UNSET = object()


def override_learning_deps(
    client: TestClient,
    *,
    ai_provider: Any = _UNSET,
    optional_ai_provider: Any = _UNSET,
    settings: Any = None,
) -> None:
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    if ai_provider is not _UNSET:
        overrides[get_ai_provider] = lambda: ai_provider
    if optional_ai_provider is not _UNSET:
        overrides[get_optional_ai_provider] = lambda: optional_ai_provider
    if settings is not None:
        overrides[get_settings] = lambda: settings


def build_learning_client(
    factory: sessionmaker[Session],
    user: AuthenticatedUser,
    *,
    ai_provider: Any = _UNSET,
    optional_ai_provider: Any = _UNSET,
    settings: Any = None,
) -> TestClient:
    client = build_client(factory, user)
    override_learning_deps(
        client,
        ai_provider=ai_provider,
        optional_ai_provider=optional_ai_provider,
        settings=settings or make_settings(),
    )
    return client


# ---------------------------------------------------------------------------
# AI question payload builders
# ---------------------------------------------------------------------------


def _prompt(text: str) -> str:
    """Pad very short test labels to meet the production prompt minimum."""
    cleaned = text.strip()
    return cleaned if len(cleaned) >= 3 else f"Question {cleaned}"


def mcq_item(
    prompt: str,
    *,
    options: list[str] | None = None,
    correct_answer: str | None = None,
    explanation: str = "The correct option follows from the stated fact.",
    topic: str | None = "Cells",
    difficulty: str = "medium",
    page_number: int | None = None,
    slide_number: int | None = None,
) -> dict[str, Any]:
    opts = options or ["Chloroplast", "Nucleus", "Ribosome", "Golgi"]
    return {
        "question_type": "mcq",
        "prompt": _prompt(prompt),
        "options": opts,
        "correct_answer": correct_answer or opts[0],
        "rubric": None,
        "explanation": explanation,
        "topic": topic,
        "difficulty": difficulty,
        "page_number": page_number,
        "slide_number": slide_number,
    }


def multi_item(
    prompt: str,
    *,
    options: list[str] | None = None,
    correct_answer: list[str] | None = None,
    topic: str | None = "Cells",
    page_number: int | None = None,
    slide_number: int | None = None,
) -> dict[str, Any]:
    opts = options or ["Photosynthesis", "Respiration", "Mitosis", "Digestion"]
    return {
        "question_type": "multiple_select",
        "prompt": _prompt(prompt),
        "options": opts,
        "correct_answer": correct_answer or [opts[0], opts[1]],
        "rubric": None,
        "explanation": "Both listed processes occur in the stated context.",
        "topic": topic,
        "difficulty": "medium",
        "page_number": page_number,
        "slide_number": slide_number,
    }


def tf_item(
    prompt: str,
    *,
    correct_answer: str = "True",
    topic: str | None = "Cells",
    page_number: int | None = None,
    slide_number: int | None = None,
) -> dict[str, Any]:
    return {
        "question_type": "true_false",
        "prompt": _prompt(prompt),
        "options": ["True", "False"],
        "correct_answer": correct_answer,
        "rubric": None,
        "explanation": "The statement matches the supplied material.",
        "topic": topic,
        "difficulty": "easy",
        "page_number": page_number,
        "slide_number": slide_number,
    }


def short_item(
    prompt: str,
    *,
    correct_answer: str = "The Calvin cycle uses CO2 and energy to make glucose.",
    rubric: list[str] | None = None,
    topic: str | None = "Photosynthesis",
    page_number: int | None = None,
    slide_number: int | None = None,
) -> dict[str, Any]:
    return {
        "question_type": "short_answer",
        "prompt": _prompt(prompt),
        "options": None,
        "correct_answer": correct_answer,
        "rubric": rubric or ["Mentions the Calvin cycle", "Mentions CO2 fixation"],
        "explanation": "The Calvin cycle fixes carbon dioxide using ATP and NADPH.",
        "topic": topic,
        "difficulty": "hard",
        "page_number": page_number,
        "slide_number": slide_number,
    }


def batch(*items: dict[str, Any]) -> dict[str, Any]:
    return {"questions": list(items)}


def five_mcq_batch(topic: str = "Cells", prefix: str = "Question") -> dict[str, Any]:
    return batch(
        *[
            mcq_item(
                f"{prefix} {index}: Which organelle is described in fact {index}?",
                options=[f"Answer {index}A {topic}", f"Answer {index}B", f"Answer {index}C", f"Answer {index}D"],
                topic=topic,
            )
            for index in range(1, 6)
        ]
    )


# ---------------------------------------------------------------------------
# Test environment wrapper
# ---------------------------------------------------------------------------


class LearningEnv(SimpleNamespace):
    client: TestClient
    provider: ScriptedAIProvider
    factory: sessionmaker[Session]
    user: AuthenticatedUser
    profile_id: str

    def db_profile(self) -> Profile:
        with self.factory() as db:
            profile = db.scalar(select(Profile).where(Profile.id == self.profile_id))
            assert profile is not None
            return profile

    def queue(self, *values: Any) -> None:
        self.provider.queue_structured(*values)

    def generate(self, payload: dict[str, Any], *, expect: int = 201) -> dict[str, Any]:
        response = self.client.post("/api/v1/assessments/generate", json=payload)
        assert response.status_code == expect, response.text
        return response.json()

    def create_assessment(
        self, batch_payload: dict[str, Any], *, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self.queue(batch_payload)
        body = {
            "topics": ["Cells"],
            "question_count": len(batch_payload["questions"]),
            "difficulty": "medium",
        }
        if payload:
            body.update(payload)
        return self.generate(body)

    def start(self, assessment_id: str, *, expect: int = 201) -> dict[str, Any]:
        response = self.client.post(f"/api/v1/assessments/{assessment_id}/attempts")
        assert response.status_code == expect, response.text
        return response.json()

    def answers_for(
        self, assessment_id: str, *, correct: bool = True
    ) -> dict[str, Any]:
        with self.factory() as db:
            rows = list(
                db.scalars(
                    select(AssessmentQuestion)
                    .where(AssessmentQuestion.assessment_id == assessment_id)
                    .order_by(AssessmentQuestion.position.asc())
                ).all()
            )
        answers: dict[str, Any] = {}
        for row in rows:
            expected = row.correct_answer
            qtype = row.question_type
            if qtype in ("mcq", "true_false"):
                if correct:
                    answers[row.id] = expected
                else:
                    wrong = [
                        option
                        for option in (row.options or [])
                        if option != expected
                    ]
                    answers[row.id] = wrong[0] if wrong else "Wrong"
            elif qtype == "multiple_select":
                expected_list = list(expected)
                if correct:
                    answers[row.id] = expected_list
                else:
                    wrong_options = [
                        option
                        for option in (row.options or [])
                        if option not in expected_list
                    ]
                    answers[row.id] = wrong_options[:1] or ["Wrong"]
            else:
                answers[row.id] = expected if correct else "A completely different answer."
        return answers

    def submit(
        self,
        assessment_id: str,
        attempt_id: str,
        answers: dict[str, Any] | list[dict[str, Any]],
        *,
        expect: int = 200,
        idempotency_key: str | None = None,
    ) -> Any:
        if isinstance(answers, dict):
            items = [
                {"question_id": question_id, "answer": answer}
                for question_id, answer in answers.items()
            ]
        else:
            items = answers
        payload: dict[str, Any] = {"answers": items}
        if idempotency_key is not None:
            payload["idempotency_key"] = idempotency_key
        response = self.client.post(
            f"/api/v1/assessments/{assessment_id}/attempts/{attempt_id}/submit",
            json=payload,
        )
        if expect is not None:
            assert response.status_code == expect, response.text
        return response

    def take_and_submit(
        self,
        batch_payload: dict[str, Any],
        *,
        payload: dict[str, Any] | None = None,
        correct: bool = True,
        answer_overrides: dict[int, Any] | None = None,
        omit_positions: set[int] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        assessment = self.create_assessment(batch_payload, payload=payload)
        take = self.start(assessment["id"])
        answers = self.answers_for(assessment["id"], correct=correct)
        if answer_overrides or omit_positions:
            with self.factory() as db:
                questions = list(
                    db.scalars(
                        select(AssessmentQuestion)
                        .where(AssessmentQuestion.assessment_id == assessment["id"])
                        .order_by(AssessmentQuestion.position.asc())
                    ).all()
                )
            for position, value in (answer_overrides or {}).items():
                answers[questions[position].id] = value
            for position in omit_positions or set():
                answers.pop(questions[position].id, None)
        result = self.submit(assessment["id"], take["id"], answers).json()
        return assessment, result

    def seed_document(
        self,
        chunk_texts: list[str],
        *,
        filename: str = "biology.pdf",
        file_type: str = "pdf",
    ) -> str:
        with self.factory() as db:
            document = seed_study_document(
                db,
                profile_id=self.profile_id,
                chunk_texts=chunk_texts,
                filename=filename,
                file_type=file_type,
            )
            return document.id

    def dashboard(self) -> dict[str, Any]:
        response = self.client.get("/api/v1/gamification/dashboard")
        assert response.status_code == 200, response.text
        return response.json()

    def insights(self) -> dict[str, Any]:
        response = self.client.get("/api/v1/learning/insights")
        assert response.status_code == 200, response.text
        return response.json()


def make_learning_env(
    session_factory: sessionmaker[Session],
    user: AuthenticatedUser,
    *,
    interests: list[str] | None = None,
    programme: str | None = "Computer Science",
    settings: Any = None,
) -> LearningEnv:
    provider = ScriptedAIProvider()
    client = build_learning_client(
        session_factory,
        user,
        ai_provider=provider,
        optional_ai_provider=provider,
        settings=settings or make_settings(gemini_api_key="test-key"),
    )
    with session_factory() as db:
        profile = seed_profile(db, user.id, email=user.email or "student@example.edu")
        profile.programme = programme
        if interests:
            from app.models.profile import StudentInterest

            existing = {item.category for item in profile.interests}
            for category in interests:
                if category not in existing:
                    db.add(StudentInterest(profile_id=profile.id, category=category))
        db.commit()
        profile_id = profile.id
    return LearningEnv(
        client=client,
        provider=provider,
        factory=session_factory,
        user=user,
        profile_id=profile_id,
    )


def attempt_count(factory: sessionmaker[Session], profile_id: str) -> int:
    with factory() as db:
        return len(
            db.scalars(
                select(AssessmentAttempt).where(
                    AssessmentAttempt.profile_id == profile_id
                )
            ).all()
        )


def assessment_count(factory: sessionmaker[Session], profile_id: str) -> int:
    with factory() as db:
        return len(
            db.scalars(
                select(Assessment).where(Assessment.profile_id == profile_id)
            ).all()
        )


def query_rows(factory: sessionmaker[Session], model: Any, **filters: Any) -> list[Any]:
    with factory() as db:
        stmt = select(model)
        for key, value in filters.items():
            stmt = stmt.where(getattr(model, key) == value)
        return list(db.scalars(stmt).all())
