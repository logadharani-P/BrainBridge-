"""Central gamification rules: XP values, level thresholds and achievement catalogue.

No route accepts XP, level, streak or achievement values from a client. These
constants are the single source of truth used by the server-side service and
mirrored into the ``achievement_definitions`` table.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AchievementCondition = Literal[
    "assessments_completed",
    "perfect_scores",
    "streak_best",
    "learning_days",
    "mastered_topics",
]

# ---------------------------------------------------------------------------
# XP rules
# ---------------------------------------------------------------------------

XP_ASSESSMENT_COMPLETED = 20
XP_PER_CORRECT_ANSWER = 5
XP_PERFECT_SCORE_BONUS = 20

XP_RULES: tuple[tuple[str, str, int], ...] = (
    ("assessment_completed", "Complete and submit an assessment", XP_ASSESSMENT_COMPLETED),
    ("correct_answer", "Each correctly answered question", XP_PER_CORRECT_ANSWER),
    ("perfect_score", "Score 100% on an assessment", XP_PERFECT_SCORE_BONUS),
)

# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------

LEVEL_THRESHOLDS: tuple[int, ...] = (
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

LEVEL_TITLES: tuple[str, ...] = (
    "Curious Starter",
    "Focused Learner",
    "Consistent Explorer",
    "Skilled Thinker",
    "Confident Achiever",
    "Knowledge Builder",
    "Strategic Learner",
    "Topic Explorer",
    "Mastery Seeker",
    "Learning Champion",
    "Advanced Scholar",
    "BrainBridge Master",
)


@dataclass(frozen=True)
class LevelInfo:
    level: int
    title: str
    total_xp: int
    current_level_xp: int
    next_level_xp: int | None
    xp_to_next_level: int | None
    progress_percent: int
    is_max_level: bool


def level_info(total_xp: int) -> LevelInfo:
    """Map total XP to level, title and progress within the current level."""
    xp = max(0, int(total_xp))
    index = 0
    for candidate, threshold in enumerate(LEVEL_THRESHOLDS):
        if xp >= threshold:
            index = candidate
        else:
            break
    level = index + 1
    current_threshold = LEVEL_THRESHOLDS[index]
    if index + 1 < len(LEVEL_THRESHOLDS):
        next_threshold: int | None = LEVEL_THRESHOLDS[index + 1]
        span = next_threshold - current_threshold
        percent = 100 if span <= 0 else int(((xp - current_threshold) * 100) // span)
        percent = max(0, min(100, percent))
        return LevelInfo(
            level=level,
            title=LEVEL_TITLES[index],
            total_xp=xp,
            current_level_xp=xp - current_threshold,
            next_level_xp=next_threshold,
            xp_to_next_level=max(0, next_threshold - xp),
            progress_percent=percent,
            is_max_level=False,
        )
    return LevelInfo(
        level=level,
        title=LEVEL_TITLES[index],
        total_xp=xp,
        current_level_xp=xp - current_threshold,
        next_level_xp=None,
        xp_to_next_level=None,
        progress_percent=100,
        is_max_level=True,
    )


# ---------------------------------------------------------------------------
# Achievement definitions
# ---------------------------------------------------------------------------

TOPIC_MASTERY_MIN_GRADED = 3
TOPIC_MASTERY_MIN_ACCURACY = 0.8


@dataclass(frozen=True)
class AchievementRule:
    id: str
    name: str
    description: str
    icon: str
    condition_type: AchievementCondition
    condition_value: float
    sort_order: int


ACHIEVEMENT_RULES: tuple[AchievementRule, ...] = (
    AchievementRule(
        id="first_assessment",
        name="First Assessment",
        description="Complete and submit your first assessment.",
        icon="clipboard-check",
        condition_type="assessments_completed",
        condition_value=1,
        sort_order=1,
    ),
    AchievementRule(
        id="first_perfect_score",
        name="First Perfect Score",
        description="Score 100% on an assessment without any questions needing review.",
        icon="star",
        condition_type="perfect_scores",
        condition_value=1,
        sort_order=2,
    ),
    AchievementRule(
        id="five_assessments",
        name="Five Assessments Completed",
        description="Complete and submit five assessments.",
        icon="layers",
        condition_type="assessments_completed",
        condition_value=5,
        sort_order=3,
    ),
    AchievementRule(
        id="ten_assessments",
        name="Ten Assessments Completed",
        description="Complete and submit ten assessments.",
        icon="trophy",
        condition_type="assessments_completed",
        condition_value=10,
        sort_order=4,
    ),
    AchievementRule(
        id="three_day_streak",
        name="Three-Day Learning Streak",
        description="Complete a verified learning activity on three consecutive UTC days.",
        icon="flame",
        condition_type="streak_best",
        condition_value=3,
        sort_order=5,
    ),
    AchievementRule(
        id="seven_day_streak",
        name="Seven-Day Learning Streak",
        description="Complete a verified learning activity on seven consecutive UTC days.",
        icon="flame",
        condition_type="streak_best",
        condition_value=7,
        sort_order=6,
    ),
    AchievementRule(
        id="consistent_learner",
        name="Consistent Learner",
        description="Complete verified learning activities on ten distinct UTC days.",
        icon="calendar-check",
        condition_type="learning_days",
        condition_value=10,
        sort_order=7,
    ),
    AchievementRule(
        id="topic_mastery",
        name="Topic Mastery",
        description=(
            "Answer at least three graded questions in one topic with 80% or higher accuracy."
        ),
        icon="target",
        condition_type="mastered_topics",
        condition_value=1,
        sort_order=8,
    ),
)

ACHIEVEMENT_BY_ID: dict[str, AchievementRule] = {rule.id: rule for rule in ACHIEVEMENT_RULES}
