"""Deterministic objective grading and validated semantic short-answer grading."""

from __future__ import annotations

import logging
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from app.core.errors import (
    AIProviderError,
    ConfigurationError,
    InvalidAssessmentAnswerError,
)
from app.models.assessment import AssessmentQuestion
from app.schemas.assessment import ShortAnswerEvaluation, TopicPerformanceOut
from app.services.ai.base import AIProvider
from app.services.assessments.prompts import build_short_answer_evaluation_request

logger = logging.getLogger("brainbridge.assessments.grading")


def normalise_text(value: str) -> str:
    """Case-insensitive, whitespace-normalised comparison text."""
    cleaned = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(cleaned.split()).strip()


def _clean_string(value: str) -> str:
    return " ".join(value.split()).strip()


def _option_index(options: list[str], candidate: str) -> int | None:
    target = normalise_text(candidate)
    for index, option in enumerate(options):
        if normalise_text(option) == target:
            return index
    return None


@dataclass
class GradedAnswer:
    question: AssessmentQuestion
    submitted_answer: Any | None
    grading_status: str
    is_correct: bool | None
    awarded_points: float
    grading_method: str
    feedback: str | None


def prepare_answer(question: AssessmentQuestion, raw: Any) -> Any | None:
    """Validate an answer against its question type and canonicalise it.

    Returns ``None`` for a genuinely unanswered question. Invalid payloads
    (wrong type, unknown option, unknown field shape) raise
    ``InvalidAssessmentAnswerError`` before any attempt state is changed.
    """
    qtype = question.question_type
    options = list(question.options or [])
    if qtype in ("mcq", "true_false"):
        if raw is None:
            return None
        if not isinstance(raw, str):
            raise InvalidAssessmentAnswerError(
                "This question expects a single option as a string."
            )
        if not raw.strip():
            return None
        if qtype == "true_false":
            canonical_options = ["True", "False"]
            index = _option_index(canonical_options, raw)
            if index is None:
                raise InvalidAssessmentAnswerError(
                    "True/false answers must be 'True' or 'False'."
                )
            return canonical_options[index]
        index = _option_index(options, raw)
        if index is None:
            raise InvalidAssessmentAnswerError(
                "The selected option is not one of this question's options."
            )
        return options[index]

    if qtype == "multiple_select":
        if raw is None:
            return None
        if not isinstance(raw, list):
            raise InvalidAssessmentAnswerError(
                "This question expects a list of selected options."
            )
        if not raw:
            return None
        chosen: set[int] = set()
        for item in raw:
            if not isinstance(item, str) or not item.strip():
                raise InvalidAssessmentAnswerError("Selected options must be non-empty strings.")
            index = _option_index(options, item)
            if index is None:
                raise InvalidAssessmentAnswerError(
                    "One or more selected options are not part of this question."
                )
            chosen.add(index)
        return [options[index] for index in sorted(chosen)]

    if qtype == "short_answer":
        if raw is None:
            return None
        if isinstance(raw, list):
            raise InvalidAssessmentAnswerError("This question expects a written answer.")
        if not isinstance(raw, str):
            raise InvalidAssessmentAnswerError("This question expects a written answer.")
        cleaned = raw.strip()
        return cleaned or None

    raise InvalidAssessmentAnswerError("Unsupported question type.")


def _objective_result(
    question: AssessmentQuestion, canonical: Any | None
) -> GradedAnswer:
    points = float(question.points or 1)
    if canonical is None:
        return GradedAnswer(
            question=question,
            submitted_answer=None,
            grading_status="unanswered",
            is_correct=None,
            awarded_points=0.0,
            grading_method="none",
            feedback=None,
        )
    qtype = question.question_type
    correct = False
    if qtype in ("mcq", "true_false"):
        correct = normalise_text(str(canonical)) == normalise_text(
            str(question.correct_answer)
        )
    elif qtype == "multiple_select":
        expected_raw = question.correct_answer
        if not isinstance(expected_raw, list):
            expected_raw = [expected_raw]
        expected = {normalise_text(str(item)) for item in expected_raw}
        selected = {normalise_text(str(item)) for item in canonical}
        correct = bool(expected) and selected == expected
    return GradedAnswer(
        question=question,
        submitted_answer=canonical,
        grading_status="correct" if correct else "incorrect",
        is_correct=correct,
        awarded_points=points if correct else 0.0,
        grading_method="auto",
        feedback=None,
    )


def _review_result(
    question: AssessmentQuestion,
    submitted: str,
    feedback: str | None,
) -> GradedAnswer:
    return GradedAnswer(
        question=question,
        submitted_answer=submitted,
        grading_status="needs_review",
        is_correct=None,
        awarded_points=0.0,
        grading_method="review",
        feedback=feedback
        or "This answer could not be graded reliably and needs review.",
    )


def grade_short_answer(
    question: AssessmentQuestion,
    submitted: str | None,
    provider: AIProvider | None,
    *,
    language: str = "en",
) -> GradedAnswer:
    points = float(question.points or 1)
    if not submitted or not submitted.strip():
        return _objective_result(question, None)
    cleaned = _clean_string(submitted)
    reference = str(question.correct_answer or "").strip()
    # Deterministic exact match first, avoiding an AI call and its cost.
    if reference and normalise_text(cleaned) == normalise_text(reference):
        return GradedAnswer(
            question=question,
            submitted_answer=cleaned,
            grading_status="correct",
            is_correct=True,
            awarded_points=points,
            grading_method="auto",
            feedback=None,
        )
    if provider is None:
        return _review_result(
            question,
            cleaned,
            "Automatic AI evaluation is unavailable, so this answer needs review.",
        )

    rubric_raw = question.rubric
    rubric = [str(item) for item in rubric_raw] if isinstance(rubric_raw, list) else []
    request = build_short_answer_evaluation_request(
        language=language,
        prompt=question.prompt,
        reference_answer=reference,
        rubric=rubric,
        submitted_answer=cleaned,
    )
    try:
        structured = provider.generate_structured(request, ShortAnswerEvaluation)
        evaluation = structured.data
    except (AIProviderError, ConfigurationError) as exc:
        # Log only a safe error code; never log the answer or prompt text.
        logger.warning(
            "Short-answer AI grading unavailable (code=%s)",
            getattr(exc, "code", type(exc).__name__),
        )
        return _review_result(
            question,
            cleaned,
            "AI evaluation is currently unavailable, so this answer needs review. "
            "It was not counted as wrong or given an invented score.",
        )
    feedback = _clean_string(evaluation.feedback)[:800] if evaluation.feedback else None
    if (
        evaluation.verdict == "uncertain"
        or evaluation.confidence == "low"
        or not feedback
    ):
        return _review_result(
            question,
            cleaned,
            feedback
            or "The automatic evaluation was not confident enough. This answer needs review.",
        )
    is_correct = evaluation.verdict == "correct"
    return GradedAnswer(
        question=question,
        submitted_answer=cleaned,
        grading_status="correct" if is_correct else "incorrect",
        is_correct=is_correct,
        awarded_points=points if is_correct else 0.0,
        grading_method="ai",
        feedback=feedback,
    )


def grade_answer(
    question: AssessmentQuestion,
    canonical_answer: Any | None,
    provider: AIProvider | None,
    *,
    language: str = "en",
) -> GradedAnswer:
    if question.question_type == "short_answer":
        return grade_short_answer(
            question,
            canonical_answer if isinstance(canonical_answer, str) else None,
            provider,
            language=language,
        )
    return _objective_result(question, canonical_answer)


def build_topic_performance(answers: list[GradedAnswer]) -> list[TopicPerformanceOut]:
    """Aggregate per-topic performance only for questions with real topic labels."""
    grouped: dict[str, list[GradedAnswer]] = defaultdict(list)
    for answer in answers:
        topic = (answer.question.topic or "").strip()
        if not topic:
            continue
        grouped[topic].append(answer)
    rows: list[TopicPerformanceOut] = []
    for topic, items in grouped.items():
        correct = sum(1 for item in items if item.grading_status == "correct")
        incorrect = sum(1 for item in items if item.grading_status == "incorrect")
        needs_review = sum(1 for item in items if item.grading_status == "needs_review")
        unanswered = sum(1 for item in items if item.grading_status == "unanswered")
        graded = correct + incorrect
        answered = correct + incorrect + needs_review
        rows.append(
            TopicPerformanceOut(
                topic=topic,
                total_questions=len(items),
                answered=answered,
                correct=correct,
                incorrect=incorrect,
                needs_review=needs_review,
                unanswered=unanswered,
                graded=graded,
                accuracy=(correct / graded) if graded > 0 else None,
            )
        )
    rows.sort(key=lambda row: (-(row.accuracy if row.accuracy is not None else -1.0), row.topic.casefold()))
    return rows
