"""HTTP API tests for Phase 3.1 resources, saved library, history and
personalized recommendations.

External providers are mocked with httpx.MockTransport; no live API keys or
network calls are used.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import AuthenticatedUser
from app.models.resource import ResourceHistory, SavedBook, SavedVideo
from app.services.resources.google_books import GoogleBooksProvider
from app.services.resources.resilience import ProviderHttpPolicy
from tests.conftest import build_client
from tests.resource_helpers import (
    ResourceHttp,
    build_resource_client,
    google_volume,
    open_search_doc,
    open_work,
    seed_profile_with_interests,
    youtube_search_item,
    youtube_video_item,
)


def error_body(response: Any) -> dict[str, Any]:
    return response.json()["error"]


class ResourceApi:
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

    def count(self, model: Any, **filters: Any) -> int:
        with self.factory() as db:
            statement = select(func.count()).select_from(model)
            for key, value in filters.items():
                statement = statement.where(getattr(model, key) == value)
            return int(db.scalar(statement) or 0)

    def count_profile_id(self) -> str:
        from app.models.profile import Profile

        with self.factory() as db:
            profile = db.scalar(select(Profile).where(Profile.user_id == self.user.id))
            assert profile is not None
            return profile.id

    def history_for(self, **filters: Any) -> list[ResourceHistory]:
        with self.factory() as db:
            statement = select(ResourceHistory).order_by(
                ResourceHistory.created_at.asc(), ResourceHistory.id.asc()
            )
            for key, value in filters.items():
                statement = statement.where(getattr(ResourceHistory, key) == value)
            return list(db.scalars(statement).all())


@pytest.fixture()
def resource_http() -> ResourceHttp:
    return ResourceHttp()


@pytest.fixture()
def providers(resource_http: ResourceHttp) -> tuple[Any, Any, Any]:
    return resource_http.providers()


@pytest.fixture()
def api(
    resource_http: ResourceHttp,
    providers: tuple[Any, Any, Any],
    session_factory: sessionmaker[Session],
    student_a: AuthenticatedUser,
) -> ResourceApi:
    google, open_library, youtube = providers
    client = build_resource_client(
        session_factory,
        student_a,
        google_books=google,
        open_library=open_library,
        youtube=youtube,
    )
    return ResourceApi(client, resource_http, session_factory, student_a)


@pytest.fixture()
def other_api(
    api: ResourceApi,
    providers: tuple[Any, Any, Any],
    session_factory: sessionmaker[Session],
    student_b: AuthenticatedUser,
) -> ResourceApi:
    google, open_library, youtube = providers
    client = build_resource_client(
        session_factory,
        student_b,
        google_books=google,
        open_library=open_library,
        youtube=youtube,
    )
    return ResourceApi(client, api.http, session_factory, student_b)


# ---------------------------------------------------------------------------
# Authentication and OpenAPI
# ---------------------------------------------------------------------------


class TestResourcesAuth:
    @pytest.mark.parametrize(
        ("method", "path", "body"),
        [
            ("GET", "/api/v1/resources/books/search?q=python", None),
            ("GET", "/api/v1/resources/books/google_books/vol1", None),
            (
                "POST",
                "/api/v1/resources/books/saved",
                {"provider": "google_books", "provider_id": "vol1"},
            ),
            ("DELETE", "/api/v1/resources/books/saved/some-id", None),
            ("GET", "/api/v1/resources/videos/search?q=python", None),
            ("GET", "/api/v1/resources/videos/vid123", None),
            ("POST", "/api/v1/resources/videos/saved", {"video_id": "vid123"}),
            ("DELETE", "/api/v1/resources/videos/saved/some-id", None),
            ("GET", "/api/v1/resources/saved", None),
            ("GET", "/api/v1/resources/recommendations", None),
            ("GET", "/api/v1/resources/history", None),
            (
                "POST",
                "/api/v1/resources/history",
                {
                    "resource_type": "book",
                    "provider": "google_books",
                    "provider_id": "vol1",
                    "action": "viewed",
                },
            ),
        ],
    )
    def test_every_resource_endpoint_requires_authentication(
        self,
        anonymous_client: TestClient,
        method: str,
        path: str,
        body: dict[str, Any] | None,
    ) -> None:
        response = anonymous_client.request(method, path, json=body)
        assert response.status_code == 401
        assert error_body(response)["code"] == "not_authenticated"

    def test_openapi_lists_resource_routes(self) -> None:
        from app.main import create_app

        schema = create_app().openapi()
        paths = schema["paths"]
        for path in [
            "/api/v1/resources/books/search",
            "/api/v1/resources/books/{provider}/{book_id}",
            "/api/v1/resources/books/saved",
            "/api/v1/resources/books/saved/{saved_id}",
            "/api/v1/resources/videos/search",
            "/api/v1/resources/videos/{video_id}",
            "/api/v1/resources/videos/saved",
            "/api/v1/resources/videos/saved/{saved_id}",
            "/api/v1/resources/saved",
            "/api/v1/resources/recommendations",
            "/api/v1/resources/history",
        ]:
            assert path in paths


# ---------------------------------------------------------------------------
# Book discovery API
# ---------------------------------------------------------------------------


class TestBookDiscoveryApi:
    def test_google_books_search_returns_attribution_pagination_and_history(
        self, api: ResourceApi, other_api: ResourceApi
    ) -> None:
        api.http.google_items = [
            google_volume(f"filler-{index}", f"Filler {index}") for index in range(10)
        ] + [
            google_volume(
                "vol1",
                "Python Programming",
                authors=["Ada Lovelace"],
                description="A guide.",
                categories=["Programming"],
            )
        ]
        api.http.google_total_items = 25

        response = api.client.get(
            "/api/v1/resources/books/search",
            params={"q": "  python   programming ", "limit": 10, "offset": 10},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["query"] == "python programming"
        assert body["provider"] == "google_books"
        assert body["provider_name"] == "Google Books"
        assert body["attribution"] == "Google Books API"
        assert body["total"] == 25
        assert body["limit"] == 10
        assert body["offset"] == 10
        assert body["next_offset"] == 20
        assert body["items"][0]["title"] == "Python Programming"
        assert body["items"][0]["authors"] == ["Ada Lovelace"]
        assert body["items"][0]["attribution"] == "Google Books API"
        assert api.http.requests[0].url.params["startIndex"] == "10"

        history = api.client.get(
            "/api/v1/resources/history",
            params={"resource_type": "book", "action": "searched"},
        ).json()
        assert history["total"] == 1
        assert history["items"][0]["query"] == "python programming"
        assert history["items"][0]["provider"] == "google_books"
        assert history["items"][0]["provider_id"] is None

        # Another student's history stays empty.
        other_history = other_api.client.get("/api/v1/resources/history").json()
        assert other_history["total"] == 0

    def test_google_books_api_key_is_sent_upstream_but_not_exposed(
        self,
        resource_http: ResourceHttp,
        providers: tuple[Any, Any, Any],
        session_factory: sessionmaker[Session],
        student_a: AuthenticatedUser,
    ) -> None:
        _, open_library, youtube = providers
        resource_http.google_items = [
            google_volume("vol-key", "Server Side Metadata", authors=["Ada Lovelace"])
        ]
        resource_http.google_total_items = 1
        google = GoogleBooksProvider(
            api_key="test-google-books-key",
            timeout_seconds=5.0,
            client=resource_http.client(),
            policy=ProviderHttpPolicy(max_retries=0, quota_cooldown_seconds=0),
        )
        client = build_resource_client(
            session_factory,
            student_a,
            google_books=google,
            open_library=open_library,
            youtube=youtube,
        )

        response = client.get(
            "/api/v1/resources/books/search", params={"q": "server side metadata"}
        )

        assert response.status_code == 200
        body = response.json()
        assert body["provider"] == "google_books"
        assert body["provider_name"] == "Google Books"
        assert body["attribution"] == "Google Books API"
        assert body["items"][0]["attribution"] == "Google Books API"
        google_requests = [
            request
            for request in resource_http.requests
            if "/books/v1/volumes" in request.url.path
        ]
        assert google_requests[0].url.params["key"] == "test-google-books-key"
        assert "test-google-books-key" not in response.text

    def test_open_library_search_alternative(self, api: ResourceApi) -> None:
        api.http.open_docs = [
            open_search_doc(
                "/works/OL1W",
                "Algorithms",
                authors=["Robert Sedgewick"],
                subjects=["Computer science"],
                cover_id=99,
            )
        ]
        api.http.open_total = 1

        response = api.client.get(
            "/api/v1/resources/books/search",
            params={"q": "algorithms", "provider": "open_library", "limit": 5},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["provider"] == "open_library"
        assert body["provider_name"] == "Open Library"
        assert body["attribution"] == "Open Library API"
        assert body["total"] == 1
        assert body["next_offset"] is None
        assert body["items"][0]["provider_id"] == "works/OL1W"
        assert body["items"][0]["cover_url"] == "https://covers.openlibrary.org/b/id/99-M.jpg"
        assert body["items"][0]["attribution"] == "Open Library API"

    def test_search_validation_errors(self, api: ResourceApi) -> None:
        blank = api.client.get("/api/v1/resources/books/search", params={"q": "   "})
        assert blank.status_code == 422
        assert error_body(blank)["code"] == "invalid_resource_query"

        missing = api.client.get("/api/v1/resources/books/search")
        assert missing.status_code == 422
        assert error_body(missing)["code"] == "validation_error"

        bad_provider = api.client.get(
            "/api/v1/resources/books/search",
            params={"q": "python", "provider": "amazon"},
        )
        assert bad_provider.status_code == 422

        bad_limit = api.client.get(
            "/api/v1/resources/books/search", params={"q": "python", "limit": 41}
        )
        assert bad_limit.status_code == 422
        assert api.http.requests == []

    def test_book_detail_records_viewed_history(self, api: ResourceApi) -> None:
        api.http.google_volumes["vol1"] = google_volume(
            "vol1", "Clean Code", authors=["Robert Martin"]
        )
        response = api.client.get("/api/v1/resources/books/google_books/vol1")
        assert response.status_code == 200
        body = response.json()
        assert body["provider_id"] == "vol1"
        assert body["title"] == "Clean Code"
        assert body["attribution"] == "Google Books API"

        history = api.history_for(action="viewed")
        assert len(history) == 1
        assert history[0].provider_id == "vol1"
        assert history[0].resource_type == "book"

    def test_open_library_detail_with_slash_key(self, api: ResourceApi) -> None:
        api.http.open_works["works/OL7W"] = open_work(
            "/works/OL7W",
            "Open Textbook",
            authors=[{"name": "Author Name"}],
            description="Real description.",
            covers=[42],
            publishers=["Open Press"],
            publish_date="2021",
            languages=[{"key": "/languages/eng"}],
        )
        response = api.client.get(
            "/api/v1/resources/books/open_library/works/OL7W"
        )
        assert response.status_code == 200
        body = response.json()
        assert body["provider_id"] == "works/OL7W"
        assert body["title"] == "Open Textbook"
        assert body["authors"] == ["Author Name"]
        assert body["description"] == "Real description."
        assert body["cover_url"] == "https://covers.openlibrary.org/b/id/42-M.jpg"

    def test_book_detail_missing_and_upstream_failures(self, api: ResourceApi) -> None:
        missing = api.client.get("/api/v1/resources/books/google_books/missing")
        assert missing.status_code == 404
        assert error_body(missing)["code"] == "resource_not_found"

        api.http.raw_overrides["/books/v1/volumes/vol500"] = httpx.Response(
            500, json={"error": {"message": "boom"}}
        )
        unavailable = api.client.get("/api/v1/resources/books/google_books/vol500")
        assert unavailable.status_code == 502
        assert error_body(unavailable)["code"] == "resource_provider_unavailable"

        api.http.raw_overrides["/books/v1/volumes/vol429"] = httpx.Response(
            429, json={"error": {"message": "quota"}}
        )
        limited = api.client.get("/api/v1/resources/books/google_books/vol429")
        assert limited.status_code == 429
        assert error_body(limited)["code"] == "resource_provider_rate_limited"

        api.http.raw_overrides["/books/v1/volumes/vol401"] = httpx.Response(
            401, json={"error": {"message": "unauthorized"}}
        )
        auth = api.client.get("/api/v1/resources/books/google_books/vol401")
        assert auth.status_code == 503
        assert error_body(auth)["code"] == "resource_provider_authentication_failed"

        api.http.raw_overrides["/books/v1/volumes/volbad"] = httpx.Response(
            200, content=b"not-json"
        )
        invalid = api.client.get("/api/v1/resources/books/google_books/volbad")
        assert invalid.status_code == 502
        assert error_body(invalid)["code"] == "resource_provider_invalid_response"

        api.http.error_overrides["/books/v1/volumes/voltimeout"] = httpx.ReadTimeout(
            "slow"
        )
        timeout = api.client.get("/api/v1/resources/books/google_books/voltimeout")
        assert timeout.status_code == 504
        assert error_body(timeout)["code"] == "resource_provider_timeout"

        # No fake success/history was recorded for failed lookups.
        assert api.history_for(action="viewed") == []

    def test_search_failure_is_safe_and_records_no_history(self, api: ResourceApi) -> None:
        api.http.raw_overrides["/books/v1/volumes"] = httpx.Response(
            500, json={"error": {"message": "secret upstream detail"}}
        )
        response = api.client.get(
            "/api/v1/resources/books/search", params={"q": "python"}
        )
        assert response.status_code == 502
        assert error_body(response)["code"] == "resource_provider_unavailable"
        assert "secret upstream detail" not in response.text
        assert "Traceback" not in response.text
        assert api.history_for(action="searched") == []

    def test_google_books_rate_limit_falls_back_to_open_library_search(
        self, api: ResourceApi
    ) -> None:
        api.http.raw_overrides["/books/v1/volumes"] = httpx.Response(
            429,
            json={
                "error": {
                    "errors": [{"reason": "rateLimitExceeded"}],
                    "message": "Quota exceeded",
                }
            },
        )
        api.http.open_docs = [
            open_search_doc(
                "/works/OL1W",
                "Python Programming",
                authors=["Ada Lovelace"],
                subjects=["Programming"],
            )
        ]
        api.http.open_total = 1

        response = api.client.get(
            "/api/v1/resources/books/search",
            params={"q": "python", "provider": "google_books"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["provider"] == "open_library"
        assert body["provider_name"] == "Open Library"
        assert body["attribution"] == "Open Library API"
        assert body["fallback_from"] == "google_books"
        assert body["fallback_reason"] == "quota_or_rate_limit"
        assert body["items"][0]["provider"] == "open_library"
        assert body["items"][0]["attribution"] == "Open Library API"
        assert api.history_for(action="searched")[0].provider == "open_library"

    def test_google_books_timeout_falls_back_to_open_library_search(
        self, api: ResourceApi
    ) -> None:
        api.http.error_overrides["/books/v1/volumes"] = httpx.ReadTimeout("slow")
        api.http.open_docs = [
            open_search_doc(
                "/works/OL20W",
                "Python Timeout Fallback",
                authors=["Ada Lovelace"],
                subjects=["Programming"],
            )
        ]
        api.http.open_total = 1

        response = api.client.get(
            "/api/v1/resources/books/search",
            params={"q": "python timeout", "provider": "google_books"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["provider"] == "open_library"
        assert body["provider_name"] == "Open Library"
        assert body["attribution"] == "Open Library API"
        assert body["fallback_from"] == "google_books"
        assert body["fallback_reason"] == "timeout"
        assert body["items"][0]["provider"] == "open_library"
        assert body["items"][0]["attribution"] == "Open Library API"
        assert api.history_for(action="searched")[0].provider == "open_library"

    def test_google_books_auth_failure_falls_back_for_detail_and_saved_book(
        self, api: ResourceApi
    ) -> None:
        api.http.raw_overrides["/books/v1/volumes"] = httpx.Response(
            403,
            json={"error": {"errors": [{"reason": "keyInvalid"}]}},
        )
        api.http.open_works["works/OL8W"] = open_work(
            "/works/OL8W", "Fallback Textbook", authors=[{"name": "Open Author"}]
        )

        detail = api.client.get(
            "/api/v1/resources/books/google_books/works/OL8W"
        )
        assert detail.status_code == 200
        book = detail.json()
        assert book["provider"] == "open_library"
        assert book["provider_id"] == "works/OL8W"
        assert book["attribution"] == "Open Library API"

        saved = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "works/OL8W"},
        )
        assert saved.status_code == 201
        saved_body = saved.json()
        assert saved_body["provider"] == "open_library"
        assert saved_body["provider_id"] == "works/OL8W"
        assert saved_body["attribution"] == "Open Library"
        assert api.count(SavedBook) == 1
        assert api.history_for(action="viewed")[0].provider == "open_library"
        assert api.history_for(action="saved")[0].provider == "open_library"


# ---------------------------------------------------------------------------
# Saved books API
# ---------------------------------------------------------------------------


class TestSavedBooksApi:
    def test_save_list_and_unsave_book(self, api: ResourceApi) -> None:
        api.http.google_volumes["vol1"] = google_volume(
            "vol1",
            "Python Programming",
            authors=["Ada Lovelace"],
            description="A guide.",
            categories=["Programming"],
            isbn_13="9780123456789",
            thumbnail="https://books.example/cover.jpg",
        )
        saved = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "vol1"},
        )
        assert saved.status_code == 201
        body = saved.json()
        assert body["resource_type"] == "book"
        assert body["provider"] == "google_books"
        assert body["provider_id"] == "vol1"
        assert body["title"] == "Python Programming"
        assert body["authors"] == ["Ada Lovelace"]
        assert body["isbn_13"] == "9780123456789"
        assert body["attribution"] == "Google Books"
        saved_id = body["id"]
        assert api.count(SavedBook, profile_id=api.count_profile_id()) == 1
        assert len(api.history_for(action="saved")) == 1
        assert api.history_for(action="saved")[0].provider_id == "vol1"

        listed = api.client.get("/api/v1/resources/saved")
        assert listed.status_code == 200
        listing = listed.json()
        assert listing["total"] == 1
        assert listing["limit"] == 20
        assert listing["offset"] == 0
        assert listing["items"][0]["id"] == saved_id
        assert listing["items"][0]["resource_type"] == "book"
        assert listing["items"][0]["title"] == "Python Programming"

        filtered = api.client.get(
            "/api/v1/resources/saved", params={"resource_type": "video"}
        ).json()
        assert filtered["total"] == 0

        removed = api.client.delete(f"/api/v1/resources/books/saved/{saved_id}")
        assert removed.status_code == 204
        assert api.count(SavedBook) == 0
        history = api.history_for(action="unsaved")
        assert len(history) == 1
        assert history[0].provider_id == "vol1"

        again = api.client.delete(f"/api/v1/resources/books/saved/{saved_id}")
        assert again.status_code == 404
        assert error_body(again)["code"] == "saved_resource_not_found"

    def test_duplicate_save_is_rejected(self, api: ResourceApi) -> None:
        api.http.google_volumes["vol1"] = google_volume("vol1", "Duplicate Test")
        payload = {"provider": "google_books", "provider_id": "vol1"}
        first = api.client.post("/api/v1/resources/books/saved", json=payload)
        assert first.status_code == 201
        second = api.client.post("/api/v1/resources/books/saved", json=payload)
        assert second.status_code == 409
        assert error_body(second)["code"] == "resource_already_saved"
        assert api.count(SavedBook) == 1
        assert len(api.history_for(action="saved")) == 1

    def test_save_failure_stores_nothing(self, api: ResourceApi) -> None:
        missing = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "missing"},
        )
        assert missing.status_code == 404
        assert error_body(missing)["code"] == "resource_not_found"
        assert api.count(SavedBook) == 0
        assert api.history_for(action="saved") == []

        api.http.raw_overrides["/books/v1/volumes/vol500"] = httpx.Response(
            500, json={"error": {"message": "boom"}}
        )
        failed = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "vol500"},
        )
        assert failed.status_code == 502
        assert api.count(SavedBook) == 0
        assert api.history_for(action="saved") == []

    def test_save_preserves_missing_metadata_as_empty_or_null(self, api: ResourceApi) -> None:
        api.http.google_volumes["min"] = {"id": "min", "volumeInfo": {"title": "Minimal"}}
        response = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "min"},
        )
        assert response.status_code == 201
        body = response.json()
        assert body["title"] == "Minimal"
        assert body["authors"] == []
        assert body["subjects"] == []
        assert body["description"] is None
        assert body["isbn_10"] is None
        assert body["isbn_13"] is None
        assert body["cover_url"] is None
        assert body["publisher"] is None
        assert body["published_date"] is None

    def test_saved_books_are_isolated_between_students(
        self, api: ResourceApi, other_api: ResourceApi
    ) -> None:
        api.http.google_volumes["vol1"] = google_volume("vol1", "Private Book")
        saved = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "vol1"},
        ).json()
        saved_id = saved["id"]

        assert other_api.client.get("/api/v1/resources/saved").json()["total"] == 0
        assert other_api.client.get("/api/v1/resources/history").json()["total"] == 0
        foreign_delete = other_api.client.delete(
            f"/api/v1/resources/books/saved/{saved_id}"
        )
        assert foreign_delete.status_code == 404
        assert error_body(foreign_delete)["code"] == "saved_resource_not_found"
        assert api.count(SavedBook) == 1

        # Unrelated missing id returns the same 404 shape.
        nonexistent = other_api.client.delete(
            "/api/v1/resources/books/saved/does-not-exist"
        )
        assert nonexistent.status_code == 404
        assert error_body(nonexistent)["code"] == "saved_resource_not_found"

    def test_save_validation(self, api: ResourceApi) -> None:
        bad_provider = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "open_library_typo", "provider_id": "x"},
        )
        assert bad_provider.status_code == 422
        blank_id = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "   "},
        )
        assert blank_id.status_code == 422


# ---------------------------------------------------------------------------
# Video discovery and saved videos API
# ---------------------------------------------------------------------------


class TestVideoApi:
    def test_youtube_unconfigured_returns_503_but_books_still_work(
        self,
        resource_http: ResourceHttp,
        providers: tuple[Any, Any, Any],
        session_factory: sessionmaker[Session],
        student_a: AuthenticatedUser,
    ) -> None:
        google, open_library, _ = providers
        client = build_resource_client(
            session_factory,
            student_a,
            google_books=google,
            open_library=open_library,
            youtube=None,
        )
        seed_profile_with_interests(
            session_factory(), student_a.id, interests=["Programming"]
        )

        for response in (
            client.get("/api/v1/resources/videos/search", params={"q": "python"}),
            client.get("/api/v1/resources/videos/vid123"),
            client.post("/api/v1/resources/videos/saved", json={"video_id": "vid123"}),
            client.get(
                "/api/v1/resources/recommendations", params={"media_type": "videos"}
            ),
            client.get("/api/v1/resources/recommendations", params={"media_type": "all"}),
        ):
            assert response.status_code == 503
            assert error_body(response)["code"] == "youtube_not_configured"

        resource_http.google_items = [
            google_volume("vol1", "Python Programming", categories=["Programming"])
        ]
        books_recs = client.get(
            "/api/v1/resources/recommendations", params={"media_type": "books"}
        )
        assert books_recs.status_code == 200
        assert books_recs.json()["books"][0]["provider_id"] == "vol1"

    def test_video_search_returns_metadata_pagination_and_history(
        self, api: ResourceApi
    ) -> None:
        api.http.youtube_search_items = [
            youtube_search_item(
                "vid001",
                "Python Basics",
                description="Programming lesson",
                channel_title="Code School",
                published_at="2024-01-15T10:00:00Z",
            )
        ]
        api.http.youtube_video_items["vid001"] = youtube_video_item(
            "vid001", "Python Basics", duration="PT1H2M3S"
        )
        api.http.youtube_next_page_token = "NEXT"
        api.http.youtube_total_results = 42

        response = api.client.get(
            "/api/v1/resources/videos/search",
            params={"q": "python", "limit": 10, "page_token": "PAGE1"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["query"] == "python"
        assert body["provider"] == "youtube"
        assert body["provider_name"] == "YouTube"
        assert body["attribution"] == "YouTube Data API v3"
        assert body["total"] == 42
        assert body["page_token"] == "PAGE1"
        assert body["next_page_token"] == "NEXT"
        video = body["items"][0]
        assert video["provider_id"] == "vid001"
        assert video["title"] == "Python Basics"
        assert video["channel_title"] == "Code School"
        assert video["channel_url"] == "https://www.youtube.com/channel/UC123"
        assert video["thumbnail_url"] == "https://i.ytimg.com/vi/abc/high.jpg"
        assert video["published_at"].startswith("2024-01-15T10:00:00")
        assert video["duration_iso8601"] == "PT1H2M3S"
        assert video["duration_seconds"] == 3723
        assert video["video_url"] == "https://www.youtube.com/watch?v=vid001"
        assert video["attribution"] == "YouTube Data API v3"
        # The API key was sent upstream but is never exposed to the client.
        assert api.http.requests[0].url.params["key"] == "test-key"
        assert "test-key" not in response.text

        history = api.history_for(action="searched", resource_type="video")
        assert len(history) == 1
        assert history[0].provider == "youtube"
        assert history[0].query == "python"

    def test_video_detail_records_viewed_and_handles_not_found(
        self, api: ResourceApi
    ) -> None:
        api.http.youtube_video_items["vid123"] = youtube_video_item(
            "vid123", "Linear Algebra", duration="PT12M30S"
        )
        response = api.client.get("/api/v1/resources/videos/vid123")
        assert response.status_code == 200
        body = response.json()
        assert body["provider_id"] == "vid123"
        assert body["title"] == "Linear Algebra"
        assert body["duration_seconds"] == 750
        assert len(api.history_for(action="viewed", resource_type="video")) == 1

        missing = api.client.get("/api/v1/resources/videos/missing")
        assert missing.status_code == 404
        assert error_body(missing)["code"] == "resource_not_found"

        invalid_id = api.client.get("/api/v1/resources/videos/bad.id")
        assert invalid_id.status_code == 422

    def test_video_upstream_errors_do_not_leak_key(self, api: ResourceApi) -> None:
        cases = [
            (
                429,
                {"error": {"errors": [{"reason": "quotaExceeded"}]}},
                429,
                "resource_provider_rate_limited",
            ),
            (
                403,
                {"error": {"errors": [{"reason": "keyInvalid"}]}},
                503,
                "resource_provider_authentication_failed",
            ),
            (500, {"error": {"message": "boom"}}, 502, "resource_provider_unavailable"),
        ]
        for status, payload, expected_status, expected_code in cases:
            api.http.raw_overrides["/youtube/v3/search"] = httpx.Response(
                status, json=payload
            )
            response = api.client.get(
                "/api/v1/resources/videos/search", params={"q": "python"}
            )
            assert response.status_code == expected_status
            assert error_body(response)["code"] == expected_code
            assert "test-key" not in response.text

        api.http.raw_overrides["/youtube/v3/search"] = httpx.Response(
            200, content=b"not-json"
        )
        invalid = api.client.get(
            "/api/v1/resources/videos/search", params={"q": "python"}
        )
        assert invalid.status_code == 502
        assert error_body(invalid)["code"] == "resource_provider_invalid_response"

    def test_save_list_duplicate_and_unsave_video(
        self, api: ResourceApi, other_api: ResourceApi
    ) -> None:
        api.http.youtube_video_items["vid123"] = youtube_video_item(
            "vid123",
            "Linear Algebra",
            duration="PT12M30S",
            channel_title="Math Channel",
        )
        payload = {"video_id": "vid123"}
        saved = api.client.post("/api/v1/resources/videos/saved", json=payload)
        assert saved.status_code == 201
        body = saved.json()
        assert body["resource_type"] == "video"
        assert body["provider"] == "youtube"
        assert body["provider_id"] == "vid123"
        assert body["title"] == "Linear Algebra"
        assert body["duration_seconds"] == 750
        assert body["attribution"] == "YouTube"
        saved_id = body["id"]

        duplicate = api.client.post("/api/v1/resources/videos/saved", json=payload)
        assert duplicate.status_code == 409
        assert error_body(duplicate)["code"] == "resource_already_saved"
        assert api.count(SavedVideo) == 1
        assert len(api.history_for(action="saved", resource_type="video")) == 1

        listing = api.client.get(
            "/api/v1/resources/saved", params={"resource_type": "video"}
        ).json()
        assert listing["total"] == 1
        assert listing["items"][0]["id"] == saved_id

        assert other_api.client.get("/api/v1/resources/saved").json()["total"] == 0
        foreign = other_api.client.delete(
            f"/api/v1/resources/videos/saved/{saved_id}"
        )
        assert foreign.status_code == 404
        assert error_body(foreign)["code"] == "saved_resource_not_found"

        removed = api.client.delete(f"/api/v1/resources/videos/saved/{saved_id}")
        assert removed.status_code == 204
        assert api.count(SavedVideo) == 0
        assert len(api.history_for(action="unsaved", resource_type="video")) == 1

    def test_save_video_failure_and_validation(self, api: ResourceApi) -> None:
        missing = api.client.post(
            "/api/v1/resources/videos/saved", json={"video_id": "missing"}
        )
        assert missing.status_code == 404
        assert api.count(SavedVideo) == 0
        assert api.history_for(action="saved") == []

        invalid = api.client.post(
            "/api/v1/resources/videos/saved", json={"video_id": "bad id!"}
        )
        assert invalid.status_code == 422

    def test_saved_list_combines_books_and_videos_newest_first(
        self, api: ResourceApi
    ) -> None:
        api.http.google_volumes["vol1"] = google_volume("vol1", "Book One")
        api.http.youtube_video_items["vid1"] = youtube_video_item("vid1", "Video One")
        book = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "vol1"},
        )
        video = api.client.post(
            "/api/v1/resources/videos/saved", json={"video_id": "vid1"}
        )
        assert book.status_code == 201
        assert video.status_code == 201

        listing = api.client.get("/api/v1/resources/saved").json()
        assert listing["total"] == 2
        assert {item["resource_type"] for item in listing["items"]} == {"book", "video"}
        page = api.client.get(
            "/api/v1/resources/saved", params={"limit": 1, "offset": 1}
        ).json()
        assert page["total"] == 2
        assert len(page["items"]) == 1
        assert page["limit"] == 1
        assert page["offset"] == 1


# ---------------------------------------------------------------------------
# Personalized recommendations API
# ---------------------------------------------------------------------------


class TestRecommendationsApi:
    def _seed_profile(
        self,
        api: ResourceApi,
        *,
        interests: list[str] | None = None,
        programme: str | None = None,
    ) -> None:
        with api.factory() as db:
            seed_profile_with_interests(
                db, api.user.id, interests=interests, programme=programme
            )

    def test_recommendations_rank_by_profile_interests_and_metadata(
        self, api: ResourceApi
    ) -> None:
        self._seed_profile(
            api,
            interests=["Programming", "Data Science"],
            programme="BSc Computer Science",
        )
        api.http.google_items = [
            google_volume(
                "vol-python",
                "Python Programming",
                authors=["Ada Lovelace"],
                description="Learn Python programming.",
                categories=["Programming"],
            ),
            google_volume(
                "vol-data",
                "Data Science Handbook",
                description="Statistics and data science.",
                categories=["Data Science"],
            ),
            google_volume(
                "vol-garden",
                "Gardening Basics",
                description="Plants and soil.",
                categories=["Gardening"],
            ),
        ]
        api.http.youtube_search_items = [
            youtube_search_item(
                "vid-python",
                "Python Tutorial",
                description="Programming basics",
                channel_title="Code School",
            ),
            youtube_search_item(
                "vid-cook",
                "Cooking Lesson",
                description="Kitchen skills",
                channel_title="Chef",
            ),
        ]
        api.http.youtube_video_items["vid-python"] = youtube_video_item(
            "vid-python", "Python Tutorial", duration="PT5M"
        )
        api.http.youtube_video_items["vid-cook"] = youtube_video_item(
            "vid-cook", "Cooking Lesson", duration="PT7M"
        )

        response = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "all", "limit": 10}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["media_type"] == "all"
        assert body["limit"] == 10
        assert body["interests"] == ["Data Science", "Programming"]
        assert body["basis"] == [
            "interest: Data Science",
            "interest: Programming",
        ]
        book_ids = [item["provider_id"] for item in body["books"]]
        assert set(book_ids) == {"vol-python", "vol-data"}
        assert "vol-garden" not in book_ids
        scores = [item["score"] for item in body["books"]]
        assert scores == sorted(scores, reverse=True)
        data_book = next(item for item in body["books"] if item["provider_id"] == "vol-data")
        python_book = next(item for item in body["books"] if item["provider_id"] == "vol-python")
        assert data_book["score"] > python_book["score"]
        assert "Data Science" in data_book["matched_interests"]
        assert data_book["matched_terms"]
        assert "Matches your interests" in data_book["reason"]
        assert data_book["attribution"] == "Google Books API"
        assert python_book["matched_interests"] == ["Programming"]

        video_ids = [item["provider_id"] for item in body["videos"]]
        assert video_ids == ["vid-python"]
        video = body["videos"][0]
        assert video["score"] > 0
        assert "Programming" in video["matched_interests"]
        assert "Matches your interests" in video["reason"]
        assert video["duration_seconds"] == 300
        assert video["attribution"] == "YouTube Data API v3"

        # Recommendations are derived from real profile data only; no history
        # rows are invented by the recommendation call itself.
        assert api.history_for() == []

    def test_recommendations_respect_limit_and_media_type(
        self, api: ResourceApi
    ) -> None:
        self._seed_profile(api, interests=["Programming"])
        api.http.google_items = [
            google_volume("vol1", "Python Programming"),
            google_volume("vol2", "Programming Patterns"),
        ]
        api.http.youtube_search_items = [
            youtube_search_item("vid1", "Programming Video")
        ]
        api.http.youtube_video_items["vid1"] = youtube_video_item(
            "vid1", "Programming Video"
        )

        books_only = api.client.get(
            "/api/v1/resources/recommendations",
            params={"media_type": "books", "limit": 1},
        )
        assert books_only.status_code == 200
        body = books_only.json()
        assert len(body["books"]) == 1
        assert body["videos"] == []
        # Books-only recommendations do not call YouTube.
        assert not any("/youtube/v3" in request.url.path for request in api.http.requests)

        videos_only = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "videos"}
        )
        assert videos_only.status_code == 200
        video_body = videos_only.json()
        assert video_body["books"] == []
        assert [item["provider_id"] for item in video_body["videos"]] == ["vid1"]

    def test_recommendations_use_programme_when_no_interests(
        self, api: ResourceApi
    ) -> None:
        self._seed_profile(api, interests=[], programme="Marine Biology")
        api.http.google_items = [
            google_volume(
                "vol-marine",
                "Marine Biology Basics",
                description="Ocean life.",
                categories=["Biology"],
            )
        ]
        response = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "books"}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["interests"] == []
        assert body["basis"] == ["programme: Marine Biology"]
        assert len(body["books"]) == 1
        book = body["books"][0]
        assert book["matched_interests"] == []
        assert "Matches your programme" in book["reason"]

    def test_recommendations_without_profile_basis_return_empty_without_calls(
        self, api: ResourceApi
    ) -> None:
        response = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "books"}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["basis"] == []
        assert body["interests"] == []
        assert body["books"] == []
        assert body["videos"] == []
        assert "interests" in body["message"]
        assert api.http.requests == []

    def test_recommendations_open_library_choice_and_filtering(
        self, api: ResourceApi
    ) -> None:
        self._seed_profile(api, interests=["Mathematics"])
        api.http.open_docs = [
            open_search_doc(
                "/works/OL1W",
                "Mathematics for Students",
                subjects=["Mathematics"],
            ),
            open_search_doc(
                "/works/OL2W",
                "Poetry Collection",
                subjects=["Poetry"],
            ),
        ]
        response = api.client.get(
            "/api/v1/resources/recommendations",
            params={"media_type": "books", "book_provider": "open_library"},
        )
        assert response.status_code == 200
        body = response.json()
        assert [item["provider"] for item in body["books"]] == ["open_library"]
        assert [item["provider_id"] for item in body["books"]] == ["works/OL1W"]

    def test_recommendation_provider_failure_is_safe(self, api: ResourceApi) -> None:
        self._seed_profile(api, interests=["Programming"])
        api.http.raw_overrides["/books/v1/volumes"] = httpx.Response(
            500, json={"error": {"message": "boom"}}
        )
        response = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "books"}
        )
        assert response.status_code == 502
        assert error_body(response)["code"] == "resource_provider_unavailable"

    def test_recommendations_fall_back_to_open_library_without_repeated_google_calls(
        self, api: ResourceApi
    ) -> None:
        self._seed_profile(api, interests=["Programming", "Mathematics"])
        api.http.raw_overrides["/books/v1/volumes"] = httpx.Response(
            429,
            json={
                "error": {
                    "errors": [{"reason": "rateLimitExceeded"}],
                    "message": "Quota exceeded",
                }
            },
        )
        api.http.open_docs = [
            open_search_doc(
                "/works/OL10W", "Python Programming", subjects=["Programming"]
            ),
            open_search_doc(
                "/works/OL11W", "Advanced Mathematics", subjects=["Mathematics"]
            ),
        ]
        api.http.open_total = 2

        response = api.client.get(
            "/api/v1/resources/recommendations",
            params={"media_type": "books", "limit": 5},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["fallback_from"] == "google_books"
        assert body["fallback_reason"] == "quota_or_rate_limit"
        assert body["books"]
        assert all(book["provider"] == "open_library" for book in body["books"])
        assert all(
            book["attribution"] == "Open Library API" for book in body["books"]
        )
        google_requests = [
            request
            for request in api.http.requests
            if "/books/v1/volumes" in request.url.path
        ]
        assert len(google_requests) == 1

    def test_recommendations_rate_limit(self, api: ResourceApi) -> None:
        self._seed_profile(api, interests=["Programming"])
        api.http.google_items = [
            google_volume("vol1", "Python Programming")
        ]
        for index in range(20):
            response = api.client.get(
                "/api/v1/resources/recommendations", params={"media_type": "books"}
            )
            assert response.status_code == 200, (index, response.text)
        blocked = api.client.get(
            "/api/v1/resources/recommendations", params={"media_type": "books"}
        )
        assert blocked.status_code == 429
        assert error_body(blocked)["code"] == "rate_limited"


# ---------------------------------------------------------------------------
# History API
# ---------------------------------------------------------------------------


class TestHistoryApi:
    def test_record_list_filter_and_paginate_history(
        self, api: ResourceApi, other_api: ResourceApi
    ) -> None:
        first = api.client.post(
            "/api/v1/resources/history",
            json={
                "resource_type": "book",
                "provider": "google_books",
                "action": "searched",
                "query": "python",
            },
        )
        assert first.status_code == 201
        assert first.json()["action"] == "searched"
        assert first.json()["query"] == "python"
        assert first.json()["provider_id"] is None

        second = api.client.post(
            "/api/v1/resources/history",
            json={
                "resource_type": "video",
                "provider": "youtube",
                "provider_id": "vid123",
                "action": "viewed",
            },
        )
        assert second.status_code == 201
        assert second.json()["provider_id"] == "vid123"

        listing = api.client.get("/api/v1/resources/history").json()
        assert listing["total"] == 2
        assert {item["action"] for item in listing["items"]} == {"searched", "viewed"}

        books = api.client.get(
            "/api/v1/resources/history", params={"resource_type": "book"}
        ).json()
        assert books["total"] == 1
        assert books["items"][0]["query"] == "python"

        viewed = api.client.get(
            "/api/v1/resources/history", params={"action": "viewed"}
        ).json()
        assert viewed["total"] == 1
        assert viewed["items"][0]["provider_id"] == "vid123"

        page = api.client.get(
            "/api/v1/resources/history", params={"limit": 1, "offset": 1}
        ).json()
        assert page["total"] == 2
        assert len(page["items"]) == 1
        assert page["limit"] == 1
        assert page["offset"] == 1

        # Another student sees none of this history.
        assert other_api.client.get("/api/v1/resources/history").json()["total"] == 0

    @pytest.mark.parametrize(
        "payload",
        [
            {
                "resource_type": "book",
                "provider": "google_books",
                "action": "viewed",
            },
            {
                "resource_type": "book",
                "provider": "google_books",
                "action": "searched",
            },
            {
                "resource_type": "book",
                "provider": "youtube",
                "provider_id": "vid1",
                "action": "viewed",
            },
            {
                "resource_type": "video",
                "provider": "google_books",
                "provider_id": "vol1",
                "action": "viewed",
            },
            {
                "resource_type": "book",
                "provider": "google_books",
                "provider_id": "vol1",
                "action": "saved",
            },
            {
                "resource_type": "book",
                "provider": "   ",
                "action": "searched",
                "query": "x",
            },
            {
                "resource_type": "book",
                "provider": "google_books",
                "action": "searched",
                "query": "   ",
            },
        ],
    )
    def test_history_validation(self, api: ResourceApi, payload: dict[str, Any]) -> None:
        response = api.client.post("/api/v1/resources/history", json=payload)
        assert response.status_code == 422
        assert api.count(ResourceHistory) == 0

    def test_search_view_save_unsave_flow_is_recorded(
        self, api: ResourceApi
    ) -> None:
        api.http.google_items = [google_volume("vol1", "Flow Book")]
        api.http.google_volumes["vol1"] = google_volume("vol1", "Flow Book")

        assert (
            api.client.get(
                "/api/v1/resources/books/search", params={"q": "flow"}
            ).status_code
            == 200
        )
        assert (
            api.client.get("/api/v1/resources/books/google_books/vol1").status_code
            == 200
        )
        saved = api.client.post(
            "/api/v1/resources/books/saved",
            json={"provider": "google_books", "provider_id": "vol1"},
        )
        assert saved.status_code == 201
        removed = api.client.delete(
            f"/api/v1/resources/books/saved/{saved.json()['id']}"
        )
        assert removed.status_code == 204

        history = api.client.get("/api/v1/resources/history").json()
        actions = [item["action"] for item in history["items"]]
        assert set(actions) == {"searched", "viewed", "saved", "unsaved"}
        assert history["total"] == 4
        assert all(
            item["provider_id"] == "vol1"
            for item in history["items"]
            if item["action"] != "searched"
        )
