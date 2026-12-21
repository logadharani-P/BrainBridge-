"""Assessments: generation, taking, submitting, grading, results and history."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import (
    AIProviderDep,
    AssessmentServiceDep,
    CurrentProfile,
    CurrentUser,
    OptionalAIProviderDep,
)
from app.core.config import get_settings
from app.core.rate_limit import limiter, rate_limit
from app.schemas.assessment import (
    AssessmentDashboardOut,
    AssessmentDetailOut,
    AssessmentGenerateRequest,
    AssessmentListOut,
    AttemptHistoryOut,
    AttemptResultOut,
    AttemptSubmitRequest,
    AttemptTakeOut,
    MistakeExplanationRequest,
    MistakeExplanationResponse,
)

router = APIRouter(prefix="/assessments", tags=["assessments"])

GENERATE_RATE_LIMIT = 10
SUBMIT_RATE_LIMIT = 30
EXPLAIN_RATE_LIMIT = 15
READ_RATE_LIMIT = 120


def _enforce_user_limit(
    user: CurrentUser, *, scope: str, limit: int, window_seconds: int = 60
) -> None:
    if not get_settings().rate_limit_enabled:
        return
    limiter.check(f"{scope}:{user.id}", limit=limit, window_seconds=window_seconds)


@router.get(
    "/dashboard",
    response_model=AssessmentDashboardOut,
    summary="Assessment dashboard: stats, recommended topics, ready documents",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-dashboard"))
    ],
)
def assessment_dashboard(
    profile: CurrentProfile, service: AssessmentServiceDep
) -> AssessmentDashboardOut:
    return service.dashboard(profile)


@router.get(
    "/history",
    response_model=AttemptHistoryOut,
    summary="List the student's persisted assessment attempts",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-history"))
    ],
)
def assessment_history(
    profile: CurrentProfile,
    service: AssessmentServiceDep,
    status_filter: Literal["in_progress", "submitted", "all"] = Query(
        default="all", alias="status"
    ),
    assessment_id: str | None = Query(default=None, min_length=1, max_length=36),
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> AttemptHistoryOut:
    return service.history(
        profile,
        limit=limit,
        offset=offset,
        status=None if status_filter == "all" else status_filter,
        assessment_id=assessment_id,
    )


@router.post(
    "/generate",
    response_model=AssessmentDetailOut,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a topic-based or document-grounded assessment with AI",
)
def generate_assessment(
    payload: AssessmentGenerateRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    provider: AIProviderDep,
    service: AssessmentServiceDep,
) -> AssessmentDetailOut:
    _enforce_user_limit(
        user,
        scope="assessments-generate",
        limit=GENERATE_RATE_LIMIT,
    )
    return service.generate(profile, payload, provider)


@router.get(
    "",
    response_model=AssessmentListOut,
    summary="List the student's generated assessments",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-list"))
    ],
)
def list_assessments(
    profile: CurrentProfile,
    service: AssessmentServiceDep,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> AssessmentListOut:
    return service.list_assessments(profile, limit=limit, offset=offset)


@router.get(
    "/{assessment_id}",
    response_model=AssessmentDetailOut,
    summary="Get one assessment without exposing answers",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-detail"))
    ],
)
def get_assessment(
    assessment_id: str,
    profile: CurrentProfile,
    service: AssessmentServiceDep,
) -> AssessmentDetailOut:
    return service.get_assessment(profile, assessment_id)


@router.post(
    "/{assessment_id}/attempts",
    response_model=AttemptTakeOut,
    status_code=status.HTTP_201_CREATED,
    summary="Start (or resume) an assessment attempt",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-start"))
    ],
)
def start_attempt(
    assessment_id: str,
    profile: CurrentProfile,
    service: AssessmentServiceDep,
) -> AttemptTakeOut:
    return service.start_attempt(profile, assessment_id)


@router.get(
    "/{assessment_id}/attempts/{attempt_id}",
    response_model=AttemptTakeOut,
    summary="Load an owned assessment attempt and its questions",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-attempt"))
    ],
)
def get_attempt(
    assessment_id: str,
    attempt_id: str,
    profile: CurrentProfile,
    service: AssessmentServiceDep,
) -> AttemptTakeOut:
    return service.get_attempt(profile, assessment_id, attempt_id)


@router.post(
    "/{assessment_id}/attempts/{attempt_id}/submit",
    response_model=AttemptResultOut,
    summary="Submit answers for server-side grading; idempotent on retry",
)
def submit_attempt(
    assessment_id: str,
    attempt_id: str,
    payload: AttemptSubmitRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    service: AssessmentServiceDep,
    provider: OptionalAIProviderDep,
) -> AttemptResultOut:
    _enforce_user_limit(user, scope="assessments-submit", limit=SUBMIT_RATE_LIMIT)
    return service.submit_attempt(profile, assessment_id, attempt_id, payload, provider)


@router.get(
    "/{assessment_id}/attempts/{attempt_id}/results",
    response_model=AttemptResultOut,
    summary="Get a submitted attempt's graded result and topic performance",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="assessments-results"))
    ],
)
def get_results(
    assessment_id: str,
    attempt_id: str,
    profile: CurrentProfile,
    service: AssessmentServiceDep,
) -> AttemptResultOut:
    return service.build_result(profile, assessment_id, attempt_id)


@router.post(
    "/{assessment_id}/attempts/{attempt_id}/questions/{question_id}/explain",
    response_model=MistakeExplanationResponse,
    summary="AI explanation of a mistake grounded in the question and material",
)
def explain_mistake(
    assessment_id: str,
    attempt_id: str,
    question_id: str,
    payload: MistakeExplanationRequest,
    user: CurrentUser,
    profile: CurrentProfile,
    provider: AIProviderDep,
    service: AssessmentServiceDep,
) -> MistakeExplanationResponse:
    _enforce_user_limit(user, scope="assessments-explain", limit=EXPLAIN_RATE_LIMIT)
    return service.explain_mistake(
        profile, assessment_id, attempt_id, question_id, provider
    )
