"""Learning intelligence from real persisted assessment, material and resource data.

Nothing here invents history. Aggregate topic/question-type results require
enough graded evidence; a single low score is never labelled a persistent
weakness. Recommendations always carry the concrete signals behind them.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from statistics import mean
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.assessment import Assessment, AssessmentAttempt, AssessmentQuestion, AttemptAnswer
from app.models.document import Document
from app.models.gamification import LearningActivity, XpTransaction
from app.models.profile import Profile
from app.models.resource import ResourceHistory, SavedBook, SavedVideo
from app.schemas.personalization import (
    LearningInsightsOut,
    OverallPerformanceOut,
    RecommendationEvidenceOut,
    RecommendationOut,
    RepeatedMistakeOut,
    TopicInsightOut,
    TrendPointOut,
    WeakQuestionTypeOut,
)
from app.services.gamification.service import as_utc, compute_streaks

logger = logging.getLogger("brainbridge.personalization")

MIN_TOPIC_GRADED = 3
STRENGTH_ACCURACY = 0.75
WEAK_ACCURACY = 0.60
MIN_REPEATED_INCORRECT = 2
MIN_QUESTION_TYPE_GRADED = 3
TREND_WINDOW = 5
TREND_DELTA_POINTS = 5.0
MAX_RECOMMENDATIONS = 6


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class _AnswerFact:
    attempt_id: str
    submitted_at: datetime
    question_type: str
    topic: str | None
    grading_status: str


class LearningIntelligenceService:
    def __init__(self, db: Session, clock=None) -> None:
        self.db = db
        self._clock = clock or _now

    def now(self) -> datetime:
        return as_utc(self._clock())

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def build_insights(
        self, profile: Profile, *, now: datetime | None = None
    ) -> LearningInsightsOut:
        current_time = as_utc(now or self.now())
        attempt_rows = list(
            self.db.execute(
                select(AssessmentAttempt, Assessment.title)
                .join(Assessment, Assessment.id == AssessmentAttempt.assessment_id)
                .where(AssessmentAttempt.profile_id == profile.id)
                .order_by(AssessmentAttempt.started_at.asc(), AssessmentAttempt.id.asc())
            ).all()
        )
        in_progress = [attempt for attempt, _ in attempt_rows if attempt.status != "submitted"]
        completed_rows = [
            (attempt, title)
            for attempt, title in attempt_rows
            if attempt.status == "submitted" and attempt.submitted_at is not None
        ]
        completed_rows.sort(
            key=lambda pair: (as_utc(pair[0].submitted_at), pair[0].id)  # type: ignore[arg-type]
        )
        completed = [attempt for attempt, _ in completed_rows]

        answer_facts = self._answer_facts(completed)
        submitted_by_id = {
            attempt.id: as_utc(attempt.submitted_at)  # type: ignore[arg-type]
            for attempt in completed
        }

        overall, trend_points = self._overall(
            attempt_rows, completed, in_progress, answer_facts
        )
        topics = self._topics(answer_facts, submitted_by_id)
        strengths = [item for item in topics if item.status == "strength"]
        focus_topics = [item for item in topics if item.status == "needs_improvement"]
        repeated = self._repeated_mistakes(topics, answer_facts, submitted_by_id)
        weak_types = self._weak_question_types(answer_facts)
        insufficient = self._insufficient_notes(
            completed, attempt_rows, answer_facts, topics, overall
        )
        recommendations = self._recommendations(
            profile,
            current_time=current_time,
            overall=overall,
            topics=topics,
            focus_topics=focus_topics,
            repeated=repeated,
            completed=completed,
            in_progress=in_progress,
            curated_topics=[item.topic for item in focus_topics],
            insufficient=insufficient,
        )

        return LearningInsightsOut(
            overall=overall,
            topics=topics,
            strengths=strengths,
            focus_topics=focus_topics,
            repeated_mistakes=repeated,
            weak_question_types=weak_types,
            trend_points=trend_points,
            recommendations=recommendations,
            insufficient_data=insufficient,
            has_assessment_data=bool(completed),
            generated_at=current_time,
        )

    # ------------------------------------------------------------------
    # Data collection
    # ------------------------------------------------------------------

    def _answer_facts(self, completed: list[AssessmentAttempt]) -> list[_AnswerFact]:
        if not completed:
            return []
        attempt_ids = [attempt.id for attempt in completed]
        submitted_by_id = {
            attempt.id: as_utc(attempt.submitted_at)  # type: ignore[arg-type]
            for attempt in completed
        }
        rows = self.db.execute(
            select(
                AttemptAnswer.attempt_id,
                AssessmentQuestion.question_type,
                AssessmentQuestion.topic,
                AttemptAnswer.grading_status,
            )
            .join(AssessmentQuestion, AssessmentQuestion.id == AttemptAnswer.question_id)
            .where(AttemptAnswer.attempt_id.in_(attempt_ids))
        ).all()
        facts: list[_AnswerFact] = []
        for attempt_id, question_type, topic, grading_status in rows:
            facts.append(
                _AnswerFact(
                    attempt_id=attempt_id,
                    submitted_at=submitted_by_id[attempt_id],
                    question_type=question_type,
                    topic=(topic or "").strip() or None,
                    grading_status=grading_status,
                )
            )
        return facts

    # ------------------------------------------------------------------
    # Overall performance and trend
    # ------------------------------------------------------------------

    def _overall(
        self,
        attempt_rows: list[Any],
        completed: list[AssessmentAttempt],
        in_progress: list[AssessmentAttempt],
        facts: list[_AnswerFact],
    ) -> tuple[OverallPerformanceOut, list[TrendPointOut]]:
        percentages = [
            float(attempt.percentage)
            for attempt in completed
            if attempt.percentage is not None
        ]
        trend_points = [
            TrendPointOut(
                attempt_id=attempt.id,
                assessment_id=attempt.assessment_id,
                assessment_title=title,
                percentage=attempt.percentage,
                submitted_at=as_utc(attempt.submitted_at),  # type: ignore[arg-type]
            )
            for attempt, title in sorted(
                [(a, t) for a, t in attempt_rows if a.status == "submitted" and a.submitted_at],
                key=lambda pair: (as_utc(pair[0].submitted_at), pair[0].id),  # type: ignore[arg-type]
            )[-TREND_WINDOW:]
        ]
        total_answered = sum(attempt.answered_count for attempt in completed)
        total_correct = sum(attempt.correct_count for attempt in completed)
        total_incorrect = sum(attempt.incorrect_count for attempt in completed)
        total_needs_review = sum(attempt.needs_review_count for attempt in completed)
        graded = total_correct + total_incorrect

        trend = "not_enough_data"
        delta: float | None = None
        window = percentages[-TREND_WINDOW:]
        if len(window) >= 2:
            delta = round(window[-1] - window[0], 2)
            if delta >= TREND_DELTA_POINTS:
                trend = "improving"
            elif delta <= -TREND_DELTA_POINTS:
                trend = "declining"
            else:
                trend = "stable"

        overall = OverallPerformanceOut(
            total_attempts=len(attempt_rows),
            completed_attempts=len(completed),
            in_progress_attempts=len(in_progress),
            average_percentage=round(mean(percentages), 2) if percentages else None,
            best_percentage=max(percentages) if percentages else None,
            latest_percentage=(
                completed[-1].percentage
                if completed and completed[-1].percentage is not None
                else None
            ),
            total_answered=total_answered,
            total_correct=total_correct,
            total_incorrect=total_incorrect,
            total_needs_review=total_needs_review,
            accuracy=(total_correct / graded) if graded > 0 else None,
            trend=trend,  # type: ignore[arg-type]
            trend_delta_points=delta,
        )
        return overall, trend_points

    # ------------------------------------------------------------------
    # Topic aggregation
    # ------------------------------------------------------------------

    def _topics(
        self,
        facts: list[_AnswerFact],
        submitted_by_id: dict[str, datetime],
    ) -> list[TopicInsightOut]:
        grouped: dict[str, list[_AnswerFact]] = defaultdict(list)
        for fact in facts:
            if fact.topic:
                grouped[fact.topic].append(fact)
        topics: list[TopicInsightOut] = []
        for topic, items in grouped.items():
            correct = sum(1 for f in items if f.grading_status == "correct")
            incorrect = sum(1 for f in items if f.grading_status == "incorrect")
            needs_review = sum(1 for f in items if f.grading_status == "needs_review")
            unanswered = sum(1 for f in items if f.grading_status == "unanswered")
            graded = correct + incorrect
            answered = correct + incorrect + needs_review
            accuracy = (correct / graded) if graded > 0 else None
            attempts_count = len({f.attempt_id for f in items})
            if graded < MIN_TOPIC_GRADED:
                status = "developing"
                note = (
                    f"Only {graded} graded answer{'' if graded == 1 else 's'} so far — "
                    "not enough evidence to classify this topic as a strength or weakness."
                )
            elif accuracy is not None and accuracy >= STRENGTH_ACCURACY:
                status = "strength"
                note = (
                    f"{correct} of {graded} graded answers correct across "
                    f"{attempts_count} assessment{'' if attempts_count == 1 else 's'}."
                )
            elif (
                accuracy is not None
                and accuracy < WEAK_ACCURACY
                and incorrect >= MIN_REPEATED_INCORRECT
                and attempts_count >= 2
            ):
                status = "needs_improvement"
                note = (
                    f"{incorrect} incorrect answers across {attempts_count} assessments "
                    f"({accuracy:.0%} accuracy)."
                )
            elif accuracy is not None and accuracy < WEAK_ACCURACY:
                status = "developing"
                note = (
                    f"Low accuracy ({accuracy:.0%}) in a small or single-assessment "
                    "sample; more evidence is needed before treating it as a persistent weakness."
                )
            else:
                status = "developing"
                note = f"{accuracy:.0%} accuracy across {graded} graded answers."
            topics.append(
                TopicInsightOut(
                    topic=topic,
                    total_questions=len(items),
                    answered=answered,
                    correct=correct,
                    incorrect=incorrect,
                    needs_review=needs_review,
                    unanswered=unanswered,
                    graded=graded,
                    accuracy=accuracy,
                    assessments_count=attempts_count,
                    status=status,  # type: ignore[arg-type]
                    evidence_note=note,
                )
            )
        topics.sort(key=lambda row: (-(row.accuracy if row.accuracy is not None else -1), row.topic.casefold()))
        return topics

    def _repeated_mistakes(
        self,
        topics: list[TopicInsightOut],
        facts: list[_AnswerFact],
        submitted_by_id: dict[str, datetime],
    ) -> list[RepeatedMistakeOut]:
        repeated: list[RepeatedMistakeOut] = []
        for topic in topics:
            if topic.incorrect < MIN_REPEATED_INCORRECT or topic.assessments_count < 2:
                continue
            if topic.accuracy is None or topic.accuracy >= WEAK_ACCURACY:
                continue
            missed = [
                fact
                for fact in facts
                if fact.topic == topic.topic and fact.grading_status == "incorrect"
            ]
            question_types = sorted({fact.question_type for fact in missed})
            last_missed = max(submitted_by_id[fact.attempt_id] for fact in missed)
            repeated.append(
                RepeatedMistakeOut(
                    topic=topic.topic,
                    incorrect_count=topic.incorrect,
                    assessments_count=topic.assessments_count,
                    accuracy=topic.accuracy,
                    question_types=question_types,
                    last_missed_at=last_missed,
                )
            )
        repeated.sort(key=lambda row: (-row.incorrect_count, row.topic.casefold()))
        return repeated

    def _weak_question_types(self, facts: list[_AnswerFact]) -> list[WeakQuestionTypeOut]:
        grouped: dict[str, list[_AnswerFact]] = defaultdict(list)
        for fact in facts:
            grouped[fact.question_type].append(fact)
        result: list[WeakQuestionTypeOut] = []
        for question_type, items in grouped.items():
            correct = sum(1 for f in items if f.grading_status == "correct")
            incorrect = sum(1 for f in items if f.grading_status == "incorrect")
            needs_review = sum(1 for f in items if f.grading_status == "needs_review")
            graded = correct + incorrect
            if graded < MIN_QUESTION_TYPE_GRADED:
                continue
            accuracy = correct / graded
            if accuracy >= STRENGTH_ACCURACY:
                continue
            status = "needs_improvement" if accuracy < WEAK_ACCURACY else "developing"
            note = (
                f"{correct} of {graded} graded {question_type} answers correct."
                if status == "developing"
                else f"{incorrect} of {graded} graded {question_type} answers incorrect."
            )
            result.append(
                WeakQuestionTypeOut(
                    question_type=question_type,
                    answered=correct + incorrect + needs_review,
                    correct=correct,
                    incorrect=incorrect,
                    needs_review=needs_review,
                    accuracy=accuracy,
                    status=status,  # type: ignore[arg-type]
                    evidence_note=note,
                )
            )
        result.sort(key=lambda row: (row.accuracy if row.accuracy is not None else 1.0, row.question_type))
        return result

    # ------------------------------------------------------------------
    # Insufficient-data notes and recommendations
    # ------------------------------------------------------------------

    def _insufficient_notes(
        self,
        completed: list[AssessmentAttempt],
        attempt_rows: list[Any],
        facts: list[_AnswerFact],
        topics: list[TopicInsightOut],
        overall: OverallPerformanceOut,
    ) -> list[str]:
        notes: list[str] = []
        if not completed:
            notes.append(
                "No submitted assessments yet, so there is no assessment-based "
                "performance analysis or trend."
            )
        missing_topic = sum(1 for fact in facts if not fact.topic)
        if missing_topic:
            notes.append(
                f"{missing_topic} answer{'s' if missing_topic != 1 else ''} had no topic "
                "metadata and were excluded from topic-level analysis."
            )
        low_evidence_topics = [
            topic for topic in topics if topic.graded < MIN_TOPIC_GRADED
        ]
        if low_evidence_topics:
            notes.append(
                f"{len(low_evidence_topics)} topic"
                f"{'s' if len(low_evidence_topics) != 1 else ''} had fewer than "
                f"{MIN_TOPIC_GRADED} graded answers, so no strength or weakness is claimed."
            )
        if completed and len(completed) < 2:
            notes.append(
                "A learning trend needs at least two scored attempts; one attempt "
                "is treated as a baseline, not a pattern."
            )
        if completed and overall.total_needs_review > 0:
            notes.append(
                f"{overall.total_needs_review} short answer"
                f"{'s' if overall.total_needs_review != 1 else ''} still need review and "
                "were not counted as correct or incorrect."
            )
        if completed and not topics and missing_topic == 0:
            notes.append("No questions with topic metadata were available to analyse.")
        return notes

    def _resource_activity_counts(self, profile_id: str) -> tuple[int, int]:
        saved = int(
            self.db.scalar(
                select(func.count(SavedBook.id)).where(SavedBook.profile_id == profile_id)
            )
            or 0
        ) + int(
            self.db.scalar(
                select(func.count(SavedVideo.id)).where(SavedVideo.profile_id == profile_id)
            )
            or 0
        )
        history = int(
            self.db.scalar(
                select(func.count(ResourceHistory.id)).where(
                    ResourceHistory.profile_id == profile_id
                )
            )
            or 0
        )
        return saved, history

    def _ready_documents(self, profile_id: str) -> list[Document]:
        return list(
            self.db.scalars(
                select(Document)
                .where(Document.profile_id == profile_id, Document.status == "ready")
                .order_by(Document.created_at.desc(), Document.id.desc())
            ).all()
        )

    def _streaks(self, profile_id: str, now: datetime):
        dates = set(
            self.db.scalars(
                select(LearningActivity.activity_date)
                .where(LearningActivity.profile_id == profile_id)
                .distinct()
            ).all()
        )
        return compute_streaks({d for d in dates if d is not None}, now.date())

    def _recommendations(
        self,
        profile: Profile,
        *,
        current_time: datetime,
        overall: OverallPerformanceOut,
        topics: list[TopicInsightOut],
        focus_topics: list[TopicInsightOut],
        repeated: list[RepeatedMistakeOut],
        completed: list[AssessmentAttempt],
        in_progress: list[AssessmentAttempt],
        curated_topics: list[str],
        insufficient: list[str],
    ) -> list[RecommendationOut]:
        recommendations: list[RecommendationOut] = []
        used_topics: set[str] = set()
        interest_names = [interest.category for interest in profile.interests]
        ready_docs = self._ready_documents(profile.id)

        if in_progress:
            attempt = in_progress[0]
            assessment = self.db.get(Assessment, attempt.assessment_id)
            title = assessment.title if assessment is not None else "your assessment"
            recommendations.append(
                RecommendationOut(
                    id=f"resume-{attempt.id}",
                    kind="resume_attempt",
                    title=f"Resume: {title}",
                    what="Finish and submit the assessment you already started.",
                    why="This attempt is still in progress, so no score or analysis exists for it yet.",
                    evidence=[
                        RecommendationEvidenceOut(label="Attempt", value=title),
                        RecommendationEvidenceOut(
                            label="Started",
                            value=as_utc(attempt.started_at).strftime("%Y-%m-%d %H:%M UTC"),
                        ),
                    ],
                    action_label="Resume assessment",
                    action_route=f"/assessments/{attempt.assessment_id}",
                    priority="high",
                )
            )

        for mistake in repeated[:2]:
            topic = mistake.topic
            used_topics.add(topic.casefold())
            evidence = [
                RecommendationEvidenceOut(
                    label="Incorrect answers", value=str(mistake.incorrect_count)
                ),
                RecommendationEvidenceOut(
                    label="Assessments",
                    value=str(mistake.assessments_count),
                ),
            ]
            if mistake.accuracy is not None:
                evidence.append(
                    RecommendationEvidenceOut(
                        label="Accuracy", value=f"{mistake.accuracy:.0%}"
                    )
                )
            recommendations.append(
                RecommendationOut(
                    id=f"revisit-{_slug(topic)}",
                    kind="revisit_mistakes",
                    title=f"Revisit repeated mistakes in {topic}",
                    what=(
                        f"Review why your {mistake.incorrect_count} answers in {topic} "
                        "were marked incorrect, then try a short focused assessment."
                    ),
                    why=(
                        f"You answered {mistake.incorrect_count} questions incorrectly in "
                        f"{topic} across {mistake.assessments_count} assessments"
                        + (
                            f" (accuracy {mistake.accuracy:.0%})."
                            if mistake.accuracy is not None
                            else "."
                        )
                    ),
                    evidence=evidence,
                    action_label="Practise this topic",
                    action_route=f"/assessments?topic={topic}",
                    topic=topic,
                    priority="high",
                )
            )

        for topic_row in focus_topics:
            if len(recommendations) >= MAX_RECOMMENDATIONS - 2:
                break
            if topic_row.topic.casefold() in used_topics:
                continue
            used_topics.add(topic_row.topic.casefold())
            recommendations.append(
                RecommendationOut(
                    id=f"practice-{_slug(topic_row.topic)}",
                    kind="practice_weak_topic",
                    title=f"Practise {topic_row.topic}",
                    what="Take a new assessment focused on this topic and read each explanation carefully.",
                    why=(
                        f"Your accuracy in {topic_row.topic} is "
                        f"{(topic_row.accuracy or 0):.0%} across {topic_row.graded} graded answers."
                    ),
                    evidence=[
                        RecommendationEvidenceOut(
                            label="Graded answers", value=str(topic_row.graded)
                        ),
                        RecommendationEvidenceOut(
                            label="Correct", value=str(topic_row.correct)
                        ),
                        RecommendationEvidenceOut(
                            label="Assessments", value=str(topic_row.assessments_count)
                        ),
                    ],
                    action_label="Start a focused assessment",
                    action_route=f"/assessments?topic={topic_row.topic}",
                    topic=topic_row.topic,
                    priority="high",
                )
            )

        latest_doc = ready_docs[0] if ready_docs else None
        if latest_doc is not None and (not completed or repeated or focus_topics):
            reason = (
                "Re-read the relevant source material before your next assessment so "
                "explanations connect back to your notes."
                if completed
                else "You have not taken an assessment yet. Reviewing your uploaded "
                "material is a concrete way to prepare for a baseline assessment."
            )
            recommendations.append(
                RecommendationOut(
                    id=f"review-material-{latest_doc.id}",
                    kind="review_material",
                    title=f"Review your uploaded material: {latest_doc.filename}",
                    what="Open the document and revisit the sections connected to topics you are practising.",
                    why=reason,
                    evidence=[
                        RecommendationEvidenceOut(
                            label="Ready documents", value=str(len(ready_docs))
                        ),
                        RecommendationEvidenceOut(
                            label="Most recent", value=latest_doc.filename[:120]
                        ),
                    ],
                    action_label="Open study materials",
                    action_route="/materials",
                    priority="medium" if completed else "high",
                )
            )

        if not completed and not in_progress:
            evidence: list[RecommendationEvidenceOut] = []
            if profile.programme:
                evidence.append(
                    RecommendationEvidenceOut(label="Programme", value=profile.programme)
                )
            if interest_names:
                evidence.append(
                    RecommendationEvidenceOut(
                        label="Selected interests", value=", ".join(interest_names[:3])
                    )
                )
            if ready_docs:
                evidence.append(
                    RecommendationEvidenceOut(
                        label="Ready documents", value=str(len(ready_docs))
                    )
                )
            recommendations.append(
                RecommendationOut(
                    id="first-assessment",
                    kind="try_assessment",
                    title="Start your first assessment",
                    what="Choose a topic and take a short 5-question assessment to establish a baseline.",
                    why=(
                        "No submitted assessment results exist yet, so strengths, gaps "
                        "and trends cannot be calculated."
                    ),
                    evidence=evidence,
                    action_label="Create an assessment",
                    action_route="/assessments",
                    priority="high",
                )
            )

        # Real persisted interest/resource signals only.
        if interest_names:
            interest = interest_names[0]
            saved_count, history_count = self._resource_activity_counts(profile.id)
            recommendations.append(
                RecommendationOut(
                    id=f"resource-{_slug(interest)}",
                    kind="explore_resource",
                    title=f"Explore books or videos on {interest}",
                    what="Find one resource that fits your next study session and save it for later.",
                    why=f"{interest} is one of the learning interests saved in your profile.",
                    evidence=[
                        RecommendationEvidenceOut(label="Selected interest", value=interest),
                        RecommendationEvidenceOut(
                            label="Saved resources", value=str(saved_count)
                        ),
                        RecommendationEvidenceOut(
                            label="Resource history entries", value=str(history_count)
                        ),
                    ],
                    action_label="Discover resources",
                    action_route="/books",
                    topic=interest,
                    priority="low",
                )
            )

        streak = self._streaks(profile.id, current_time)
        if streak.current_streak >= 2:
            recommendations.append(
                RecommendationOut(
                    id="continue-streak",
                    kind="continue_routine",
                    title=f"Keep your {streak.current_streak}-day learning streak",
                    what="Complete one verified assessment today to extend your streak.",
                    why=(
                        f"You have verified learning activity on {streak.current_streak} "
                        "consecutive UTC days."
                    ),
                    evidence=[
                        RecommendationEvidenceOut(
                            label="Current streak", value=f"{streak.current_streak} days"
                        ),
                        RecommendationEvidenceOut(
                            label="Best streak", value=f"{streak.best_streak} days"
                        ),
                    ],
                    action_label="Choose an assessment",
                    action_route="/assessments",
                    priority="medium",
                )
            )

        if completed and not recommendations:
            latest = overall.latest_percentage
            recommendations.append(
                RecommendationOut(
                    id="continue-routine",
                    kind="continue_routine",
                    title="Continue your routine with a mixed assessment",
                    what="Take another short mixed-topic assessment and review every explanation.",
                    why=(
                        "Your latest scored attempt was "
                        f"{latest:.0f}% and no topic currently meets the evidence threshold "
                        "for a repeated weakness."
                        if latest is not None
                        else "You have completed an assessment, but no scored percentage is available yet."
                    ),
                    evidence=[
                        RecommendationEvidenceOut(
                            label="Completed assessments", value=str(len(completed))
                        ),
                        RecommendationEvidenceOut(
                            label="Average score",
                            value=(
                                f"{overall.average_percentage:.0f}%"
                                if overall.average_percentage is not None
                                else "Not available"
                            ),
                        ),
                    ],
                    action_label="Start a mixed assessment",
                    action_route="/assessments",
                    priority="medium",
                )
            )

        return recommendations[:MAX_RECOMMENDATIONS]


def _slug(value: str) -> str:
    return "-".join(part for part in "".join(ch.lower() if ch.isalnum() else " " for ch in value).split() if part) or "topic"
