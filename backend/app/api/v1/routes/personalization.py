"""Personalized learning insights, evidence-based recommendations and weekly study plans."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import (
    CurrentProfile,
    LearningIntelligenceServiceDep,
    StudyPlanServiceDep,
)
from app.core.rate_limit import rate_limit
from app.schemas.personalization import (
    LearningInsightsOut,
    StudyPlanItemOut,
    StudyPlanOut,
    StudyPlanResponse,
)

router = APIRouter(tags=["learning-intelligence"])

READ_RATE_LIMIT = 120


@router.get(
    "/learning/insights",
    response_model=LearningInsightsOut,
    summary="Assessment-derived insights, repeated mistakes and evidence-based recommendations",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="learning-insights"))
    ],
)
def learning_insights(
    profile: CurrentProfile, service: LearningIntelligenceServiceDep
) -> LearningInsightsOut:
    return service.build_insights(profile)


@router.get(
    "/study-plan",
    response_model=StudyPlanResponse,
    summary="Get this week's study plan if one was generated",
    dependencies=[
        Depends(rate_limit(limit=READ_RATE_LIMIT, window_seconds=60, scope="study-plan-get"))
    ],
)
def get_study_plan(
    profile: CurrentProfile, service: StudyPlanServiceDep
) -> StudyPlanResponse:
    return service.get_plan(profile)


@router.post(
    "/study-plan/generate",
    response_model=StudyPlanOut,
    summary="Generate (or return) this week's lightweight study plan from real signals",
    dependencies=[
        Depends(rate_limit(limit=20, window_seconds=60, scope="study-plan-generate"))
    ],
)
def generate_study_plan(
    profile: CurrentProfile, service: StudyPlanServiceDep
) -> StudyPlanOut:
    return service.generate_plan(profile)


@router.post(
    "/study-plan/items/{item_id}/complete",
    response_model=StudyPlanItemOut,
    summary="Verify and mark a study-plan task complete after matching real activity",
    dependencies=[
        Depends(rate_limit(limit=60, window_seconds=60, scope="study-plan-complete"))
    ],
)
def complete_study_plan_item(
    item_id: str,
    profile: CurrentProfile,
    service: StudyPlanServiceDep,
) -> StudyPlanItemOut:
    return service.complete_item(profile, item_id)
