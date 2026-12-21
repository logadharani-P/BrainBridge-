"""Phase 3.3 personalization tests for recommendations.

Only real profile, saved-resource, history and provider metadata are used to
rank recommendations. Provider HTTP is mocked with ``httpx.MockTransport``;
no live API calls or keys are involved.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import AuthenticatedUser
from tests.resource_helpers import (
    ResourceHttp,
    build_resource_client,
    google_volume,
    seed_profile_with_interests,
    youtube_search_item,
    youtube_video_item,
)


class PersonalizationApi:
    def __init__(
        self,
        client: TestClient,
        http: ResourceHttp,
        factory: sessionmaker[Session],
        user: AuthenticatedUser,
    ) -> None:
        self.client = client
        self.http = http
        self.factory = factory
        self.user = user

    def seed(
        self,
        *,
        interests: list[str] | None = None,
        programme: str | None = None,
    ) -> None:
        with self.factory() as db:
            seed_profile_with_interests(
                db, self.user.id, interests=interests, programme=programme
            )

    def record_search(
        self,
        query: str,
        *,
        resource_type: str = "book",
        provider: str = "google_books",
    ) -> None:
        response = self.client.post(
            "/api/v1/resources/history",
            json={
                "resource_type": resource_type,
                "provider": provider,
                "action": "searched",
                "query": query,
            },
        )
        assert response.status_code == 201, response.text

    def recommendations(self, **params: Any) -> dict[str, Any]:
        response = self.client.get("/api/v1/resources/recommendations", params=params)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture()
def resource_http() -> ResourceHttp:
    return ResourceHttp()


@pytest.fixture()
def api(
    resource_http: ResourceHttp,
    session_factory: sessionmaker[Session],
    student_a: AuthenticatedUser,
) -> PersonalizationApi:
    google, open_library, youtube = resource_http.providers()
    client = build_resource_client(
        session_factory,
        student_a,
        google_books=google,
        open_library=open_library,
        youtube=youtube,
    )
    return PersonalizationApi(client, resource_http, session_factory, student_a)


@pytest.fixture()
def other_api(
    api: PersonalizationApi,
    session_factory: sessionmaker[Session],
    student_b: AuthenticatedUser,
) -> PersonalizationApi:
    google, open_library, youtube = api.http.providers()
    client = build_resource_client(
        session_factory,
        student_b,
        google_books=google,
        open_library=open_library,
        youtube=youtube,
    )
    return PersonalizationApi(client, api.http, session_factory, student_b)


def _save_book(api: PersonalizationApi, volume_id: str, title: str, **kwargs: Any) -> None:
    api.http.google_volumes[volume_id] = google_volume(volume_id, title, **kwargs)
    response = api.client.post(
        "/api/v1/resources/books/saved",
        json={"provider": "google_books", "provider_id": volume_id},
    )
    assert response.status_code == 201, response.text


def _save_video(
    api: PersonalizationApi, video_id: str, title: str, **kwargs: Any
) -> None:
    api.http.youtube_video_items[video_id] = youtube_video_item(
        video_id, title, **kwargs
    )
    response = api.client.post(
        "/api/v1/resources/videos/saved",
        json={"video_id": video_id},
    )
    assert response.status_code == 201, response.text


class TestSavedActivitySignals:
    def test_saved_book_signal_recommends_similar_and_excludes_saved(
        self, api: PersonalizationApi
    ) -> None:
        api.seed()
        _save_book(
            api,
            "vol-chem-saved",
            "Organic Chemistry Fundamentals",
            categories=["Chemistry", "Organic Chemistry"],
            description="Foundations of organic chemistry.",
            publisher="Science Press",
        )
        api.http.google_items = [
            google_volume(
                "vol-chem-saved",
                "Organic Chemistry Fundamentals",
                categories=["Chemistry"],
            ),
            google_volume(
                "vol-chem-similar",
                "Organic Chemistry Workbook",
                categories=["Chemistry"],
                description="Practice organic chemistry reactions.",
            ),
            google_volume(
                "vol-poetry",
                "Medieval Poetry",
                categories=["Poetry"],
                description="Verses from the middle ages.",
            ),
        ]

        body = api.recommendations(media_type="books", limit=10)

        assert body["basis"] == ["saved: Organic Chemistry Fundamentals"]
        assert [item["provider_id"] for item in body["books"]] == ["vol-chem-similar"]
        assert body["activity"] == [
            {
                "kind": "saved",
                "label": "Organic Chemistry Fundamentals",
                "resource_type": "book",
                "provider": "google_books",
                "provider_id": "vol-chem-saved",
            }
        ]
        book = body["books"][0]
        assert book["matched_activity"] == ["saved: Organic Chemistry Fundamentals"]
        assert book["matched_interests"] == []
        assert book["score_breakdown"]["activity"] > 0
        assert book["score_breakdown"]["recurring_topics"] == 0
        assert "Related to your activity" in book["reason"]
        assert "Organic Chemistry Fundamentals" in book["reason"]

    def test_saved_video_signal_uses_saved_snapshot_metadata(
        self, api: PersonalizationApi
    ) -> None:
        api.seed()
        _save_video(
            api,
            "vid-chem-saved",
            "Chemistry Lab Safety",
            description="Laboratory safety for chemistry students.",
            channel_title="Lab Channel",
        )
        api.http.youtube_search_items = [
            youtube_search_item(
                "vid-chem-saved",
                "Chemistry Lab Safety",
                description="Laboratory safety.",
            ),
            youtube_search_item(
                "vid-chem-similar",
                "Chemistry Safety Essentials",
                description="Lab safety walkthrough.",
            ),
            youtube_search_item(
                "vid-cook",
                "Cooking Lesson",
                description="Kitchen skills.",
            ),
        ]

        body = api.recommendations(media_type="videos", limit=10)

        assert body["basis"] == ["saved: Chemistry Lab Safety"]
        assert [item["provider_id"] for item in body["videos"]] == ["vid-chem-similar"]
        assert body["activity"][0]["kind"] == "saved"
        assert body["activity"][0]["resource_type"] == "video"
        assert body["activity"][0]["provider_id"] == "vid-chem-saved"
        video = body["videos"][0]
        assert video["matched_activity"] == ["saved: Chemistry Lab Safety"]
        assert video["score_breakdown"]["activity"] > 0
        assert "Related to your activity" in video["reason"]


class TestSearchAndViewActivitySignals:
    def test_search_history_signal_is_distinguished_and_explained(
        self, api: PersonalizationApi
    ) -> None:
        api.seed()
        api.record_search("Astronomy")
        api.http.google_items = [
            google_volume(
                "vol-astro",
                "Astronomy Handbook",
                categories=["Astronomy"],
                description="Observing stars and planets.",
            ),
            google_volume(
                "vol-garden",
                "Gardening Basics",
                categories=["Gardening"],
                description="Growing plants.",
            ),
        ]

        body = api.recommendations(media_type="books", limit=10)

        assert body["basis"] == ["searched: Astronomy"]
        assert [item["provider_id"] for item in body["books"]] == ["vol-astro"]
        assert body["activity"] == [
            {
                "kind": "searched",
                "label": "Astronomy",
                "resource_type": "book",
                "provider": "google_books",
                "provider_id": None,
            }
        ]
        book = body["books"][0]
        assert book["matched_activity"] == ["searched: Astronomy"]
        assert any("searched title: astronomy" in term for term in book["matched_terms"])
        assert "Related to your activity" in book["reason"]
        assert "Astronomy" in book["reason"]

    def test_viewed_book_signal_is_fetched_and_demotes_previously_viewed_item(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Programming"])
        api.http.google_volumes["vol-viewed"] = google_volume(
            "vol-viewed",
            "Python Programming",
            categories=["Programming"],
            description="Introductory Python programming.",
        )
        viewed = api.client.get("/api/v1/resources/books/google_books/vol-viewed")
        assert viewed.status_code == 200, viewed.text

        api.http.google_items = [
            google_volume(
                "vol-viewed",
                "Python Programming",
                categories=["Programming"],
            ),
            google_volume(
                "vol-advanced",
                "Advanced Python Programming",
                categories=["Programming"],
            ),
        ]

        body = api.recommendations(media_type="books", limit=10)

        assert [item["provider_id"] for item in body["books"]] == [
            "vol-advanced",
            "vol-viewed",
        ]
        assert "viewed: Python Programming" in body["basis"]
        assert any(
            item["kind"] == "viewed"
            and item["label"] == "Python Programming"
            and item["provider_id"] == "vol-viewed"
            for item in body["activity"]
        )
        advanced, previously_viewed = body["books"]
        assert advanced["previously_viewed"] is False
        assert previously_viewed["previously_viewed"] is True
        assert previously_viewed["matched_activity"] == ["viewed: Python Programming"]
        assert previously_viewed["score_breakdown"]["viewed_penalty"] == -1.0
        assert "Previously viewed, so ranked lower" in previously_viewed["reason"]
        assert previously_viewed["score"] < advanced["score"]

    def test_viewed_video_signal_and_previously_viewed_flag(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Mathematics"])
        api.http.youtube_video_items["vid-viewed"] = youtube_video_item(
            "vid-viewed",
            "Mathematics Proofs",
            description="Proof techniques for mathematics.",
        )
        viewed = api.client.get("/api/v1/resources/videos/vid-viewed")
        assert viewed.status_code == 200, viewed.text

        api.http.youtube_search_items = [
            youtube_search_item(
                "vid-viewed",
                "Mathematics Proofs",
                description="Proof techniques for mathematics.",
            ),
            youtube_search_item(
                "vid-alternative",
                "Mathematics Problem Solving",
                description="More mathematics practice.",
            ),
        ]

        body = api.recommendations(media_type="videos", limit=10)

        assert [item["provider_id"] for item in body["videos"]] == [
            "vid-alternative",
            "vid-viewed",
        ]
        assert body["activity"][0]["kind"] == "viewed"
        assert body["activity"][0]["resource_type"] == "video"
        assert body["videos"][1]["previously_viewed"] is True
        assert body["videos"][1]["score_breakdown"]["viewed_penalty"] == -1.0
        assert "Previously viewed, so ranked lower" in body["videos"][1]["reason"]


class TestRecurringTopicsAndDiversity:
    def test_recurring_topic_bonus_requires_multiple_distinct_activity_sources(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Science"])
        api.record_search("robotics fundamentals")
        api.record_search("robotics design")
        api.http.google_items = [
            google_volume(
                "vol-robotics",
                "Robotics Handbook",
                categories=["Robotics"],
                description="Building robots.",
            ),
            google_volume(
                "vol-weaving",
                "Underwater Basket Weaving",
                categories=["Crafts"],
                description="Weaving underwater.",
            ),
        ]

        body = api.recommendations(media_type="books", limit=10)

        assert [item["provider_id"] for item in body["books"]] == ["vol-robotics"]
        book = body["books"][0]
        assert book["score_breakdown"]["recurring_topics"] == 0.3
        assert "recurring topic: robotics" in book["matched_terms"]
        assert "Recurring topic in your activity: robotics" in book["reason"]

    def test_duplicate_search_does_not_create_recurring_topic_bonus(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Science"])
        api.record_search("robotics")
        api.record_search("robotics")
        api.http.google_items = [
            google_volume(
                "vol-robotics",
                "Robotics Handbook",
                categories=["Robotics"],
            )
        ]

        body = api.recommendations(media_type="books", limit=10)

        book = body["books"][0]
        assert book["score_breakdown"]["recurring_topics"] == 0
        assert not any("recurring topic" in term for term in book["matched_terms"])
        assert "Recurring topic in your activity" not in book["reason"]
        assert len([item for item in body["activity"] if item["kind"] == "searched"]) == 1

    def test_diversity_penalty_and_deduplication_of_repeated_provider_ids(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Artificial Intelligence"])
        api.http.google_items = [
            google_volume("ml-1", "Artificial Intelligence Guide"),
            google_volume("ml-1", "Duplicate Same Provider Id"),
            google_volume("ml-2", "Artificial Intelligence Guide"),
        ]

        body = api.recommendations(media_type="books", limit=10)

        assert [item["provider_id"] for item in body["books"]] == ["ml-1", "ml-2"]
        assert all(item["title"] != "Duplicate Same Provider Id" for item in body["books"])
        first, second = body["books"]
        assert first["score_breakdown"]["diversity_penalty"] == 0
        assert second["score_breakdown"]["diversity_penalty"] == -0.35
        assert second["score"] == round(second["score_breakdown"]["interests"] - 0.35, 2)
        for item in body["books"]:
            breakdown_total = round(sum(item["score_breakdown"].values()), 2)
            assert item["score"] == breakdown_total


class TestFallbackIsolationAndFailures:
    def test_insufficient_activity_falls_back_to_interest_logic(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Data Science"])
        api.http.google_items = [
            google_volume(
                "vol-data",
                "Data Science Handbook",
                categories=["Data Science"],
            ),
            google_volume("vol-gardening", "Gardening Basics", categories=["Gardening"]),
        ]

        body = api.recommendations(media_type="books")

        assert body["basis"] == ["interest: Data Science"]
        assert body["activity"] == []
        assert [item["provider_id"] for item in body["books"]] == ["vol-data"]
        assert body["books"][0]["matched_interests"] == ["Data Science"]
        assert "Matches your interests: Data Science" in body["books"][0]["reason"]
        assert body["books"][0]["score_breakdown"]["activity"] == 0

    def test_empty_history_and_no_profile_basis_returns_empty_without_calls(
        self, api: PersonalizationApi
    ) -> None:
        api.seed()
        response = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "all"}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["basis"] == []
        assert body["activity"] == []
        assert body["books"] == []
        assert body["videos"] == []
        assert body["message"]
        assert api.http.requests == []

    def test_other_students_activity_never_affects_this_student(
        self, api: PersonalizationApi, other_api: PersonalizationApi
    ) -> None:
        api.seed()
        other_api.seed()
        _save_book(
            other_api,
            "vol-secret",
            "Quantum Mechanics Foundations",
            categories=["Physics"],
        )
        other_api.record_search("quantum field theory")
        other_api.http.google_items = [
            google_volume(
                "vol-quantum-similar",
                "Quantum Mechanics Workbook",
                categories=["Physics"],
            )
        ]

        own_body = api.recommendations(media_type="books")
        assert own_body["basis"] == []
        assert own_body["activity"] == []
        assert own_body["books"] == []

        other_body = other_api.recommendations(media_type="books")
        assert any(label.startswith("saved: ") for label in other_body["basis"])
        assert any(item["provider_id"] == "vol-secret" for item in other_body["activity"])
        assert other_body["activity"]
        assert [item["provider_id"] for item in other_body["books"]] == [
            "vol-quantum-similar"
        ]
        assert own_body != other_body

    def test_provider_failure_loading_viewed_metadata_does_not_break_recommendations(
        self, api: PersonalizationApi
    ) -> None:
        api.seed(interests=["Programming"])
        missing = api.client.post(
            "/api/v1/resources/history",
            json={
                "resource_type": "book",
                "provider": "google_books",
                "provider_id": "missing-volume",
                "action": "viewed",
            },
        )
        assert missing.status_code == 201, missing.text
        api.http.google_items = [
            google_volume("vol-python", "Python Programming", categories=["Programming"])
        ]

        body = api.recommendations(media_type="books")

        assert [item["provider_id"] for item in body["books"]] == ["vol-python"]
        assert body["activity"] == []
        assert body["basis"] == ["interest: Programming"]

    def test_provider_failure_during_search_is_still_safe(
        self, api: PersonalizationApi
    ) -> None:
        import httpx

        api.seed(interests=["Programming"])
        api.http.raw_overrides["/books/v1/volumes"] = httpx.Response(
            503, json={"error": {"message": "unavailable"}}
        )
        response = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "books"}
        )
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "resource_provider_unavailable"
