"""Profile business logic.

Route handlers stay thin; all persistence decisions live here.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.profile import Profile, StudentInterest
from app.schemas.profile import InterestsPayload, OnboardingPayload, ProfileUpdate

# Fields the student must supply during onboarding. ``preferred_language`` is
# excluded because it has a real default ("en") and would otherwise make a brand
# new profile look partially complete before the student has done anything.
_REQUIRED_PROFILE_FIELDS = (
    "full_name",
    "academic_level",
    "programme",
    "current_year",
    "current_semester",
    "learning_style",
)


class ProfileService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_or_create(self, *, user_id: str, email: str | None) -> Profile:
        """Return the authenticated student's profile, creating it on first use."""
        profile = self._by_user_id(user_id)
        if profile is not None:
            if email and profile.email != email:
                profile.email = email
                self.db.commit()
                self.db.refresh(profile)
            return profile

        profile = Profile(user_id=user_id, email=email)
        self.db.add(profile)
        try:
            self.db.commit()
        except Exception:
            # Concurrent first request created it first.
            self.db.rollback()
            existing = self._by_user_id(user_id)
            if existing is None:
                raise
            return existing
        self.db.refresh(profile)
        return profile

    def _by_user_id(self, user_id: str) -> Profile | None:
        return self.db.scalar(select(Profile).where(Profile.user_id == user_id))

    def update(self, profile: Profile, payload: ProfileUpdate) -> Profile:
        data = payload.model_dump(exclude_unset=True)
        for field, value in data.items():
            setattr(profile, field, value)
        profile.onboarding_completed = self._is_complete(profile)
        self.db.commit()
        self.db.refresh(profile)
        return profile

    def complete_onboarding(self, profile: Profile, payload: OnboardingPayload) -> Profile:
        data = payload.model_dump(exclude={"interests"})
        for field, value in data.items():
            setattr(profile, field, value)
        self._replace_interests(profile, payload.interests)
        profile.onboarding_completed = self._is_complete(profile)
        self.db.commit()
        self.db.refresh(profile)
        return profile

    def replace_interests(self, profile: Profile, payload: InterestsPayload) -> Profile:
        self._replace_interests(profile, payload.interests)
        # Interests are part of the completion rule, so re-evaluate the flag.
        profile.onboarding_completed = self._is_complete(profile)
        self.db.commit()
        self.db.refresh(profile)
        return profile

    def _replace_interests(self, profile: Profile, categories: list[str]) -> None:
        """Sync the collection in place so `profile.interests` stays accurate.

        Removing a child relies on the ``delete-orphan`` cascade to delete the row.
        """
        existing = {interest.category: interest for interest in profile.interests}
        wanted = list(dict.fromkeys(categories))

        for category, interest in list(existing.items()):
            if category not in wanted:
                profile.interests.remove(interest)

        for category in wanted:
            if category not in existing:
                profile.interests.append(StudentInterest(category=category))

        self.db.flush()

    @staticmethod
    def _is_complete(profile: Profile) -> bool:
        fields_present = all(
            getattr(profile, field) not in (None, "") for field in _REQUIRED_PROFILE_FIELDS
        )
        return bool(fields_present and profile.interests)

    @staticmethod
    def completeness_percentage(profile: Profile) -> int:
        """Share of onboarding fields (including interests) that are filled in."""
        values = [getattr(profile, field) for field in _REQUIRED_PROFILE_FIELDS]
        total = len(values) + 1  # +1 for the interests list
        filled = sum(1 for value in values if value not in (None, ""))
        if profile.interests:
            filled += 1
        return round(filled / total * 100)
