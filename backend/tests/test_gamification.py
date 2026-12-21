"""Phase 5 gamification tests: rules, XP ledger, levels, streaks, badges.

AI is faked in-process via ``ScriptedAIProvider``; no network or real
Supabase/PostgreSQL is used.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import AuthenticatedUser
from app.models.assessment import AssessmentAttempt
from app.models.gamification import (
    AchievementDefinition,
    LearningActivity,
    StudentAchievement,
    StudyPlan,
    XpTransaction,
)
from app.models.profile import Profile
from app.services.gamification.rules import (
    ACHIEVEMENT_RULES,
    LEVEL_THRESHOLDS,
    LEVEL_TITLES,
    XP_ASSESSMENT_COMPLETED,
    XP_PER_CORRECT_ANSWER,
    XP_PERFECT_SCORE_BONUS,
    XP_RULES,
    level_info,
)
from app.services.gamification.service import (
    GamificationService,
    compute_streaks,
)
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


@pytest.fixture()
def other_env(
    session_factory: sessionmaker[Session], student_b: AuthenticatedUser
) -> LearningEnv:
    return make_learning_env(session_factory, student_b)


# ---------------------------------------------------------------------------
# Pure rules: XP, levels and streak computation
# ---------------------------------------------------------------------------


def test_central_xp_rules_and_level_thresholds_are_exact() -> None:
    assert XP_ASSESSMENT_COMPLETED == 20
    assert XP_PER_CORRECT_ANSWER == 5
    assert XP_PERFECT_SCORE_BONUS == 20
    assert [(rule[0], rule[2]) for rule in XP_RULES] == [
        ("assessment_completed", 20),
        ("correct_answer", 5),
        ("perfect_score", 20),
    ]
    assert all(rule[1] for rule in XP_RULES)

    assert LEVEL_THRESHOLDS == (
        0,
        100,
        250,
        450,
        700,
        1000,
        1400,
        1900,
        2500,
        3200,
        4000,
        5000,
    )
    assert len(LEVEL_TITLES) == len(LEVEL_THRESHOLDS)
    assert all(
        later > earlier
        for earlier, later in zip(LEVEL_THRESHOLDS, LEVEL_THRESHOLDS[1:])
    )

    start = level_info(0)
    assert (start.level, start.title, start.total_xp) == (1, "Curious Starter", 0)
    assert start.next_level_xp == 100
    assert start.xp_to_next_level == 100
    assert start.current_level_xp == 0
    assert start.progress_percent == 0
    assert start.is_max_level is False

    almost = level_info(99)
    assert almost.level == 1
    assert almost.current_level_xp == 99
    assert almost.xp_to_next_level == 1
    assert almost.progress_percent == 99

    second = level_info(100)
    assert (second.level, second.title) == (2, "Focused Learner")
    assert second.current_level_xp == 0
    assert second.next_level_xp == 250
    assert second.xp_to_next_level == 150
    assert second.progress_percent == 0

    third = level_info(250)
    assert (third.level, third.title) == (3, "Consistent Explorer")
    assert third.next_level_xp == 450
    assert third.progress_percent == 0

    mid = level_info(350)
    assert mid.level == 3
    assert mid.current_level_xp == 100
    assert mid.xp_to_next_level == 100
    assert mid.progress_percent == 50

    maxed = level_info(5000)
    assert (maxed.level, maxed.title) == (12, "BrainBridge Master")
    assert maxed.next_level_xp is None
    assert maxed.xp_to_next_level is None
    assert maxed.progress_percent == 100
    assert maxed.is_max_level is True

    beyond = level_info(999_999)
    assert beyond.level == 12
    assert beyond.is_max_level is True
    assert beyond.total_xp == 999_999

    negative = level_info(-50)
    assert negative.level == 1
    assert negative.total_xp == 0
    assert negative.progress_percent == 0


def test_compute_streaks_handles_today_yesterday_gaps_and_missed_days() -> None:
    today = date(2026, 12, 21)

    empty = compute_streaks(set(), today)
    assert (empty.current_streak, empty.best_streak) == (0, 0)
    assert empty.last_activity_date is None
    assert empty.active_today is False
    assert empty.total_active_days == 0

    one = compute_streaks({today}, today)
    assert (one.current_streak, one.best_streak, one.last_activity_date) == (
        1,
        1,
        today,
    )
    assert one.active_today is True

    yesterday = compute_streaks({today - timedelta(days=1)}, today)
    assert yesterday.current_streak == 1
    assert yesterday.best_streak == 1
    assert yesterday.active_today is False
    assert yesterday.last_activity_date == today - timedelta(days=1)

    # Latest activity yesterday keeps a two-day run alive through today.
    alive = compute_streaks(
        {today - timedelta(days=1), today - timedelta(days=2)}, today
    )
    assert alive.current_streak == 2
    assert alive.best_streak == 2
    assert alive.active_today is False

    # Two full missed days reset current streak but best remains.
    missed = compute_streaks(
        {today - timedelta(days=2), today - timedelta(days=3), today - timedelta(days=4)},
        today,
    )
    assert missed.current_streak == 0
    assert missed.best_streak == 3
    assert missed.active_today is False
    assert missed.last_activity_date == today - timedelta(days=2)
    assert missed.total_active_days == 3

    # A gap breaks the current run; an older run remains the best.
    gapped = compute_streaks(
        {
            today,
            today - timedelta(days=1),
            today - timedelta(days=5),
            today - timedelta(days=6),
            today - timedelta(days=7),
            today - timedelta(days=8),
        },
        today,
    )
    assert gapped.current_streak == 2
    assert gapped.best_streak == 4
    assert gapped.total_active_days == 6
    assert gapped.active_today is True

    # Non-consecutive single days separated by gaps.
    scattered = compute_streaks(
        {today - timedelta(days=10), today - timedelta(days=4), today}, today
    )
    assert scattered.current_streak == 1
    assert scattered.best_streak == 1
    assert scattered.total_active_days == 3


def test_activity_dates_are_utc_and_same_day_counts_once(
    session_factory: sessionmaker[Session],
) -> None:
    fixed_now = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    with session_factory() as db:
        profile = seed_profile(db, "user-streak", email="streak@example.edu")
        service = GamificationService(db, clock=lambda: fixed_now)

        local = timezone(timedelta(hours=5, minutes=30))
        # 21 Dec 02:00 in UTC+05:30 is still 20 Dec 20:30 UTC.
        first = service.record_activity(
            profile.id,
            activity_type="assessment_completed",
            occurred_at=datetime(2026, 12, 21, 2, 0, tzinfo=local),
            reference_type="assessment_attempt",
            reference_id=None,
            idempotency_key="activity-a",
        )
        assert first.activity_date == date(2026, 12, 20)

        # Same idempotency key returns the first row, never a duplicate.
        retry = service.record_activity(
            profile.id,
            activity_type="assessment_completed",
            occurred_at=datetime(2026, 12, 20, 9, 0, tzinfo=UTC),
            reference_type="assessment_attempt",
            reference_id=None,
            idempotency_key="activity-a",
        )
        assert retry.id == first.id
        assert retry.activity_date == date(2026, 12, 20)

        # A second activity on the same UTC day counts once for streaks.
        same_day = service.record_activity(
            profile.id,
            activity_type="assessment_completed",
            occurred_at=datetime(2026, 12, 20, 23, 30, tzinfo=UTC),
            reference_type="assessment_attempt",
            reference_id=None,
            idempotency_key="activity-b",
        )
        assert same_day.activity_date == date(2026, 12, 20)
        db.commit()

        dates = service.activity_dates(profile.id)
        assert dates == {date(2026, 12, 20)}
        streak = service.streaks(profile.id, fixed_now)
        assert streak.total_active_days == 1
        assert streak.current_streak == 1  # yesterday is still alive
        assert streak.best_streak == 1
        assert streak.active_today is False
        assert service.total_xp(profile.id) == 0

        rows = db.scalars(select(LearningActivity)).all()
        assert len(rows) == 2


# ---------------------------------------------------------------------------
# Empty states and first reward / dashboard
# ---------------------------------------------------------------------------


def test_empty_gamification_dashboard_is_honest(env: LearningEnv) -> None:
    body = env.dashboard()
    summary = body["summary"]
    assert summary["total_xp"] == 0
    assert summary["level"] == {
        "level": 1,
        "title": "Curious Starter",
        "total_xp": 0,
        "current_level_xp": 0,
        "next_level_xp": 100,
        "xp_to_next_level": 100,
        "progress_percent": 0,
        "is_max_level": False,
    }
    assert summary["current_streak"] == 0
    assert summary["best_streak"] == 0
    assert summary["last_activity_date"] is None
    assert summary["active_today"] is False
    assert summary["badges_earned"] == 0
    assert summary["badges_total"] == 8

    achievements = body["achievements"]
    assert len(achievements) == 8
    ids = [badge["id"] for badge in achievements]
    assert ids == [
        "first_assessment",
        "first_perfect_score",
        "five_assessments",
        "ten_assessments",
        "three_day_streak",
        "seven_day_streak",
        "consistent_learner",
        "topic_mastery",
    ]
    names = {badge["name"] for badge in achievements}
    assert {
        "First Assessment",
        "First Perfect Score",
        "Five Assessments Completed",
        "Ten Assessments Completed",
        "Three-Day Learning Streak",
        "Seven-Day Learning Streak",
        "Consistent Learner",
        "Topic Mastery",
    } <= names
    for badge in achievements:
        assert badge["earned"] is False
        assert badge["unlocked_at"] is None
        assert badge["progress_current"] == 0
        assert badge["progress_percent"] == 0
        assert badge["progress_target"] >= 1
        assert badge["icon"]
        assert badge["description"]

    assert body["xp_rules"] == [
        {
            "event_type": "assessment_completed",
            "label": "Complete and submit an assessment",
            "amount": 20,
        },
        {
            "event_type": "correct_answer",
            "label": "Each correctly answered question",
            "amount": 5,
        },
        {
            "event_type": "perfect_score",
            "label": "Score 100% on an assessment",
            "amount": 20,
        },
    ]
    assert body["recent_xp"] == []
    assert body["recent_activities"] == []
    assert body["stats"] == {
        "assessments_completed": 0,
        "total_answered": 0,
        "total_correct": 0,
        "accuracy": None,
    }
    assert body["streak_note"].startswith("No verified learning activity")
    assert body["generated_at"].endswith("Z") or "+00:00" in body["generated_at"]

    # Catalogue is persisted once, not duplicated.
    with env.factory() as db:
        assert db.scalar(select(func.count(AchievementDefinition.id))) == 8
    assert env.dashboard()["achievements"][0]["earned"] is False

    assert env.client.get("/api/v1/gamification/summary").json() == summary
    xp = env.client.get("/api/v1/gamification/xp").json()
    assert xp == {"items": [], "total": 0, "limit": 20, "offset": 0}
    activity = env.client.get("/api/v1/gamification/activity").json()
    assert activity == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_first_perfect_attempt_awards_xp_activity_badges_and_progress(
    env: LearningEnv,
) -> None:
    assessment, result = env.take_and_submit(
        batch(mcq_item("Cells question one"), mcq_item("Cells question two")),
        payload={"topics": ["Cells"]},
    )

    reward = result["gamification"]
    assert reward["xp_awarded"] == 50  # 20 completion + 2*5 + 20 perfect
    assert reward["total_xp"] == 50
    assert reward["previous_level"] == 1
    assert reward["level"] == 1
    assert reward["level_title"] == "Curious Starter"
    assert reward["leveled_up"] is False
    assert {badge["id"] for badge in reward["new_achievements"]} == {
        "first_assessment",
        "first_perfect_score",
    }

    dashboard = env.dashboard()
    summary = dashboard["summary"]
    assert summary["total_xp"] == 50
    assert summary["level"]["level"] == 1
    assert summary["level"]["current_level_xp"] == 50
    assert summary["level"]["xp_to_next_level"] == 50
    assert summary["level"]["progress_percent"] == 50
    assert summary["badges_earned"] == 2
    assert summary["current_streak"] == 1
    assert summary["best_streak"] == 1
    assert summary["active_today"] is True
    assert summary["last_activity_date"] == datetime.now(UTC).date().isoformat()

    badges = {badge["id"]: badge for badge in dashboard["achievements"]}
    assert badges["first_assessment"]["earned"] is True
    assert badges["first_assessment"]["progress_percent"] == 100
    assert badges["first_assessment"]["unlocked_at"] is not None
    assert badges["first_perfect_score"]["earned"] is True
    assert badges["five_assessments"]["earned"] is False
    assert badges["five_assessments"]["progress_current"] == 1
    assert badges["five_assessments"]["progress_target"] == 5
    assert badges["five_assessments"]["progress_percent"] == 20
    assert badges["topic_mastery"]["earned"] is False

    # Ledger is auditable, append-only and tied to the attempt.
    recent_xp = dashboard["recent_xp"]
    assert len(recent_xp) == 3
    assert {(row["event_type"], row["amount"]) for row in recent_xp} == {
        ("assessment_completed", 20),
        ("correct_answer", 10),
        ("perfect_score", 20),
    }
    assert all(row["source_type"] == "assessment_attempt" for row in recent_xp)
    assert all(row["source_id"] == result["attempt_id"] for row in recent_xp)
    assert all(row["description"] for row in recent_xp)

    assert len(dashboard["recent_activities"]) == 1
    activity = dashboard["recent_activities"][0]
    assert activity["activity_type"] == "assessment_completed"
    assert activity["reference_type"] == "assessment_attempt"
    assert activity["reference_id"] == result["attempt_id"]
    assert assessment["title"] in activity["description"]
    assert activity["occurred_at"].endswith("Z") or "+00:00" in activity["occurred_at"]

    assert dashboard["stats"] == {
        "assessments_completed": 1,
        "total_answered": 2,
        "total_correct": 2,
        "accuracy": 1.0,
    }
    assert "1" in dashboard["streak_note"] or "verified" in dashboard["streak_note"]

    # Ledger endpoint pagination and validation.
    page = env.client.get("/api/v1/gamification/xp", params={"limit": 2, "offset": 1})
    assert page.status_code == 200
    body = page.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["limit"] == 2 and body["offset"] == 1
    assert env.client.get("/api/v1/gamification/xp", params={"limit": 0}).status_code == 422
    assert env.client.get("/api/v1/gamification/xp", params={"limit": 101}).status_code == 422
    assert env.client.get("/api/v1/gamification/xp", params={"offset": -1}).status_code == 422

    activity_page = env.client.get(
        "/api/v1/gamification/activity", params={"limit": 10, "offset": 0}
    ).json()
    assert activity_page["total"] == 1
    assert len(activity_page["items"]) == 1
    assert activity_page["items"][0]["id"] == activity["id"]
    assert env.client.get("/api/v1/gamification/activity", params={"limit": 0}).status_code == 422

    # Database ledger keys are unique per attempt and event.
    with env.factory() as db:
        rows = db.scalars(select(XpTransaction)).all()
        keys = {row.idempotency_key for row in rows}
        assert keys == {
            f"assessment_attempt:{result['attempt_id']}:completion",
            f"assessment_attempt:{result['attempt_id']}:correct_answers",
            f"assessment_attempt:{result['attempt_id']}:perfect",
        }
        assert db.scalar(select(func.count(LearningActivity.id))) == 1
        assert db.scalar(select(func.count(StudentAchievement.id))) == 2


def test_level_up_event_and_five_assessment_badge(env: LearningEnv) -> None:
    last_result: dict[str, Any] | None = None
    for index in range(1, 6):
        _, result = env.take_and_submit(
            batch(
                mcq_item(f"Level question {index}a"),
                mcq_item(f"Level question {index}b"),
                mcq_item(f"Level question {index}c"),
            ),
            payload={"topics": ["Cells"]},
        )
        last_result = result
        if index == 4:
            assert result["gamification"]["xp_awarded"] == 55
            assert result["gamification"]["total_xp"] == 220
            assert result["gamification"]["level"] == 2
            assert result["gamification"]["leveled_up"] is False
            four_dash = env.dashboard()["achievements"]
            five = {b["id"]: b for b in four_dash}["five_assessments"]
            assert five["earned"] is False
            assert five["progress_current"] == 4
            assert five["progress_percent"] == 80
            assert "five_assessments" not in {
                b["id"] for b in result["gamification"]["new_achievements"]
            }

    assert last_result is not None
    reward = last_result["gamification"]
    assert reward["xp_awarded"] == 55
    assert reward["total_xp"] == 275
    assert reward["previous_level"] == 2
    assert reward["level"] == 3
    assert reward["level_title"] == "Consistent Explorer"
    assert reward["leveled_up"] is True
    new_ids = {b["id"] for b in reward["new_achievements"]}
    assert new_ids == {"five_assessments"}  # earlier badges issued once only

    dashboard = env.dashboard()
    summary = dashboard["summary"]
    assert summary["total_xp"] == 275
    assert summary["level"]["level"] == 3
    assert summary["level"]["current_level_xp"] == 25
    assert summary["level"]["next_level_xp"] == 450
    assert summary["level"]["xp_to_next_level"] == 175
    assert summary["level"]["progress_percent"] == 12
    assert summary["badges_earned"] == 4

    badges = {b["id"]: b for b in dashboard["achievements"]}
    for earned_id in [
        "first_assessment",
        "first_perfect_score",
        "five_assessments",
        "topic_mastery",
    ]:
        assert badges[earned_id]["earned"] is True
        assert badges[earned_id]["unlocked_at"] is not None
    assert badges["ten_assessments"]["earned"] is False
    assert badges["ten_assessments"]["progress_current"] == 5
    assert badges["ten_assessments"]["progress_target"] == 10
    assert badges["ten_assessments"]["progress_percent"] == 50
    assert badges["topic_mastery"]["progress_current"] == 1
    assert badges["topic_mastery"]["progress_target"] == 1

    with env.factory() as db:
        assert db.scalar(select(func.count(StudentAchievement.id))) == 4
        assert db.scalar(select(func.count(AssessmentAttempt.id))) == 5
        assert db.scalar(select(func.count(XpTransaction.id))) == 15
        assert db.scalar(select(func.count(LearningActivity.id))) == 5
        assert db.scalar(select(func.count(StudyPlan.id))) == 0


def test_ten_assessments_badge_and_accuracy_scope(env: LearningEnv) -> None:
    for index in range(1, 11):
        _, result = env.take_and_submit(
            batch(mcq_item(f"Ten question {index}")),
            payload={"topics": ["Cells"]},
        )
        if index == 9:
            assert "ten_assessments" not in {
                b["id"] for b in result["gamification"]["new_achievements"]
            }
    assert "ten_assessments" in {
        b["id"] for b in result["gamification"]["new_achievements"]
    }
    assert "first_assessment" not in {
        b["id"] for b in result["gamification"]["new_achievements"]
    }
    dashboard = env.dashboard()
    assert dashboard["summary"]["total_xp"] == 450
    assert dashboard["summary"]["level"]["level"] == 4
    assert dashboard["summary"]["level"]["title"] == "Skilled Thinker"
    assert dashboard["summary"]["level"]["progress_percent"] == 0
    assert dashboard["summary"]["badges_earned"] == 5
    # Ten activities on the same UTC day still count as one streak day.
    assert dashboard["summary"]["current_streak"] == 1
    assert dashboard["summary"]["best_streak"] == 1
    assert dashboard["stats"]["assessments_completed"] == 10
    assert dashboard["stats"]["total_answered"] == 10
    assert dashboard["stats"]["accuracy"] == 1.0
    with env.factory() as db:
        assert db.scalar(select(func.count(StudentAchievement.id))) == 5
        assert db.scalar(select(func.count(XpTransaction.id))) == 30
        assert db.scalar(select(func.count(LearningActivity.id))) == 10


# ---------------------------------------------------------------------------
# Topic mastery and achievement idempotency
# ---------------------------------------------------------------------------


def test_topic_mastery_requires_enough_graded_answers_and_80_percent(
    env: LearningEnv,
) -> None:
    # Two graded, both correct: below the three-answer minimum.
    _, first = env.take_and_submit(
        batch(
            mcq_item("Mastery one", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Mastery two", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        payload={"topics": ["Cells"]},
    )
    assert "topic_mastery" not in {
        b["id"] for b in first["gamification"]["new_achievements"]
    }
    # Four graded, three correct = 75% (<80): still locked.
    _, second = env.take_and_submit(
        batch(
            mcq_item("Mastery three", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Mastery four", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        payload={"topics": ["Cells"]},
        answer_overrides={1: "B"},
    )
    assert "topic_mastery" not in {
        b["id"] for b in second["gamification"]["new_achievements"]
    }
    badges = {b["id"]: b for b in env.dashboard()["achievements"]}
    assert badges["topic_mastery"]["earned"] is False
    # Five graded, four correct = 80%; one unanswered does not count as graded.
    _, third = env.take_and_submit(
        batch(
            mcq_item("Mastery five", options=["A", "B", "C", "D"], correct_answer="A"),
            mcq_item("Mastery six", options=["A", "B", "C", "D"], correct_answer="A"),
        ),
        payload={"topics": ["Cells"]},
        omit_positions={1},
    )
    assert third["unanswered_count"] == 1
    assert "topic_mastery" in {
        b["id"] for b in third["gamification"]["new_achievements"]
    }
    badges = {b["id"]: b for b in env.dashboard()["achievements"]}
    assert badges["topic_mastery"]["earned"] is True
    unlocked_at = badges["topic_mastery"]["unlocked_at"]
    assert unlocked_at is not None
    assert badges["topic_mastery"]["progress_current"] == 1

    # A later attempt never re-unlocks or moves the timestamp/count.
    _, fourth = env.take_and_submit(
        batch(mcq_item("Mastery seven")),
        payload={"topics": ["Cells"]},
    )
    assert "topic_mastery" not in {
        b["id"] for b in fourth["gamification"]["new_achievements"]
    }
    badges_after = {b["id"]: b for b in env.dashboard()["achievements"]}
    assert badges_after["topic_mastery"]["unlocked_at"] == unlocked_at
    with env.factory() as db:
        rows = db.scalars(
            select(StudentAchievement).where(
                StudentAchievement.achievement_id == "topic_mastery"
            )
        ).all()
        assert len(rows) == 1


def test_streak_and_consistent_learner_badges_unlock_at_boundaries(
    session_factory: sessionmaker[Session],
) -> None:
    today = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
    with session_factory() as db:
        profile = seed_profile(db, "badge-user", email="badges@example.edu")
        service = GamificationService(db, clock=lambda: today)

        def add_day(day: date, suffix: str) -> None:
            service.record_activity(
                profile.id,
                activity_type="assessment_completed",
                occurred_at=datetime(day.year, day.month, day.day, 9, 0, tzinfo=UTC),
                reference_type="assessment_attempt",
                reference_id=None,
                idempotency_key=f"streak-{suffix}",
            )

        def earned() -> dict[str, date]:
            return {
                row.achievement_id: row
                for row in db.scalars(
                    select(StudentAchievement).where(
                        StudentAchievement.profile_id == profile.id
                    )
                ).all()
            }

        # Two consecutive days is not yet a three-day streak.
        add_day(date(2026, 12, 15), "1")
        add_day(date(2026, 12, 16), "2")
        db.commit()
        service.evaluate_achievements(profile.id, now=datetime(2026, 12, 16, 12, tzinfo=UTC))
        db.commit()
        assert "three_day_streak" not in earned()
        assert "seven_day_streak" not in earned()
        assert "consistent_learner" not in earned()

        # Third consecutive day unlocks exactly the three-day badge.
        add_day(date(2026, 12, 17), "3")
        db.commit()
        service.evaluate_achievements(profile.id, now=datetime(2026, 12, 17, 12, tzinfo=UTC))
        db.commit()
        current = earned()
        assert "three_day_streak" in current
        assert current["three_day_streak"].unlocked_at.replace(tzinfo=UTC) == datetime(
            2026, 12, 17, 12, tzinfo=UTC
        )
        assert "seven_day_streak" not in current

        # Additional same-day activity rows do not inflate the day count.
        service.record_activity(
            profile.id,
            activity_type="assessment_completed",
            occurred_at=datetime(2026, 12, 17, 18, 0, tzinfo=UTC),
            reference_type="assessment_attempt",
            reference_id=None,
            idempotency_key="streak-extra-same-day",
        )
        db.commit()
        assert len(service.activity_dates(profile.id)) == 3
        assert service.streaks(profile.id, datetime(2026, 12, 17, 20, tzinfo=UTC)).best_streak == 3

        # Complete the seven-day run.
        for offset in range(4, 8):
            add_day(date(2026, 12, 14 + offset), str(offset))
        db.commit()
        service.evaluate_achievements(profile.id, now=datetime(2026, 12, 21, 12, tzinfo=UTC))
        db.commit()
        current = earned()
        assert "seven_day_streak" in current
        assert "three_day_streak" in current
        assert "consistent_learner" not in current  # only 7 distinct days
        # Existing unlock timestamp is preserved across re-evaluation.
        assert current["three_day_streak"].unlocked_at.replace(tzinfo=UTC) == datetime(
            2026, 12, 17, 12, tzinfo=UTC
        )
        assert current["seven_day_streak"].unlocked_at.replace(tzinfo=UTC) == datetime(
            2026, 12, 21, 12, tzinfo=UTC
        )
        assert len(current) == 2

        # Three more non-consecutive days reaches ten active days.
        for day in (date(2026, 12, 23), date(2026, 12, 25), date(2026, 12, 27)):
            add_day(day, day.isoformat())
        db.commit()
        service.evaluate_achievements(profile.id, now=datetime(2026, 12, 27, 12, tzinfo=UTC))
        db.commit()
        current = earned()
        assert set(current) == {
            "three_day_streak",
            "seven_day_streak",
            "consistent_learner",
        }
        assert current["consistent_learner"].unlocked_at.replace(tzinfo=UTC) == datetime(
            2026, 12, 27, 12, tzinfo=UTC
        )

        # Re-evaluating repeatedly never duplicates a badge.
        service.evaluate_achievements(profile.id, now=datetime(2026, 12, 28, 12, tzinfo=UTC))
        service.sync_achievement_definitions(commit=False)
        db.commit()
        assert db.scalar(
            select(func.count(StudentAchievement.id)).where(
                StudentAchievement.profile_id == profile.id
            )
        ) == 3
        assert len(earned()) == 3

        # Building the dashboard at a later date reports the streak reset
        # honestly only when a full UTC day was missed.
        dashboard = service.build_dashboard(
            profile, now=datetime(2026, 12, 29, 12, tzinfo=UTC)
        )
        assert dashboard.summary.current_streak == 0
        assert dashboard.summary.best_streak == 7
        assert dashboard.summary.active_today is False
        assert "reset after at least one full missed UTC day" in dashboard.streak_note
        badges = {b.id: b for b in dashboard.achievements}
        assert badges["three_day_streak"].earned is True
        assert badges["seven_day_streak"].earned is True
        assert badges["consistent_learner"].earned is True
        assert badges["ten_assessments"].earned is False

        alive_dashboard = service.build_dashboard(
            profile, now=datetime(2026, 12, 28, 12, tzinfo=UTC)
        )
        # Latest activity 27 Dec is yesterday relative to 28 Dec: alive.
        assert alive_dashboard.summary.current_streak == 1
        assert alive_dashboard.summary.active_today is False


def test_xp_award_and_achievement_unlock_are_idempotent_with_positive_amounts(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        profile = seed_profile(db, "xp-user", email="xp@example.edu")
        other = seed_profile(db, "xp-other", email="xp2@example.edu")
        service = GamificationService(db)

        first = service.award_xp(
            profile.id,
            amount=10,
            event_type="bonus",
            source_type="test",
            source_id=None,
            idempotency_key="unique-key",
            description="Test award",
        )
        retry = service.award_xp(
            profile.id,
            amount=99,
            event_type="bonus",
            source_type="test",
            source_id=None,
            idempotency_key="unique-key",
            description="Different description",
        )
        db.commit()
        assert retry.id == first.id
        assert retry.amount == 10
        assert service.total_xp(profile.id) == 10

        second = service.award_xp(
            profile.id,
            amount=5,
            event_type="bonus",
            source_type="test",
            source_id=None,
            idempotency_key="another-key",
            description="Second award",
        )
        db.commit()
        assert second.id != first.id
        assert service.total_xp(profile.id) == 15

        # The same event key is scoped per profile and does not collide.
        other_row = service.award_xp(
            other.id,
            amount=7,
            event_type="bonus",
            source_type="test",
            source_id=None,
            idempotency_key="unique-key",
            description="Other student award",
        )
        db.commit()
        assert other_row.profile_id == other.id
        assert service.total_xp(other.id) == 7
        assert service.total_xp(profile.id) == 15

        with pytest.raises(ValueError):
            service.award_xp(
                profile.id,
                amount=0,
                event_type="bonus",
                source_type="test",
                source_id=None,
                idempotency_key="zero",
                description="Zero",
            )
        with pytest.raises(ValueError):
            service.award_xp(
                profile.id,
                amount=-10,
                event_type="bonus",
                source_type="test",
                source_id=None,
                idempotency_key="negative",
                description="Negative",
            )

        unlocked, created = service.unlock_achievement(profile.id, "first_assessment")
        db.commit()
        assert created is True
        again, created_again = service.unlock_achievement(profile.id, "first_assessment")
        db.commit()
        assert created_again is False
        assert again.id == unlocked.id
        with pytest.raises(ValueError):
            service.unlock_achievement(profile.id, "not_a_real_badge")

        # Catalogue rows were synced and no duplicate badges exist.
        assert db.scalar(select(func.count(AchievementDefinition.id))) == 8
        assert db.scalar(select(func.count(StudentAchievement.id))) == 1
        assert db.scalar(select(func.count(XpTransaction.id))) == 3


def test_gamification_is_isolated_per_student_and_exposes_no_write_api(
    env: LearningEnv, other_env: LearningEnv
) -> None:
    env.take_and_submit(batch(mcq_item("Isolation question")), payload={"topics": ["Cells"]})
    mine = env.dashboard()
    assert mine["summary"]["total_xp"] == 45  # 20 + 5 + 20
    assert mine["summary"]["badges_earned"] == 2

    theirs = other_env.dashboard()
    assert theirs["summary"]["total_xp"] == 0
    assert theirs["summary"]["level"]["level"] == 1
    assert theirs["summary"]["badges_earned"] == 0
    assert theirs["recent_xp"] == []
    assert theirs["recent_activities"] == []
    assert theirs["stats"]["assessments_completed"] == 0
    assert all(not badge["earned"] for badge in theirs["achievements"])

    assert other_env.client.get("/api/v1/gamification/xp").json()["total"] == 0
    assert other_env.client.get("/api/v1/gamification/activity").json()["total"] == 0
    assert other_env.client.get("/api/v1/gamification/summary").json()["total_xp"] == 0
    # A fresh profile created lazily for B only by their own request.
    with env.factory() as db:
        assert db.scalar(
            select(func.count(Profile.id)).where(Profile.id == env.profile_id)
        ) == 1

    # Server only exposes read routes; clients cannot write XP or badges.
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        for path in (
            "/api/v1/gamification/xp",
            "/api/v1/gamification/dashboard",
            "/api/v1/gamification/summary",
            "/api/v1/gamification/activity",
        ):
            response = env.client.request(method, path, json={"xp": 9999})
            assert response.status_code == 405, (method, path, response.text)
    # XP total remains unchanged after attempted writes.
    assert env.dashboard()["summary"]["total_xp"] == 45
