"""Student profile and onboarding endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import (
    CurrentProfile,
    get_current_profile,
    get_profile_service,
)
from app.core.rate_limit import rate_limit
from app.models.profile import Profile
from app.schemas.profile import (
    InterestsPayload,
    OnboardingPayload,
    ProfileOut,
    ProfileUpdate,
)
from app.services.profile_service import ProfileService

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=ProfileOut, summary="Current student profile")
def read_profile(
    profile: Profile = Depends(get_current_profile),
) -> ProfileOut:
    return ProfileOut.model_validate(profile)


@router.post(
    "/onboarding",
    response_model=ProfileOut,
    summary="Submit onboarding details",
    dependencies=[Depends(rate_limit(limit=20, window_seconds=60, scope="onboarding"))],
)
def submit_onboarding(
    payload: OnboardingPayload,
    profile: Profile = Depends(get_current_profile),
    service: ProfileService = Depends(get_profile_service),
) -> ProfileOut:
    updated = service.complete_onboarding(profile, payload)
    return ProfileOut.model_validate(updated)


@router.patch(
    "",
    response_model=ProfileOut,
    summary="Update profile fields",
    dependencies=[Depends(rate_limit(limit=40, window_seconds=60, scope="profile-update"))],
)
def update_profile(
    payload: ProfileUpdate,
    profile: Profile = Depends(get_current_profile),
    service: ProfileService = Depends(get_profile_service),
) -> ProfileOut:
    updated = service.update(profile, payload)
    return ProfileOut.model_validate(updated)


@router.put(
    "/interests",
    response_model=ProfileOut,
    summary="Replace learning interests",
    dependencies=[Depends(rate_limit(limit=40, window_seconds=60, scope="profile-interests"))],
)
def replace_interests(
    payload: InterestsPayload,
    profile: Profile = Depends(get_current_profile),
    service: ProfileService = Depends(get_profile_service),
) -> ProfileOut:
    updated = service.replace_interests(profile, payload)
    return ProfileOut.model_validate(updated)
