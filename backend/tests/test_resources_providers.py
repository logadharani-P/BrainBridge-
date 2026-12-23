"""Provider-layer tests for Google Books, Open Library and YouTube.

Every HTTP response is mocked in memory via httpx.MockTransport. No live API
calls are made and no real API key is used.
"""

from __future__ import annotations

from datetime import timezone

import httpx
import pytest

from app.core.errors import (
    ResourceNotFoundError,
    ResourceProviderAuthenticationError,
    ResourceProviderInvalidResponseError,
    ResourceProviderRateLimitError,
    ResourceProviderTimeoutError,
    ResourceProviderUnavailableError,
    VideoProviderNotConfiguredError,
)
from app.services.resources.factory import (
    create_google_books_provider,
    create_open_library_provider,
    create_youtube_provider,
)
from app.services.resources.google_books import GoogleBooksProvider
from app.services.resources.open_library import OpenLibraryProvider
from app.services.resources.resilience import ProviderHttpPolicy
from app.services.resources.youtube import (
    YouTubeProvider,
    parse_iso8601_duration,
)
from tests.resource_helpers import (
    ResourceHttp,
    google_provider,
    google_volume,
    http_client,
    make_resource_settings,
    open_library_provider,
    open_search_doc,
    open_work,
    youtube_provider,
    youtube_search_item,
    youtube_video_item,
)


class TestGoogleBooksProvider:
    def test_search_parses_metadata_attribution_and_pagination(self) -> None:
        http = ResourceHttp()
        http.google_items = [
            google_volume(f"filler-{index}", f"Filler {index}") for index in range(10)
        ] + [
            google_volume(
                "vol-1",
                "Python Programming",
                authors=["Ada Lovelace"],
                description="A practical guide.",
                publisher="Study Press",
                published_date="2023-05-01",
                categories=["Computers", "Programming"],
                language="en",
                isbn_10="0123456789",
                isbn_13="9780123456789",
                thumbnail="https://books.example/cover.jpg",
                provider_url="https://books.google.com/books?id=vol-1",
            )
        ]
        http.google_total_items = 25
        provider = google_provider(http.handler)

        page = provider.search("python programming", limit=10, offset=10)

        request = http.requests[0]
        assert request.url.path.endswith("/books/v1/volumes")
        assert request.url.params["q"] == "python programming"
        assert request.url.params["startIndex"] == "10"
        assert request.url.params["maxResults"] == "10"
        assert "key" not in request.url.params
        assert page.provider == "google_books"
        assert page.provider_name == "Google Books"
        assert page.attribution == "Google Books API"
        assert page.total == 25
        assert page.limit == 10
        assert page.offset == 10
        assert page.next_offset == 20
        assert len(page.items) == 1
        book = page.items[0]
        assert book.provider == "google_books"
        assert book.provider_id == "vol-1"
        assert book.title == "Python Programming"
        assert book.authors == ["Ada Lovelace"]
        assert book.description == "A practical guide."
        assert book.publisher == "Study Press"
        assert book.published_date == "2023-05-01"
        assert book.isbn_10 == "0123456789"
        assert book.isbn_13 == "9780123456789"
        assert book.language == "en"
        assert book.subjects == ["Computers", "Programming"]
        assert book.cover_url == "https://books.example/cover.jpg"
        assert book.provider_url == "https://books.google.com/books?id=vol-1"
        assert book.attribution == "Google Books API"

    def test_search_sends_configured_api_key(self) -> None:
        http = ResourceHttp()
        provider = google_provider(http.handler, api_key="test-google-key")
        page = provider.search("math", limit=5, offset=0)
        assert http.requests[0].url.params["key"] == "test-google-key"
        assert "test-google-key" not in page.model_dump_json()

    def test_factory_uses_google_books_api_key_from_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.core.config import Settings

        monkeypatch.setenv("GOOGLE_BOOKS_API_KEY", "env-google-key")
        settings = Settings(_env_file=None)
        http = ResourceHttp()
        provider = create_google_books_provider(settings, client=http.client())

        page = provider.search("environment book", limit=5, offset=0)

        assert settings.google_books_api_key == "env-google-key"
        assert http.requests[0].url.params["key"] == "env-google-key"
        assert "env-google-key" not in page.model_dump_json()

    def test_missing_or_blank_api_key_is_omitted_from_upstream_requests(self) -> None:
        for index, api_key in enumerate(("", "   ")):
            http = ResourceHttp()
            settings = make_resource_settings(google_books_api_key=api_key)
            provider = create_google_books_provider(settings, client=http.client())

            page = provider.search(f"missing key {index}", limit=5, offset=0)

            assert "key" not in http.requests[0].url.params
            assert page.provider == "google_books"

    def test_search_handles_missing_metadata_without_inventing_values(self) -> None:
        http = ResourceHttp()
        http.google_items = [
            {"id": "minimal", "volumeInfo": {"title": "Bare Title"}},
            {"id": "no-title", "volumeInfo": {"authors": ["Nobody"]}},
            {"volumeInfo": {"title": "No Id"}},
            "not-a-dict",
        ]
        http.google_total_items = 4
        provider = google_provider(http.handler)

        page = provider.search("bare", limit=10, offset=0)

        assert len(page.items) == 1
        book = page.items[0]
        assert book.provider_id == "minimal"
        assert book.title == "Bare Title"
        assert book.authors == []
        assert book.description is None
        assert book.cover_url is None
        assert book.publisher is None
        assert book.published_date is None
        assert book.isbn_10 is None
        assert book.isbn_13 is None
        assert book.language is None
        assert book.subjects == []
        assert book.provider_url is None
        assert page.next_offset is None

    def test_search_zero_results_is_valid_empty_page(self) -> None:
        http = ResourceHttp()
        http.google_total_items = 0
        provider = google_provider(http.handler)
        page = provider.search("nothing", limit=10, offset=0)
        assert page.items == []
        assert page.total == 0
        assert page.next_offset is None

    def test_search_last_page_has_no_next_offset(self) -> None:
        http = ResourceHttp()
        http.google_items = [google_volume("v1", "Book One")]
        http.google_total_items = 1
        provider = google_provider(http.handler)
        page = provider.search("book", limit=10, offset=0)
        assert page.next_offset is None

    def test_search_rejects_invalid_root_shapes(self) -> None:
        for payload in (["not", "object"], {"unexpected": True}, {"items": "nope"}):
            provider = google_provider(lambda request, p=payload: httpx.Response(200, json=p))
            with pytest.raises(ResourceProviderInvalidResponseError):
                provider.search("x", limit=5, offset=0)

    def test_detail_returns_book_and_maps_404(self) -> None:
        http = ResourceHttp()
        http.google_volumes["vol-9"] = google_volume(
            "vol-9", "Deep Work", authors=["Cal Newport"]
        )
        provider = google_provider(http.handler)

        book = provider.get("vol-9")
        assert book.provider_id == "vol-9"
        assert book.title == "Deep Work"
        assert http.requests[0].url.path.endswith("/books/v1/volumes/vol-9")

        with pytest.raises(ResourceNotFoundError):
            provider.get("missing")

    def test_detail_missing_title_is_invalid_response(self) -> None:
        http = ResourceHttp()
        http.google_volumes["broken"] = {"id": "broken", "volumeInfo": {}}
        provider = google_provider(http.handler)
        with pytest.raises(ResourceProviderInvalidResponseError):
            provider.get("broken")

    @pytest.mark.parametrize(
        ("status", "body", "expected"),
        [
            (429, {"error": {"message": "quota"}}, ResourceProviderRateLimitError),
            (
                403,
                {"error": {"errors": [{"reason": "dailyLimitExceeded"}]}},
                ResourceProviderRateLimitError,
            ),
            (
                403,
                {"error": {"errors": [{"reason": "keyInvalid"}]}},
                ResourceProviderAuthenticationError,
            ),
            (401, {"error": {"message": "unauthorized"}}, ResourceProviderAuthenticationError),
            (500, {"error": {"message": "boom"}}, ResourceProviderUnavailableError),
            (400, {"error": {"message": "bad request"}}, ResourceProviderUnavailableError),
        ],
    )
    def test_http_errors_are_mapped_safely(
        self, status: int, body: dict[str, object], expected: type[Exception]
    ) -> None:
        provider = google_provider(
            lambda request: httpx.Response(status, json=body), api_key="test-google-key"
        )
        with pytest.raises(expected) as exc_info:
            provider.search("x", limit=5, offset=0)
        assert "test-google-key" not in str(exc_info.value)

    def test_transport_timeout_and_network_errors_are_mapped(self) -> None:
        timeout_provider = google_provider(
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request))
        )
        with pytest.raises(ResourceProviderTimeoutError):
            timeout_provider.search("x", limit=5, offset=0)

        network_provider = google_provider(
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("down", request=request))
        )
        with pytest.raises(ResourceProviderUnavailableError):
            network_provider.search("x", limit=5, offset=0)

    def test_invalid_json_is_mapped(self) -> None:
        provider = google_provider(
            lambda request: httpx.Response(200, content=b"<html>not json</html>")
        )
        with pytest.raises(ResourceProviderInvalidResponseError):
            provider.search("x", limit=5, offset=0)

    def test_factory_builds_without_api_key(self) -> None:
        provider = create_google_books_provider(make_resource_settings())
        assert isinstance(provider, GoogleBooksProvider)
        assert provider.name == "google_books"

    def test_successful_responses_are_cached_across_provider_instances(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "totalItems": 1,
                    "items": [google_volume("vol-cache", "Cached Book")],
                },
            )

        policy = ProviderHttpPolicy(max_retries=0, quota_cooldown_seconds=0)
        first = GoogleBooksProvider(
            api_key="same-key",
            timeout_seconds=5.0,
            client=http_client(handler),
            policy=policy,
        )
        second = GoogleBooksProvider(
            api_key="same-key",
            timeout_seconds=5.0,
            client=http_client(handler),
            policy=policy,
        )
        page1 = first.search("python", limit=5, offset=0)
        page2 = second.search("python", limit=5, offset=0)
        assert len(requests) == 1
        assert page1.items[0].title == page2.items[0].title == "Cached Book"
        # The key travels upstream but is absent from the cache key.
        assert requests[0].url.params["key"] == "same-key"

    def test_transient_5xx_retries_are_bounded_with_backoff(self) -> None:
        requests: list[httpx.Request] = []
        sleeps: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(503, json={"error": {"message": "busy"}})

        policy = ProviderHttpPolicy(
            max_retries=2,
            retry_backoff_seconds=0.25,
            cache_ttl_seconds=0,
            quota_cooldown_seconds=0,
            sleep=sleeps.append,
        )
        provider = google_provider(handler, policy=policy)
        with pytest.raises(ResourceProviderUnavailableError):
            provider.search("python", limit=5, offset=0)
        assert len(requests) == 3
        assert sleeps == [0.25, 0.5]

    def test_timeout_retries_are_bounded_and_can_recover(self) -> None:
        attempts: list[int] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(1)
            if len(attempts) < 3:
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(200, json={"totalItems": 0})

        policy = ProviderHttpPolicy(
            max_retries=2,
            retry_backoff_seconds=0.1,
            quota_cooldown_seconds=0,
            sleep=lambda _: None,
        )
        provider = google_provider(handler, policy=policy)
        page = provider.search("python", limit=5, offset=0)
        assert page.items == []
        assert len(attempts) == 3

    def test_non_transient_errors_are_not_retried(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(404, json={"error": {"message": "missing"}})

        policy = ProviderHttpPolicy(max_retries=2, quota_cooldown_seconds=0)
        provider = google_provider(handler, policy=policy)
        with pytest.raises(ResourceNotFoundError):
            provider.get("missing")
        assert len(requests) == 1

    def test_exhausted_quota_is_not_retried_and_starts_cooldown(self) -> None:
        now = [100.0]
        requests: list[httpx.Request] = []
        sleeps: list[float] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if len(requests) == 1:
                return httpx.Response(429, json={"error": {"message": "quota"}})
            return httpx.Response(
                200,
                json={
                    "totalItems": 1,
                    "items": [google_volume("vol-recovered", "Recovered Book")],
                },
            )

        policy = ProviderHttpPolicy(
            max_retries=2,
            retry_backoff_seconds=0.25,
            cache_ttl_seconds=0,
            quota_cooldown_seconds=300,
            clock=lambda: now[0],
            sleep=sleeps.append,
        )
        provider = google_provider(handler, api_key="quota-key", policy=policy)
        with pytest.raises(ResourceProviderRateLimitError):
            provider.search("python", limit=5, offset=0)
        assert len(requests) == 1
        assert sleeps == []

        # While cooling down, no upstream request is attempted.
        with pytest.raises(ResourceProviderRateLimitError):
            provider.search("python", limit=5, offset=0)
        assert len(requests) == 1

        now[0] += 301
        page = provider.search("python", limit=5, offset=0)
        assert len(requests) == 2
        assert page.items[0].title == "Recovered Book"


class TestOpenLibraryProvider:
    def test_search_parses_metadata_and_pagination(self) -> None:
        http = ResourceHttp()
        http.open_docs = [
            open_search_doc(
                "/works/OL1W",
                "Algorithms",
                authors=["Robert Sedgewick"],
                publisher=["Addison-Wesley"],
                first_publish_year=2011,
                isbn=["9780321573513", "032157351X"],
                language=["eng"],
                subjects=["Computer science", "Algorithms"],
                cover_id=12345,
            )
        ]
        http.open_total = 30
        provider = open_library_provider(http.handler)

        page = provider.search("algorithms", limit=10, offset=0)

        request = http.requests[0]
        assert request.url.path == "/search.json"
        assert request.url.params["q"] == "algorithms"
        assert request.url.params["page"] == "1"
        assert request.url.params["limit"] == "10"
        assert page.provider == "open_library"
        assert page.provider_name == "Open Library"
        assert page.attribution == "Open Library API"
        assert page.total == 30
        assert page.next_offset == 10
        book = page.items[0]
        assert book.provider_id == "works/OL1W"
        assert book.title == "Algorithms"
        assert book.authors == ["Robert Sedgewick"]
        assert book.publisher == "Addison-Wesley"
        assert book.published_date == "2011"
        assert book.isbn_10 == "032157351X"
        assert book.isbn_13 == "9780321573513"
        assert book.language == "eng"
        assert book.subjects == ["Computer science", "Algorithms"]
        assert book.cover_url == "https://covers.openlibrary.org/b/id/12345-M.jpg"
        assert book.provider_url == "https://openlibrary.org/works/OL1W"
        assert book.attribution == "Open Library API"

    def test_search_offset_pagination_uses_page_and_limit(self) -> None:
        http = ResourceHttp()
        http.open_docs = [open_search_doc(f"/works/OL{i}W", f"Book {i}") for i in range(1, 16)]
        provider = open_library_provider(http.handler)

        page = provider.search("book", limit=5, offset=5)
        assert http.requests[0].url.params["page"] == "2"
        assert http.requests[0].url.params["limit"] == "5"
        assert [item.title for item in page.items] == [
            "Book 6",
            "Book 7",
            "Book 8",
            "Book 9",
            "Book 10",
        ]
        assert page.next_offset == 10

        # Non-aligned offset is fetched on the same page and sliced.
        page = provider.search("book", limit=5, offset=3)
        assert http.requests[1].url.params["page"] == "1"
        assert http.requests[1].url.params["limit"] == "8"
        assert [item.title for item in page.items] == [
            "Book 4",
            "Book 5",
            "Book 6",
            "Book 7",
            "Book 8",
        ]

    def test_search_handles_missing_metadata(self) -> None:
        http = ResourceHttp()
        http.open_docs = [
            {"key": "/works/OL2W", "title": "Bare"},
            {"key": "/works/OL3W"},
            {"title": "No key"},
            "bad",
        ]
        http.open_total = 1
        provider = open_library_provider(http.handler)
        page = provider.search("bare", limit=10, offset=0)
        assert len(page.items) == 1
        book = page.items[0]
        assert book.authors == []
        assert book.publisher is None
        assert book.published_date is None
        assert book.isbn_10 is None
        assert book.isbn_13 is None
        assert book.language is None
        assert book.subjects == []
        assert book.cover_url is None
        assert book.description is None
        assert book.provider_url == "https://openlibrary.org/works/OL2W"

    def test_search_cover_edition_fallback_and_invalid_shape(self) -> None:
        http = ResourceHttp()
        http.open_docs = [
            open_search_doc(
                "/works/OL4W", "Edition Cover", cover_edition_key="OL999M"
            )
        ]
        provider = open_library_provider(http.handler)
        page = provider.search("cover", limit=5, offset=0)
        assert page.items[0].cover_url == "https://covers.openlibrary.org/b/olid/OL999M-M.jpg"

        invalid = open_library_provider(
            lambda request: httpx.Response(200, json={"numFound": 1})
        )
        with pytest.raises(ResourceProviderInvalidResponseError):
            invalid.search("x", limit=5, offset=0)

    def test_detail_parses_work_and_maps_404(self) -> None:
        http = ResourceHttp()
        http.open_works["works/OL5W"] = open_work(
            "/works/OL5W",
            "Learning Theory",
            authors=[{"name": "Jane Doe"}],
            description={"type": "/type/text", "value": "A real description."},
            subjects=["Education"],
            covers=[777, 888],
            publishers=["Open Press"],
            publish_date="2020",
            languages=[{"key": "/languages/eng"}],
            isbn_13="9781234567897",
        )
        provider = open_library_provider(http.handler)

        book = provider.get("OL5W")
        assert http.requests[0].url.path == "/works/OL5W.json"
        assert book.provider_id == "works/OL5W"
        assert book.title == "Learning Theory"
        assert book.authors == ["Jane Doe"]
        assert book.description == "A real description."
        assert book.subjects == ["Education"]
        assert book.cover_url == "https://covers.openlibrary.org/b/id/777-M.jpg"
        assert book.publisher == "Open Press"
        assert book.published_date == "2020"
        assert book.language == "eng"
        assert book.isbn_13 == "9781234567897"
        assert book.attribution == "Open Library API"

        with pytest.raises(ResourceNotFoundError):
            provider.get("OL404W")

    def test_detail_invalid_title_or_bad_id(self) -> None:
        http = ResourceHttp()
        http.open_works["works/OL6W"] = {"key": "/works/OL6W"}
        provider = open_library_provider(http.handler)
        with pytest.raises(ResourceProviderInvalidResponseError):
            provider.get("OL6W")
        with pytest.raises(ResourceNotFoundError):
            provider.get("../../etc/passwd")

    def test_http_and_transport_errors_are_mapped(self) -> None:
        for status, expected in (
            (429, ResourceProviderRateLimitError),
            (403, ResourceProviderAuthenticationError),
            (500, ResourceProviderUnavailableError),
        ):
            provider = open_library_provider(
                lambda request, s=status: httpx.Response(s, json={"error": "nope"})
            )
            with pytest.raises(expected):
                provider.search("x", limit=5, offset=0)

        timeout_provider = open_library_provider(
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request))
        )
        with pytest.raises(ResourceProviderTimeoutError):
            timeout_provider.get("OL1W")

        invalid = open_library_provider(
            lambda request: httpx.Response(200, content=b"not-json")
        )
        with pytest.raises(ResourceProviderInvalidResponseError):
            invalid.search("x", limit=5, offset=0)

    def test_factory_builds_provider(self) -> None:
        provider = create_open_library_provider(make_resource_settings())
        assert isinstance(provider, OpenLibraryProvider)


class TestYouTubeProvider:
    def test_factory_requires_api_key(self) -> None:
        with pytest.raises(VideoProviderNotConfiguredError):
            create_youtube_provider(make_resource_settings(youtube_api_key=""))
        provider = create_youtube_provider(
            make_resource_settings(youtube_api_key="test-key")
        )
        assert isinstance(provider, YouTubeProvider)
        with pytest.raises(VideoProviderNotConfiguredError):
            YouTubeProvider(api_key="   ")

    def test_search_parses_items_durations_and_pagination(self) -> None:
        http = ResourceHttp()
        http.youtube_search_items = [
            youtube_search_item(
                "vid001",
                "Python Basics",
                channel_title="Code School",
                description="Learn Python programming.",
                published_at="2024-01-15T10:00:00Z",
                thumbnail_url="https://i.ytimg.com/vi/vid001/high.jpg",
            )
        ]
        http.youtube_video_items["vid001"] = youtube_video_item(
            "vid001", "Python Basics", duration="PT1H2M3S"
        )
        http.youtube_next_page_token = "NEXT_TOKEN"
        http.youtube_total_results = 42
        provider = youtube_provider(http.handler)

        page = provider.search("python", limit=10, page_token="PAGE_1")

        search_request = http.requests[0]
        assert search_request.url.path.endswith("/youtube/v3/search")
        assert search_request.url.params["q"] == "python"
        assert search_request.url.params["part"] == "snippet"
        assert search_request.url.params["type"] == "video"
        assert search_request.url.params["maxResults"] == "10"
        assert search_request.url.params["pageToken"] == "PAGE_1"
        assert search_request.url.params["key"] == "test-youtube-key"

        videos_request = http.requests[1]
        assert videos_request.url.path.endswith("/youtube/v3/videos")
        assert videos_request.url.params["id"] == "vid001"

        assert page.provider == "youtube"
        assert page.provider_name == "YouTube"
        assert page.attribution == "YouTube Data API v3"
        assert page.total == 42
        assert page.next_page_token == "NEXT_TOKEN"
        assert page.page_token == "PAGE_1"
        assert len(page.items) == 1
        video = page.items[0]
        assert video.provider_id == "vid001"
        assert video.title == "Python Basics"
        assert video.description == "Learn Python programming."
        assert video.channel_id == "UC123"
        assert video.channel_title == "Code School"
        assert video.channel_url == "https://www.youtube.com/channel/UC123"
        assert video.thumbnail_url == "https://i.ytimg.com/vi/vid001/high.jpg"
        assert video.published_at is not None
        assert video.published_at.tzinfo is not None
        assert video.published_at.astimezone(timezone.utc).year == 2024
        assert video.duration_iso8601 == "PT1H2M3S"
        assert video.duration_seconds == 3723
        assert video.video_url == "https://www.youtube.com/watch?v=vid001"
        assert video.attribution == "YouTube Data API v3"

    def test_search_handles_missing_metadata_and_skips_malformed_items(self) -> None:
        http = ResourceHttp()
        http.youtube_search_items = [
            {
                "id": {"videoId": "minimal"},
                "snippet": {"title": "Minimal Video"},
            },
            {"id": {"videoId": "no-snippet"}},
            {"snippet": {"title": "No id"}},
            "bad",
        ]
        # No videos metadata entry -> duration remains unavailable.
        provider = youtube_provider(http.handler)
        page = provider.search("minimal", limit=10)
        assert len(page.items) == 1
        video = page.items[0]
        assert video.title == "Minimal Video"
        assert video.description is None
        assert video.channel_id is None
        assert video.channel_title is None
        assert video.channel_url is None
        assert video.thumbnail_url is None
        assert video.published_at is None
        assert video.duration_iso8601 is None
        assert video.duration_seconds is None
        assert video.video_url == "https://www.youtube.com/watch?v=minimal"

    def test_search_empty_results_skips_videos_call(self) -> None:
        http = ResourceHttp()
        http.youtube_search_items = []
        provider = youtube_provider(http.handler)
        page = provider.search("nothing", limit=10)
        assert page.items == []
        assert len(http.requests) == 1

    def test_search_cache_and_quota_cooldown_avoid_repeated_quota_spend(self) -> None:
        now = [50.0]
        sleeps: list[float] = []
        http = ResourceHttp()
        http.youtube_search_items = []
        policy = ProviderHttpPolicy(
            max_retries=2,
            cache_ttl_seconds=300,
            quota_cooldown_seconds=120,
            clock=lambda: now[0],
            sleep=sleeps.append,
        )
        first = youtube_provider(http.handler, policy=policy)
        second = youtube_provider(http.handler, policy=policy)
        first.search("cached", limit=5)
        second.search("cached", limit=5)
        assert len(http.requests) == 1

        http.raw_overrides["/youtube/v3/search"] = httpx.Response(
            429, json={"error": {"errors": [{"reason": "quotaExceeded"}]}}
        )
        with pytest.raises(ResourceProviderRateLimitError):
            first.search("fresh", limit=5)
        request_count = len(http.requests)
        # Quota failures are not retried and further calls fail fast.
        with pytest.raises(ResourceProviderRateLimitError):
            first.search("another", limit=5)
        assert len(http.requests) == request_count
        assert sleeps == []

        now[0] += 121
        with pytest.raises(ResourceProviderRateLimitError):
            first.search("after-cooldown", limit=5)
        assert len(http.requests) == request_count + 1

    def test_search_invalid_shapes_and_invalid_json(self) -> None:
        for response in (
            httpx.Response(200, json={"items": "nope"}),
            httpx.Response(200, json=["not", "object"]),
            httpx.Response(200, content=b"not json"),
        ):
            provider = youtube_provider(lambda request, r=response: r)
            with pytest.raises(ResourceProviderInvalidResponseError):
                provider.search("x", limit=5)

    def test_detail_parses_video_and_maps_not_found(self) -> None:
        http = ResourceHttp()
        http.youtube_video_items["abc123"] = youtube_video_item(
            "abc123",
            "Linear Algebra",
            duration="PT12M30S",
            channel_title="Math Channel",
            description="Vectors and matrices.",
        )
        provider = youtube_provider(http.handler)

        video = provider.get("abc123")
        assert video.provider_id == "abc123"
        assert video.title == "Linear Algebra"
        assert video.duration_seconds == 750
        assert video.channel_title == "Math Channel"
        assert video.video_url == "https://www.youtube.com/watch?v=abc123"

        with pytest.raises(ResourceNotFoundError):
            provider.get("missing")

    def test_detail_invalid_items_and_missing_title(self) -> None:
        provider = youtube_provider(
            lambda request: httpx.Response(200, json={"items": "nope"})
        )
        with pytest.raises(ResourceProviderInvalidResponseError):
            provider.get("abc")

        no_title = youtube_provider(
            lambda request: httpx.Response(
                200, json={"items": [{"id": "abc", "snippet": {}}]}
            )
        )
        with pytest.raises(ResourceProviderInvalidResponseError):
            no_title.get("abc")

    @pytest.mark.parametrize(
        ("status", "body", "expected"),
        [
            (429, {"error": {"message": "quota"}}, ResourceProviderRateLimitError),
            (
                403,
                {"error": {"errors": [{"reason": "quotaExceeded"}]}},
                ResourceProviderRateLimitError,
            ),
            (
                403,
                {"error": {"errors": [{"reason": "keyInvalid"}]}},
                ResourceProviderAuthenticationError,
            ),
            (401, {"error": {"message": "unauthorized"}}, ResourceProviderAuthenticationError),
            (500, {"error": {"message": "boom"}}, ResourceProviderUnavailableError),
        ],
    )
    def test_http_errors_are_mapped_safely(
        self, status: int, body: dict[str, object], expected: type[Exception]
    ) -> None:
        provider = youtube_provider(lambda request: httpx.Response(status, json=body))
        with pytest.raises(expected) as exc_info:
            provider.get("abc")
        assert "test-youtube-key" not in str(exc_info.value)

    def test_transport_timeout_and_invalid_json(self) -> None:
        timeout_provider = youtube_provider(
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request))
        )
        with pytest.raises(ResourceProviderTimeoutError):
            timeout_provider.search("x", limit=5)

        invalid = youtube_provider(
            lambda request: httpx.Response(200, content=b"not-json")
        )
        with pytest.raises(ResourceProviderInvalidResponseError):
            invalid.search("x", limit=5)

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("PT10S", 10),
            ("PT1M", 60),
            ("PT1H2M3S", 3723),
            ("PT1H2M3.5S", 3723),
            ("P1DT2H", 93600),
            ("PT0S", 0),
            ("P", None),
            ("", None),
            ("not-a-duration", None),
            (None, None),
        ],
    )
    def test_duration_parser(self, value: object, expected: int | None) -> None:
        assert parse_iso8601_duration(value) == expected
