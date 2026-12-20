"""Unit tests for the profile service rules."""

from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from app.models.profile import Profile
from app.schemas.profile import InterestsPayload, ProfileUpdate
from app.services.profile_service import ProfileService


def _profile(db: Session, user_id: str = "u-1") -> Profile:
    service = ProfileService(db)
    return service.get_or_create(user_id=user_id, email=f"{user_id}@example.edu")


def test_get_or_create_is_idempotent(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as db:
        service = ProfileService(db)
        first = service.get_or_create(user_id="u-1", email="u1@example.edu")
        second = service.get_or_create(user_id="u-1", email="u1@example.edu")
        assert first.id == second.id
        assert db.query(Profile).count() == 1


def test_email_is_refreshed_when_it_changes(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as db:
        service = ProfileService(db)
        service.get_or_create(user_id="u-1", email="old@example.edu")
        updated = service.get_or_create(user_id="u-1", email="new@example.edu")
        assert updated.email == "new@example.edu"


def test_completeness_counts_required_fields_and_interests(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        profile = _profile(db)
        assert ProfileService.completeness_percentage(profile) == 0

        service = ProfileService(db)
        service.update(
            profile,
            ProfileUpdate(
                full_name="Arun Kumar",
                academic_level="undergraduate",
                programme="Mechanical Engineering",
                current_year=3,
                current_semester=5,
                learning_style="mixed",
            ),
        )
        # 6 of 7 completeness items (interests still empty) -> 86%.
        assert ProfileService.completeness_percentage(profile) == 86

        service.replace_interests(profile, InterestsPayload(interests=["Science"]))
        assert ProfileService.completeness_percentage(profile) == 100
        assert profile.onboarding_completed is True


def test_clearing_a_required_field_resets_onboarding(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as db:
        profile = _profile(db)
        service = ProfileService(db)
        service.update(
            profile,
            ProfileUpdate(
                full_name="Arun Kumar",
                academic_level="undergraduate",
                programme="Mechanical Engineering",
                current_year=3,
                current_semester=5,
                learning_style="mixed",
            ),
        )
        service.replace_interests(profile, InterestsPayload(interests=["Science"]))
        assert profile.onboarding_completed is True

        service.update(profile, ProfileUpdate(programme=None))
        assert profile.onboarding_completed is False
