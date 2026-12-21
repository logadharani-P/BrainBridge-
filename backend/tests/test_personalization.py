"""Phase 5 personalization tests: insights, recommendations, study plans.

Everything is computed from real SQLite rows seeded through the real API or
ORM models. AI generation is faked in-process; no network is used.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import AuthenticatedUser
from app.models.assessment import AssessmentAttempt, AssessmentQuestion
from app.models.gamification import (
    LearningActivity,
    StudentAchievement,
    StudyPlan,
    StudyPlanItem,
    XpTransaction,
)
from app.models.profile import Profile, StudentInterest
from app.models.resource import ResourceHistory, SavedBook
from app.services.gamification.service import GamificationService
from app.services.personalization.plans import week_bounds
from tests.assessment_helpers import (
    LearningEnv,
    batch,
    make_learning_env,
    mcq_item,
    short_item,
)
from tests.document_helpers import seed_profile

UTC = timezone.utc


@pytest.fixture()
def env(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> LearningEnv:
    return make_learning_env(session_factory, student_a)


def _mcq_batch(specs: list[tuple[str, str]]) -> dict[str, Any]:
    return batch(
        *[
            mcq_item(
                prompt,
                options=["A", "B", "C", "D"],
                correct_answer="A",
                topic=topic,
            )
            for prompt, topic in specs
        ]
    )


def _take_mcq(
    env: LearningEnv,
    specs: list[tuple[str, str]],
    *,
    wrong: set[int] | None = None,
    omit: set[int] | None = None,
    payload: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    topics: list[str] = []
    for _, topic in specs:
        if topic not in topics:
            topics.append(topic)
    if payload is None:
        payload = {"topics": topics}
    overrides = {index: "B" for index in (wrong or set())}
    return env.take_and_submit(
        _mcq_batch(specs),
        payload=payload,
        answer_overrides=overrides,
        omit_positions=set(omit or set()),
    )


def _add_interest(env: LearningEnv, category: str) -> None:
    with env.factory() as db:
        existing = db.scalar(
            select(StudentInterest).where(
                StudentInterest.profile_id == env.profile_id,
                StudentInterest.category == category,
            )
        )
        if existing is None:
            db.add(StudentInterest(profile_id=env.profile_id, category=category))
            db.commit()


def _recs_by_kind(insights: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for rec in insights["recommendations"]:
        grouped.setdefault(rec["kind"], []).append(rec)
    return grouped


# ---------------------------------------------------------------------------
# Empty and insufficient-data states
# ---------------------------------------------------------------------------


def test_fresh_user_insights_are_honest_and_invent_no_history(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> None:
    env = make_learning_env(session_factory, student_a, programme=None)
    insights = env.insights()

    assert insights["overall"] == {
        "total_attempts": 0,
        "completed_attempts": 0,
        "in_progress_attempts": 0,
        "average_percentage": None,
        "best_percentage": None,
        "latest_percentage": None,
        "total_answered": 0,
        "total_correct": 0,
        "total_incorrect": 0,
        "total_needs_review": 0,
        "accuracy": None,
        "trend": "not_enough_data",
        "trend_delta_points": None,
    }
    assert insights["topics"] == []
    assert insights["strengths"] == []
    assert insights["focus_topics"] == []
    assert insights["repeated_mistakes"] == []
    assert insights["weak_question_types"] == []
    assert insights["trend_points"] == []
    assert insights["has_assessment_data"] is False
    assert insights["generated_at"]
    assert len(insights["insufficient_data"]) == 1
    assert insights["insufficient_data"][0].startswith(
        "No submitted assessments yet, so there is no assessment-based"
    )

    recs = insights["recommendations"]
    assert len(recs) == 1
    first = recs[0]
    assert first["id"] == "first-assessment"
    assert first["kind"] == "try_assessment"
    assert first["title"] == "Start your first assessment"
    assert "No submitted assessment results exist yet" in first["why"]
    assert "strengths, gaps" in first["why"]
    assert first["evidence"] == []
    assert first["action_label"] == "Create an assessment"
    assert first["action_route"] == "/assessments"
    assert first["priority"] == "high"
    assert first["topic"] is None
    assert first["what"]

    with env.factory() as db:
        assert db.scalar(select(func.count(AssessmentAttempt.id))) == 0
        assert db.scalar(select(func.count(LearningActivity.id))) == 0
        assert db.scalar(select(func.count(XpTransaction.id))) == 0


def test_fresh_user_with_profile_signals_gets_grounded_recommendations(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> None:
    env = make_learning_env(
        session_factory,
        student_a,
        interests=["Programming"],
        programme="Computer Science",
    )
    doc_id = env.seed_document(
        ["Variables store values in Python programs."], filename="python-notes.pdf"
    )
    with env.factory() as db:
        db.add(
            SavedBook(
                profile_id=env.profile_id,
                provider="google_books",
                provider_id="book-1",
                title="Python Basics",
            )
        )
        db.add(
            ResourceHistory(
                profile_id=env.profile_id,
                resource_type="book",
                provider="google_books",
                provider_id="book-1",
                action="viewed",
            )
        )
        db.add(
            ResourceHistory(
                profile_id=env.profile_id,
                resource_type="book",
                provider="google_books",
                query="python",
                action="searched",
            )
        )
        db.commit()

    insights = env.insights()
    # Reading/saving resources is not treated as assessment mastery.
    assert insights["has_assessment_data"] is False
    assert insights["topics"] == []
    assert insights["strengths"] == []
    assert insights["overall"]["accuracy"] is None
    assert insights["overall"]["completed_attempts"] == 0

    recs = insights["recommendations"]
    assert [rec["kind"] for rec in recs] == [
        "review_material",
        "try_assessment",
        "explore_resource",
    ]

    material = recs[0]
    assert material["id"] == f"review-material-{doc_id}"
    assert material["title"] == "Review your uploaded material: python-notes.pdf"
    assert "have not taken an assessment yet" in material["why"]
    assert material["evidence"] == [
        {"label": "Ready documents", "value": "1"},
        {"label": "Most recent", "value": "python-notes.pdf"},
    ]
    assert material["action_route"] == "/materials"
    assert material["priority"] == "high"

    try_rec = recs[1]
    assert try_rec["id"] == "first-assessment"
    assert try_rec["evidence"] == [
        {"label": "Programme", "value": "Computer Science"},
        {"label": "Selected interests", "value": "Programming"},
        {"label": "Ready documents", "value": "1"},
    ]

    resource = recs[2]
    assert resource["id"] == "resource-programming"
    assert resource["kind"] == "explore_resource"
    assert resource["title"] == "Explore books or videos on Programming"
    assert resource["topic"] == "Programming"
    assert resource["why"] == (
        "Programming is one of the learning interests saved in your profile."
    )
    assert resource["evidence"] == [
        {"label": "Selected interest", "value": "Programming"},
        {"label": "Saved resources", "value": "1"},
        {"label": "Resource history entries", "value": "2"},
    ]
    assert resource["action_route"] == "/books"
    assert resource["priority"] == "low"
    assert "master" not in resource["why"].lower()
    assert "master" not in resource["what"].lower()


def test_in_progress_attempt_gets_resume_recommendation(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> None:
    env = make_learning_env(session_factory, student_a, interests=["Programming"])
    assessment = env.create_assessment(
        _mcq_batch([("Resume question one", "Cells"), ("Resume question two", "Cells")]),
        payload={"topics": ["Cells"]},
    )
    take = env.start(assessment["id"])

    insights = env.insights()
    assert insights["overall"]["total_attempts"] == 1
    assert insights["overall"]["completed_attempts"] == 0
    assert insights["overall"]["in_progress_attempts"] == 1
    assert insights["overall"]["average_percentage"] is None
    assert insights["has_assessment_data"] is False

    kinds = [rec["kind"] for rec in insights["recommendations"]]
    assert kinds == ["resume_attempt", "explore_resource"]
    resume = insights["recommendations"][0]
    assert resume["id"] == f"resume-{take['id']}"
    assert resume["title"] == f"Resume: {assessment['title']}"
    assert "still in progress" in resume["why"]
    assert "no score or analysis exists" in resume["why"]
    labels = [item["label"] for item in resume["evidence"]]
    assert labels == ["Attempt", "Started"]
    assert resume["evidence"][0]["value"] == assessment["title"]
    assert resume["evidence"][1]["value"].endswith("UTC")
    assert resume["action_route"] == f"/assessments/{assessment['id']}"
    assert resume["action_label"] == "Resume assessment"
    assert resume["priority"] == "high"

    # Starting an attempt is not verified activity and awards no XP.
    dashboard = env.dashboard()
    assert dashboard["summary"]["total_xp"] == 0
    assert dashboard["summary"]["current_streak"] == 0
    assert dashboard["recent_activities"] == []
    assert dashboard["stats"]["assessments_completed"] == 0


def test_single_low_score_is_not_labelled_a_persistent_weakness(
    env: LearningEnv,
) -> None:
    _take_mcq(
        env,
        [
            ("Single Algebra one", "Algebra"),
            ("Single Algebra two", "Algebra"),
            ("Single Algebra three", "Algebra"),
        ],
        wrong={0, 1, 2},
    )
    insights = env.insights()
    overall = insights["overall"]
    assert overall["completed_attempts"] == 1
    assert overall["average_percentage"] == 0.0
    assert overall["best_percentage"] == 0.0
    assert overall["latest_percentage"] == 0.0
    assert overall["total_correct"] == 0
    assert overall["total_incorrect"] == 3
    assert overall["accuracy"] == 0.0
    assert overall["trend"] == "not_enough_data"
    assert overall["trend_delta_points"] is None
    assert len(insights["trend_points"]) == 1
    assert insights["trend_points"][0]["percentage"] == 0.0
    assert insights["has_assessment_data"] is True

    topic = insights["topics"][0]
    assert topic["topic"] == "Algebra"
    assert topic["graded"] == 3
    assert topic["correct"] == 0
    assert topic["incorrect"] == 3
    assert topic["accuracy"] == 0.0
    assert topic["assessments_count"] == 1
    assert topic["status"] == "developing"
    assert "single-assessment sample" in topic["evidence_note"]
    assert "not treating it as a persistent weakness" not in topic["evidence_note"]
    assert "more evidence is needed" in topic["evidence_note"]

    assert insights["strengths"] == []
    assert insights["focus_topics"] == []
    assert insights["repeated_mistakes"] == []
    assert any(
        "A learning trend needs at least two scored attempts" in note
        for note in insights["insufficient_data"]
    )

    # Weak question type detection is separate and requires 3 graded items.
    assert len(insights["weak_question_types"]) == 1
    weak = insights["weak_question_types"][0]
    assert weak["question_type"] == "mcq"
    assert weak["status"] == "needs_improvement"
    assert weak["evidence_note"] == "3 of 3 graded mcq answers incorrect."

    recs = insights["recommendations"]
    assert [rec["kind"] for rec in recs] == ["continue_routine"]
    routine = recs[0]
    assert routine["id"] == "continue-routine"
    assert routine["title"] == "Continue your routine with a mixed assessment"
    assert "latest scored attempt was 0%" in routine["why"]
    assert "no topic currently meets the evidence threshold" in routine["why"]
    assert routine["evidence"] == [
        {"label": "Completed assessments", "value": "1"},
        {"label": "Average score", "value": "0%"},
    ]


# ---------------------------------------------------------------------------
# Topic evidence, repeated mistakes and question-type weaknesses
# ---------------------------------------------------------------------------


def test_repeated_mistakes_require_evidence_across_multiple_assessments(
    env: LearningEnv,
) -> None:
    _take_mcq(
        env,
        [("Repeat Algebra one", "Algebra"), ("Repeat Algebra two", "Algebra")],
        wrong={0, 1},
    )
    after_first = env.insights()
    assert after_first["topics"][0]["status"] == "developing"
    assert after_first["topics"][0]["graded"] == 2
    assert after_first["topics"][0]["assessments_count"] == 1
    assert after_first["repeated_mistakes"] == []
    assert after_first["focus_topics"] == []
    assert all(
        rec["kind"] not in ("revisit_mistakes", "practice_weak_topic")
        for rec in after_first["recommendations"]
    )
    assert any(
        "fewer than 3 graded answers" in note
        for note in after_first["insufficient_data"]
    )

    _take_mcq(env, [("Repeat Algebra three", "Algebra")], wrong={0})
    insights = env.insights()
    topic = {row["topic"]: row for row in insights["topics"]}["Algebra"]
    assert topic["graded"] == 3
    assert topic["incorrect"] == 3
    assert topic["accuracy"] == 0.0
    assert topic["assessments_count"] == 2
    assert topic["status"] == "needs_improvement"
    assert "3 incorrect answers across 2 assessments" in topic["evidence_note"]
    assert [row["topic"] for row in insights["focus_topics"]] == ["Algebra"]
    assert insights["strengths"] == []

    repeated = insights["repeated_mistakes"]
    assert len(repeated) == 1
    assert repeated[0]["topic"] == "Algebra"
    assert repeated[0]["incorrect_count"] == 3
    assert repeated[0]["assessments_count"] == 2
    assert repeated[0]["accuracy"] == 0.0
    assert repeated[0]["question_types"] == ["mcq"]
    assert repeated[0]["last_missed_at"].endswith("Z") or "+00:00" in repeated[0][
        "last_missed_at"
    ]

    revisit = _recs_by_kind(insights)
    assert "practice_weak_topic" not in revisit  # deduplicated by topic
    assert len(revisit["revisit_mistakes"]) == 1
    rec = revisit["revisit_mistakes"][0]
    assert rec["id"] == "revisit-algebra"
    assert rec["title"] == "Revisit repeated mistakes in Algebra"
    assert rec["topic"] == "Algebra"
    assert "You answered 3 questions incorrectly in Algebra" in rec["why"]
    assert "across 2 assessments (accuracy 0%)" in rec["why"]
    assert rec["evidence"] == [
        {"label": "Incorrect answers", "value": "3"},
        {"label": "Assessments", "value": "2"},
        {"label": "Accuracy", "value": "0%"},
    ]
    assert rec["action_route"] == "/assessments?topic=Algebra"
    assert rec["action_label"] == "Practise this topic"
    assert rec["priority"] == "high"


def test_topic_strength_and_developing_thresholds(env: LearningEnv) -> None:
    _take_mcq(
        env,
        [
            ("Strength Cells one", "Cells"),
            ("Strength Cells two", "Cells"),
            ("Strength Cells three", "Cells"),
        ],
        wrong={2},
    )
    first = env.insights()
    topic = first["topics"][0]
    assert topic["topic"] == "Cells"
    assert topic["graded"] == 3
    assert topic["correct"] == 2
    assert abs(topic["accuracy"] - (2 / 3)) < 1e-9
    assert topic["status"] == "developing"
    assert topic["evidence_note"] == "67% accuracy across 3 graded answers."
    assert first["strengths"] == []
    assert first["focus_topics"] == []

    _take_mcq(env, [("Strength Cells four", "Cells")])
    second = env.insights()
    topic = second["topics"][0]
    assert topic["graded"] == 4
    assert topic["correct"] == 3
    assert topic["accuracy"] == 0.75
    assert topic["assessments_count"] == 2
    assert topic["status"] == "strength"
    assert "3 of 4 graded answers correct across 2 assessments." in topic[
        "evidence_note"
    ]
    assert [row["topic"] for row in second["strengths"]] == ["Cells"]
    assert second["focus_topics"] == []
    assert second["repeated_mistakes"] == []
    # Scores 66.67% -> 100% is a real improving trend of >5 points.
    assert second["overall"]["trend"] == "improving"
    assert second["overall"]["trend_delta_points"] == 33.33
    assert [point["percentage"] for point in second["trend_points"]] == [66.67, 100.0]


def test_weak_question_type_thresholds_need_three_graded_answers(
    env: LearningEnv,
) -> None:
    specs = [("Weak type one", "Cells"), ("Weak type two", "Cells")]
    _, first_result = _take_mcq(env, specs, wrong={1})
    assert first_result["correct_count"] == 1
    first = env.insights()
    assert first["weak_question_types"] == []  # only 2 graded mcq answers
    assert first["topics"][0]["status"] == "developing"

    _, second_result = _take_mcq(env, specs, wrong={1})
    assert second_result["correct_count"] == 1
    second = env.insights()
    weak = second["weak_question_types"]
    assert len(weak) == 1
    assert weak[0]["question_type"] == "mcq"
    assert weak[0]["answered"] == 4
    assert weak[0]["correct"] == 2
    assert weak[0]["incorrect"] == 2
    assert weak[0]["accuracy"] == 0.5
    assert weak[0]["status"] == "needs_improvement"
    assert weak[0]["evidence_note"] == "2 of 4 graded mcq answers incorrect."

    # Same evidence also crosses the repeated-mistake threshold (50% < 60%).
    topic = second["topics"][0]
    assert topic["status"] == "needs_improvement"
    assert topic["accuracy"] == 0.5
    assert second["repeated_mistakes"][0]["incorrect_count"] == 2
    assert second["repeated_mistakes"][0]["accuracy"] == 0.5

    # 3 of 5 correct is 60-75% accuracy: flagged for practice, but "developing".
    _take_mcq(env, [("Weak type three", "Cells")])
    third = env.insights()
    weak = third["weak_question_types"][0]
    assert weak["answered"] == 5
    assert weak["correct"] == 3
    assert weak["incorrect"] == 2
    assert weak["accuracy"] == 0.6
    assert weak["status"] == "developing"
    assert weak["evidence_note"] == "3 of 5 graded mcq answers correct."

    # Two more misses: 4 of 7 = 57% -> needs improvement.
    _take_mcq(env, [("Weak type four", "Cells")], wrong={0})
    _take_mcq(env, [("Weak type five", "Cells")], wrong={0})
    fourth = env.insights()
    weak = fourth["weak_question_types"][0]
    assert weak["answered"] == 7
    assert weak["correct"] == 3
    assert weak["incorrect"] == 4
    assert abs(weak["accuracy"] - (3 / 7)) < 1e-9
    assert weak["status"] == "needs_improvement"
    assert weak["evidence_note"] == "4 of 7 graded mcq answers incorrect."


def test_needs_review_short_answers_are_not_counted_as_incorrect_or_graded(
    env: LearningEnv,
) -> None:
    assessment = env.create_assessment(
        batch(
            mcq_item(
                "Mixed question one",
                options=["A", "B", "C", "D"],
                correct_answer="A",
                topic="Biology",
            ),
            short_item(
                "Mixed question two",
                correct_answer="Reference answer one.",
                topic="Biology",
            ),
            short_item(
                "Mixed question three",
                correct_answer="Reference answer two.",
                topic="Biology",
            ),
        ),
        payload={"topics": ["Biology"]},
    )
    take = env.start(assessment["id"])
    q = assessment["questions"]
    env.provider.queue_structured(
        {
            "verdict": "uncertain",
            "confidence": "low",
            "feedback": "Too vague to grade confidently.",
        },
        {
            "verdict": "incorrect",
            "confidence": "high",
            "feedback": "Misses the key mechanism.",
        },
    )
    env.submit(
        assessment["id"],
        take["id"],
        {
            q[0]["id"]: "A",
            q[1]["id"]: "Some short response.",
            q[2]["id"]: "Another short response.",
        },
    )
    result = env.client.get(
        f"/api/v1/assessments/{assessment['id']}/attempts/{take['id']}/results"
    ).json()
    assert result["correct_count"] == 1
    assert result["incorrect_count"] == 1
    assert result["needs_review_count"] == 1
    assert result["unanswered_count"] == 0
    assert result["score_points"] == 1.0
    assert result["max_points"] == 3.0
    assert result["percentage"] is None
    # Needs-review answer earns no correct-answer XP; only completion + 1 correct.
    assert result["gamification"]["xp_awarded"] == 25
    assert env.dashboard()["summary"]["total_xp"] == 25

    insights = env.insights()
    overall = insights["overall"]
    assert overall["completed_attempts"] == 1
    assert overall["average_percentage"] is None
    assert overall["best_percentage"] is None
    assert overall["latest_percentage"] is None
    assert overall["total_answered"] == 3
    assert overall["total_correct"] == 1
    assert overall["total_incorrect"] == 1
    assert overall["total_needs_review"] == 1
    assert overall["accuracy"] == 0.5
    assert overall["trend"] == "not_enough_data"
    assert len(insights["trend_points"]) == 1
    assert insights["trend_points"][0]["percentage"] is None

    topic = insights["topics"][0]
    assert topic["topic"] == "Biology"
    assert topic["total_questions"] == 3
    assert topic["answered"] == 3
    assert topic["correct"] == 1
    assert topic["incorrect"] == 1
    assert topic["needs_review"] == 1
    assert topic["unanswered"] == 0
    assert topic["graded"] == 2
    assert topic["accuracy"] == 0.5
    assert topic["status"] == "developing"
    assert "Only 2 graded answers so far" in topic["evidence_note"]
    assert insights["weak_question_types"] == []  # each type has only 1 graded
    assert insights["repeated_mistakes"] == []
    assert insights["focus_topics"] == []
    assert insights["strengths"] == []
    assert any(
        "1 short answer still need review and were not counted as correct or incorrect."
        in note
        for note in insights["insufficient_data"]
    )
    assert any(
        "1 topic had fewer than 3 graded answers" in note
        for note in insights["insufficient_data"]
    )

    recs = insights["recommendations"]
    assert [rec["kind"] for rec in recs] == ["continue_routine"]
    assert "no scored percentage is available yet" in recs[0]["why"]
    assert recs[0]["evidence"] == [
        {"label": "Completed assessments", "value": "1"},
        {"label": "Average score", "value": "Not available"},
    ]


# ---------------------------------------------------------------------------
# Trends and metadata notes
# ---------------------------------------------------------------------------


def test_trend_classification_improving_declining_and_stable(
    session_factory: sessionmaker[Session],
) -> None:
    cases: list[tuple[str, list[int], str, float | None, list[float]]] = [
        ("improving", [1, 3], "improving", 66.67, [33.33, 100.0]),
        ("declining", [3, 1], "declining", -66.67, [100.0, 33.33]),
        ("stable", [2, 2], "stable", 0.0, [66.67, 66.67]),
    ]
    for index, (label, correct_counts, expected_trend, delta, percents) in enumerate(
        cases
    ):
        user = AuthenticatedUser(
            id=f"33333333-0000-0000-0000-00000000000{index}",
            email=f"{label}@example.edu",
        )
        case_env = make_learning_env(session_factory, user, programme=None)
        for attempt_index, correct_count in enumerate(correct_counts):
            specs = [
                (f"{label} Q{attempt_index}-{question}", "Cells") for question in range(3)
            ]
            wrong = set(range(3 - correct_count))
            _take_mcq(case_env, specs, wrong=wrong)
        insights = case_env.insights()
        overall = insights["overall"]
        assert overall["trend"] == expected_trend, label
        assert overall["trend_delta_points"] == delta, label
        assert len(insights["trend_points"]) == 2, label
        assert [p["percentage"] for p in insights["trend_points"]] == percents, label
        assert all(
            p["submitted_at"].endswith("Z") or "+00:00" in p["submitted_at"]
            for p in insights["trend_points"]
        ), label
        # Trend points are in chronological order.
        assert insights["trend_points"][0]["submitted_at"] <= insights["trend_points"][1][
            "submitted_at"
        ]
        assert overall["average_percentage"] == round(
            sum(percents) / 2, 2
        )  # type: ignore[arg-type]


def test_trend_uses_only_last_five_scored_attempts(session_factory, student_a) -> None:
    env = make_learning_env(session_factory, student_a, programme=None)
    counts = [0, 3, 3, 3, 3, 3]  # first attempt 0%, last five are 100%.
    for attempt_index, correct_count in enumerate(counts):
        specs = [
            (f"Window Q{attempt_index}-{question}", "Cells") for question in range(3)
        ]
        _take_mcq(env, specs, wrong=set(range(3 - correct_count)))
    insights = env.insights()
    overall = insights["overall"]
    assert overall["completed_attempts"] == 6
    assert overall["average_percentage"] == 83.33
    assert overall["best_percentage"] == 100.0
    assert overall["latest_percentage"] == 100.0
    # The earliest attempt falls outside the five-point trend window.
    assert overall["trend_delta_points"] == 0.0
    assert overall["trend"] == "stable"
    assert len(insights["trend_points"]) == 5
    assert [p["percentage"] for p in insights["trend_points"]] == [100.0] * 5


def test_insights_exclude_missing_topic_metadata_and_note_it(
    env: LearningEnv,
) -> None:
    assessment = env.create_assessment(
        _mcq_batch(
            [("Metadata question one", "Cells"), ("Metadata question two", "Cells")]
        ),
        payload={"topics": ["Cells"]},
    )
    with env.factory() as db:
        question = db.get(AssessmentQuestion, assessment["questions"][0]["id"])
        assert question is not None
        question.topic = None
        db.commit()
    take = env.start(assessment["id"])
    env.submit(assessment["id"], take["id"], env.answers_for(assessment["id"]))

    insights = env.insights()
    assert insights["overall"]["total_answered"] == 2
    assert insights["overall"]["total_correct"] == 2
    topics = insights["topics"]
    assert len(topics) == 1
    assert topics[0]["topic"] == "Cells"
    assert topics[0]["graded"] == 1
    assert topics[0]["status"] == "developing"
    assert any(
        "1 answer had no topic metadata and were excluded from topic-level analysis."
        in note
        for note in insights["insufficient_data"]
    )
    assert any(
        "1 topic had fewer than 3 graded answers" in note
        for note in insights["insufficient_data"]
    )


# ---------------------------------------------------------------------------
# Streak routine recommendation and provider isolation
# ---------------------------------------------------------------------------


def test_continue_streak_recommendation_reflects_verified_days(
    session_factory: sessionmaker[Session], student_a: AuthenticatedUser
) -> None:
    env = make_learning_env(session_factory, student_a, programme=None)
    today = datetime.now(UTC).date()
    with env.factory() as db:
        service = GamificationService(db)
        for offset, key in ((1, "streak-yesterday"), (0, "streak-today")):
            day = today - timedelta(days=offset)
            service.record_activity(
                env.profile_id,
                activity_type="assessment_completed",
                occurred_at=datetime(
                    day.year, day.month, day.day, 12, 0, tzinfo=UTC
                ),
                reference_type="assessment_attempt",
                reference_id=None,
                idempotency_key=key,
            )
        db.commit()

    insights = env.insights()
    assert insights["overall"]["completed_attempts"] == 0
    kinds = [rec["kind"] for rec in insights["recommendations"]]
    assert kinds == ["try_assessment", "continue_routine"]
    streak_rec = insights["recommendations"][1]
    assert streak_rec["id"] == "continue-streak"
    assert streak_rec["title"] == "Keep your 2-day learning streak"
    assert "verified learning activity on 2 consecutive UTC days" in streak_rec["why"]
    assert streak_rec["evidence"] == [
        {"label": "Current streak", "value": "2 days"},
        {"label": "Best streak", "value": "2 days"},
    ]
    assert streak_rec["action_route"] == "/assessments"
    assert streak_rec["action_label"] == "Choose an assessment"
    assert streak_rec["priority"] == "medium"

    dashboard = env.dashboard()
    assert dashboard["summary"]["current_streak"] == 2
    assert dashboard["summary"]["best_streak"] == 2
    assert dashboard["summary"]["active_today"] is True
    # Recording verified activity is not the same as an assessment attempt.
    assert dashboard["summary"]["total_xp"] == 0
    assert dashboard["stats"]["assessments_completed"] == 0


def test_insights_are_isolated_per_student_and_never_call_ai(
    env: LearningEnv, session_factory: sessionmaker[Session], student_b: AuthenticatedUser
) -> None:
    env.seed_document(["Private algebra notes."], filename="private-notes.pdf")
    _take_mcq(
        env,
        [("Isolation Algebra one", "Algebra"), ("Isolation Algebra two", "Algebra")],
        wrong={0, 1},
    )
    _take_mcq(env, [("Isolation Algebra three", "Algebra")], wrong={0})
    calls_before = len(env.provider.structured_requests)
    mine = env.insights()
    assert any(rec["kind"] == "revisit_mistakes" for rec in mine["recommendations"])
    assert any(rec["kind"] == "review_material" for rec in mine["recommendations"])
    # Insights are pure server-side aggregation over persisted rows.
    assert len(env.provider.structured_requests) == calls_before

    other = make_learning_env(session_factory, student_b, programme=None)
    theirs = other.insights()
    assert theirs["overall"]["total_attempts"] == 0
    assert theirs["topics"] == []
    assert theirs["repeated_mistakes"] == []
    assert theirs["recommendations"] == [theirs["recommendations"][0]]
    assert theirs["recommendations"][0]["kind"] == "try_assessment"
    assert theirs["recommendations"][0]["evidence"] == []
    serialized = str(theirs)
    assert "Algebra" not in serialized
    assert "private-notes.pdf" not in serialized
    assert env.user.email not in serialized

    # Response payloads never include raw email/account identifiers.
    assert env.user.email not in str(mine)
    assert env.profile_id not in str(mine)


# ---------------------------------------------------------------------------
# Study plans
# ---------------------------------------------------------------------------


def test_week_bounds_uses_utc_monday_to_sunday() -> None:
    monday = datetime(2026, 12, 21, 0, 0, tzinfo=UTC)
    assert week_bounds(monday) == (date(2026, 12, 21), date(2026, 12, 27))
    sunday = datetime(2026, 12, 27, 23, 59, tzinfo=UTC)
    assert week_bounds(sunday) == (date(2026, 12, 21), date(2026, 12, 27))
    new_year_week = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    assert week_bounds(new_year_week) == (date(2025, 12, 29), date(2026, 1, 4))
    # A local Monday in UTC+05:30 that is still Sunday in UTC uses UTC week.
    local = timezone(timedelta(hours=5, minutes=30))
    local_monday = datetime(2026, 12, 21, 2, 0, tzinfo=local)
    assert week_bounds(local_monday) == (date(2026, 12, 14), date(2026, 12, 20))
    # Naive input is handled as UTC rather than crashing.
    assert week_bounds(datetime(2026, 12, 21, 1, 0)) == (
        date(2026, 12, 21),
        date(2026, 12, 27),
    )


def test_study_plan_empty_state_and_generation_from_real_signals(
    env: LearningEnv,
) -> None:
    now = datetime.now(UTC)
    expected_start = now.date() - timedelta(days=now.date().weekday())
    expected_end = expected_start + timedelta(days=6)

    empty = env.client.get("/api/v1/study-plan")
    assert empty.status_code == 200
    body = empty.json()
    assert body["plan"] is None
    assert body["week_start"] == expected_start.isoformat()
    assert body["week_end"] == expected_end.isoformat()
    assert body["can_generate"] is True
    assert "No study plan has been generated for this week yet" in body["note"]

    doc_id = env.seed_document(
        ["Algebra notes and worked examples."], filename="algebra-notes.pdf"
    )
    _add_interest(env, "Programming")
    _take_mcq(
        env,
        [
            ("Plan Algebra one", "Algebra"),
            ("Plan Algebra two", "Algebra"),
        ],
        wrong={0, 1},
    )
    _take_mcq(env, [("Plan Algebra three", "Algebra")], wrong={0})

    calls_before = len(env.provider.structured_requests)
    created = env.client.post("/api/v1/study-plan/generate")
    assert created.status_code == 200, created.text
    plan = created.json()
    # Plan generation is deterministic backend logic, not an AI call.
    assert len(env.provider.structured_requests) == calls_before
    assert plan["week_start"] == expected_start.isoformat()
    assert plan["week_end"] == expected_end.isoformat()
    assert plan["created_at"].endswith("Z") or "+00:00" in plan["created_at"]
    assert plan["updated_at"].endswith("Z") or "+00:00" in plan["updated_at"]
    assert plan["signals"] == {
        "completed_attempts": 2,
        "focus_topics": ["Algebra"],
        "repeated_mistake_topics": ["Algebra"],
        "ready_documents": 1,
        "interests": ["Programming"],
        "average_percentage": 0.0,
    }
    items = plan["items"]
    assert 2 <= len(items) <= 6
    assert [item["position"] for item in items] == list(range(len(items)))
    assert plan["completed_count"] == 0
    assert plan["total_count"] == len(items)
    assert plan["completion_percent"] == 0
    assert all(item["completed"] is False for item in items)
    assert all(item["completed_at"] is None for item in items)
    assert all(item["reason"] for item in items)
    assert all("guarantee" not in item["reason"].lower() for item in items)

    by_type: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_type.setdefault(item["activity_type"], []).append(item)

    assert len(by_type["assessment"]) == 1
    focus_item = by_type["assessment"][0]
    assert focus_item["title"] == "Revisit repeated mistakes in Algebra"
    assert focus_item["topic"] == "Algebra"
    assert focus_item["priority"] == "high"
    assert focus_item["target_type"] == "assessment_topic"
    assert focus_item["completion_rule"] == "assessment_completed_on_topic"
    assert focus_item["can_mark_complete"] is True
    assert "3 incorrect answers across 2 assessments" in focus_item["reason"]
    assert "0% accuracy" in focus_item["reason"]

    assert len(by_type["review"]) == 1
    review_item = by_type["review"][0]
    assert review_item["title"] == "Review uploaded material: algebra-notes.pdf"
    assert review_item["topic"] is None
    assert review_item["priority"] == "medium"
    assert review_item["target_type"] == "document"
    assert review_item["target_id"] == doc_id
    assert review_item["target_label"] == "algebra-notes.pdf"
    assert review_item["completion_rule"] == "none"
    assert review_item["can_mark_complete"] is False
    assert "1 ready uploaded document" in review_item["reason"]
    assert "not auto-marked complete" in review_item["reason"]

    assert len(by_type["resource"]) == 1
    resource_item = by_type["resource"][0]
    assert resource_item["title"] == "Explore a book or video on Programming"
    assert resource_item["topic"] is None
    assert resource_item["priority"] == "low"
    assert resource_item["target_type"] == "interest"
    assert resource_item["target_id"] is None
    assert resource_item["target_label"] is None
    assert resource_item["completion_rule"] == "none"
    assert resource_item["can_mark_complete"] is False
    assert "saved learning interests" in resource_item["reason"]

    # Regenerating in the same week returns the persisted plan, never duplicates.
    again = env.client.post("/api/v1/study-plan/generate")
    assert again.status_code == 200
    assert again.json()["id"] == plan["id"]
    assert [i["id"] for i in again.json()["items"]] == [i["id"] for i in items]

    fetched = env.client.get("/api/v1/study-plan").json()
    assert fetched["plan"] is not None
    assert fetched["plan"]["id"] == plan["id"]
    assert fetched["can_generate"] is False
    assert fetched["week_start"] == plan["week_start"]
    assert fetched["week_end"] == plan["week_end"]
    assert "real activity" in fetched["note"]
    assert "does not guarantee score improvement" in fetched["note"]
    assert fetched["plan"]["signals"] == plan["signals"]

    with env.factory() as db:
        assert db.scalar(select(func.count(StudyPlan.id))) == 1
        assert db.scalar(select(func.count(StudyPlanItem.id))) == len(items)


def test_study_plan_rejects_unverifiable_completion_and_foreign_items(
    env: LearningEnv, session_factory: sessionmaker[Session], student_b: AuthenticatedUser
) -> None:
    doc_id = env.seed_document(["Baseline review notes."], filename="review-notes.pdf")
    _add_interest(env, "Programming")
    plan = env.client.post("/api/v1/study-plan/generate").json()
    items = plan["items"]
    by_type = {item["activity_type"]: item for item in items}
    assert set(by_type) == {"assessment", "review", "resource"}
    baseline = by_type["assessment"]
    assert baseline["title"] == "Take a short baseline assessment"
    assert baseline["completion_rule"] == "assessment_completed_any"
    assert baseline["can_mark_complete"] is True
    assert baseline["target_type"] == "assessment"
    assert "No submitted assessment exists yet" in baseline["reason"]
    assert by_type["review"]["target_id"] == doc_id

    # Informational suggestions reject completion outright.
    for item in (by_type["review"], by_type["resource"]):
        response = env.client.post(f"/api/v1/study-plan/items/{item['id']}/complete")
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "plan_completion_not_supported"

    # A verifiable item still refuses completion without matching activity.
    response = env.client.post(
        f"/api/v1/study-plan/items/{baseline['id']}/complete"
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "verified_activity_required"

    # Another student cannot see or complete this plan's items.
    other = make_learning_env(session_factory, student_b, programme=None)
    assert other.client.get("/api/v1/study-plan").json()["plan"] is None
    foreign = other.client.post(
        f"/api/v1/study-plan/items/{baseline['id']}/complete"
    )
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "study_plan_item_not_found"
    missing = env.client.post("/api/v1/study-plan/items/does-not-exist/complete")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "study_plan_item_not_found"

    untouched = env.client.get("/api/v1/study-plan").json()["plan"]
    assert untouched["completed_count"] == 0
    assert all(not item["completed"] for item in untouched["items"])

    # Any post-plan submitted attempt verifies the baseline assessment task.
    _, result = _take_mcq(env, [("Baseline question one", "Cells")])
    completed = env.client.post(
        f"/api/v1/study-plan/items/{baseline['id']}/complete"
    )
    assert completed.status_code == 200, completed.text
    item_out = completed.json()
    assert item_out["completed"] is True
    assert item_out["completed_at"].endswith("Z") or "+00:00" in item_out[
        "completed_at"
    ]
    assert item_out["completion_reference_id"] == result["attempt_id"]
    assert item_out["can_mark_complete"] is True

    fetched = env.client.get("/api/v1/study-plan").json()["plan"]
    assert fetched["completed_count"] == 1
    assert fetched["total_count"] == len(items)
    assert fetched["completion_percent"] == 33
    completed_items = {item["id"]: item for item in fetched["items"]}
    assert completed_items[baseline["id"]]["completed"] is True
    assert completed_items[baseline["id"]]["completion_reference_id"] == result[
        "attempt_id"
    ]
    assert completed_items[by_type["review"]["id"]]["completed"] is False
    assert completed_items[by_type["resource"]["id"]]["completed"] is False

    # Re-posting completion is idempotent for the verified item.
    repeat = env.client.post(
        f"/api/v1/study-plan/items/{baseline['id']}/complete"
    )
    assert repeat.status_code == 200
    assert repeat.json()["completion_reference_id"] == result["attempt_id"]
    assert repeat.json()["completed_at"] == item_out["completed_at"]


def test_study_plan_topic_task_requires_post_plan_matching_topic_answer(
    env: LearningEnv,
) -> None:
    _take_mcq(
        env,
        [("Topic plan Algebra one", "Algebra"), ("Topic plan Algebra two", "Algebra")],
        wrong={0, 1},
    )
    _take_mcq(env, [("Topic plan Algebra three", "Algebra")], wrong={0})
    plan = env.client.post("/api/v1/study-plan/generate").json()
    items = plan["items"]
    assert len(items) == 1  # focused topic task only, no baseline/doc/interest
    item = items[0]
    assert item["topic"] == "Algebra"
    assert item["completion_rule"] == "assessment_completed_on_topic"
    assert item["completed"] is False  # pre-plan attempts never count
    assert item["completion_reference_id"] is None

    # Existing attempts from before the plan cannot verify the task.
    before_completion = env.client.post(
        f"/api/v1/study-plan/items/{item['id']}/complete"
    )
    assert before_completion.status_code == 409
    assert before_completion.json()["error"]["code"] == "verified_activity_required"

    # A post-plan attempt on a different topic does not complete it either.
    _, unrelated = _take_mcq(env, [("Unrelated Cells question", "Cells")])
    still = env.client.get("/api/v1/study-plan").json()["plan"]
    assert still["items"][0]["completed"] is False
    still_completion = env.client.post(
        f"/api/v1/study-plan/items/{item['id']}/complete"
    )
    assert still_completion.status_code == 409
    assert still_completion.json()["error"]["code"] == "verified_activity_required"
    assert still["completed_count"] == 0

    # A matching-topic attempt that was completely unanswered is not verified.
    _, omitted = _take_mcq(
        env,
        [("Algebra omitted question", "Algebra")],
        omit={0},
    )
    assert omitted["unanswered_count"] == 1
    after_omit = env.client.get("/api/v1/study-plan").json()["plan"]
    assert after_omit["items"][0]["completed"] is False
    omitted_completion = env.client.post(
        f"/api/v1/study-plan/items/{item['id']}/complete"
    )
    assert omitted_completion.status_code == 409
    assert omitted_completion.json()["error"]["code"] == "verified_activity_required"

    # A matching-topic graded answer after the plan verifies the task.
    _, matching = _take_mcq(
        env,
        [("Algebra answered question", "Algebra")],
        wrong={0},
    )
    assert matching["incorrect_count"] == 1
    fetched = env.client.get("/api/v1/study-plan").json()["plan"]
    verified = fetched["items"][0]
    assert verified["completed"] is True
    assert verified["completion_reference_id"] == matching["attempt_id"]
    assert verified["completed_at"] is not None
    assert fetched["completed_count"] == 1
    assert fetched["total_count"] == 1
    assert fetched["completion_percent"] == 100

    direct = env.client.post(f"/api/v1/study-plan/items/{item['id']}/complete")
    assert direct.status_code == 200
    assert direct.json()["completed"] is True
    assert direct.json()["completion_reference_id"] == matching["attempt_id"]


def test_study_plan_isolation_between_students(
    env: LearningEnv, session_factory: sessionmaker[Session], student_b: AuthenticatedUser
) -> None:
    _take_mcq(
        env,
        [("Isolated Plan one", "Algebra"), ("Isolated Plan two", "Algebra")],
        wrong={0, 1},
    )
    _take_mcq(env, [("Isolated Plan three", "Algebra")], wrong={0})
    mine = env.client.post("/api/v1/study-plan/generate").json()
    assert mine["signals"]["repeated_mistake_topics"] == ["Algebra"]

    other = make_learning_env(session_factory, student_b, programme=None)
    assert other.client.get("/api/v1/study-plan").json()["plan"] is None
    foreign_complete = other.client.post(
        f"/api/v1/study-plan/items/{mine['items'][0]['id']}/complete"
    )
    assert foreign_complete.status_code == 404
    theirs = other.client.post("/api/v1/study-plan/generate")
    assert theirs.status_code == 200
    other_plan = theirs.json()
    assert other_plan["id"] != mine["id"]
    assert other_plan["signals"] == {
        "completed_attempts": 0,
        "focus_topics": [],
        "repeated_mistake_topics": [],
        "ready_documents": 0,
        "interests": [],
        "average_percentage": None,
    }
    assert [item["title"] for item in other_plan["items"]] == [
        "Take a short baseline assessment"
    ]
    assert "Algebra" not in str(other_plan)
    assert "no submitted assessment" in other_plan["items"][0]["reason"].lower()


# ---------------------------------------------------------------------------
# Extended dashboard integration
# ---------------------------------------------------------------------------


def test_dashboard_extends_existing_payload_with_gamification_and_insights(
    env: LearningEnv,
) -> None:
    fresh = env.client.get("/api/v1/dashboard")
    assert fresh.status_code == 200
    body = fresh.json()
    assert set(body) == {"profile", "metrics", "gamification", "insights"}
    assert body["profile"]["email"] == env.user.email
    assert body["metrics"]["interests_count"] == 0
    assert body["gamification"] == env.dashboard()["summary"]
    fresh_insights = env.insights()
    assert body["insights"]["overall"] == fresh_insights["overall"]
    assert body["insights"]["strongest_topics"] == []
    assert body["insights"]["topics_to_revisit"] == []
    assert body["insights"]["repeated_mistakes_count"] == 0
    assert body["insights"]["suggested_next_activity"] == fresh_insights[
        "recommendations"
    ][0]
    assert body["insights"]["recent_attempts"] == []
    assert body["insights"]["insufficient_data"] == fresh_insights[
        "insufficient_data"
    ]

    # A real attempt gives actual strengths and recent activity.
    assessment, result = _take_mcq(
        env,
        [
            ("Dashboard Cells one", "Cells"),
            ("Dashboard Cells two", "Cells"),
            ("Dashboard Cells three", "Cells"),
        ],
    )
    # Add an in-progress attempt so recent activity includes mixed statuses.
    pending_assessment = env.create_assessment(
        _mcq_batch([("Dashboard pending one", "Algebra")]),
        payload={"topics": ["Algebra"]},
    )
    pending = env.start(pending_assessment["id"])

    body = env.client.get("/api/v1/dashboard").json()
    insights = env.insights()
    assert body["gamification"] == env.dashboard()["summary"]
    assert body["gamification"]["total_xp"] == 55
    assert body["gamification"]["current_streak"] == 1
    assert body["insights"]["overall"] == insights["overall"]
    assert body["insights"]["overall"]["completed_attempts"] == 1
    assert body["insights"]["overall"]["in_progress_attempts"] == 1
    assert [row["topic"] for row in body["insights"]["strongest_topics"]] == ["Cells"]
    assert body["insights"]["strongest_topics"][0]["status"] == "strength"
    assert body["insights"]["topics_to_revisit"] == []
    assert body["insights"]["repeated_mistakes_count"] == 0
    assert body["insights"]["suggested_next_activity"] == insights["recommendations"][0]
    assert body["insights"]["insufficient_data"] == insights["insufficient_data"]

    recent = body["insights"]["recent_attempts"]
    assert len(recent) == 2
    assert recent[0]["attempt_id"] == pending["id"]
    assert recent[0]["status"] == "in_progress"
    assert recent[0]["percentage"] is None
    assert recent[0]["assessment_title"] == pending_assessment["title"]
    assert recent[1]["attempt_id"] == result["attempt_id"]
    assert recent[1]["status"] == "submitted"
    assert recent[1]["percentage"] == 100.0
    assert recent[1]["assessment_id"] == assessment["id"]
    assert recent[1]["submitted_at"].endswith("Z") or "+00:00" in recent[1][
        "submitted_at"
    ]
