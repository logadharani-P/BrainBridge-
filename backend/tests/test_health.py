"""Health and meta endpoints."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.errors import register_exception_handlers
from app.core.request_size import RequestSizeLimitMiddleware


def test_root_reports_service_metadata(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["name"]
    assert body["version"]


def test_cors_allows_configured_origin_without_browser_credentials(
    anonymous_client: TestClient,
) -> None:
    origin = "http://localhost:5173"
    response = anonymous_client.options(
        "/api/v1/profile",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == origin
    assert "access-control-allow-credentials" not in response.headers


def test_oversized_request_body_returns_safe_413(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module
    from app.core.config import Settings

    settings = Settings(_env_file=None, document_max_size_mb=1)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    client = TestClient(main_module.create_app())
    limit = settings.max_request_body_bytes
    response = client.post(
        "/api/v1/profile/interests",
        content=b"{" + b" " * (limit + 1) + b"}",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    body = response.json()
    assert body["error"]["code"] == "request_too_large"
    assert response.headers.get("X-Request-ID")


def test_oversized_chunked_body_without_content_length_returns_safe_413() -> None:
    test_app = FastAPI()
    register_exception_handlers(test_app)
    test_app.add_middleware(RequestSizeLimitMiddleware, max_bytes=1024 * 1024)

    @test_app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        body = await request.body()
        return {"length": len(body)}

    client = TestClient(test_app)
    chunks = [b" " * (256 * 1024) for _ in range(6)]
    response = client.post("/echo", content=iter(chunks))
    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "request_too_large"


def test_production_hides_docs_by_default_and_can_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module
    from app.core.config import Settings

    production = Settings(
        _env_file=None,
        environment="production",
        database_url="sqlite://",
        supabase_jwt_secret="test-secret-value-not-a-real-key",
    )
    monkeypatch.setattr(main_module, "get_settings", lambda: production)
    hidden_client = TestClient(main_module.create_app())
    assert hidden_client.get("/docs").status_code == 404
    assert hidden_client.get("/openapi.json").status_code == 404

    opted_in = Settings(
        _env_file=None,
        environment="production",
        database_url="sqlite://",
        supabase_jwt_secret="test-secret-value-not-a-real-key",
        public_api_docs=True,
    )
    monkeypatch.setattr(main_module, "get_settings", lambda: opted_in)
    docs_client = TestClient(main_module.create_app())
    assert docs_client.get("/docs").status_code == 200
    assert docs_client.get("/openapi.json").status_code == 200


def test_health_reports_database_and_auth_state(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["database"] in {"connected", "unavailable"}
    assert isinstance(body["auth_configured"], bool)


def test_versioned_health_matches_root_health(anonymous_client: TestClient) -> None:
    root = anonymous_client.get("/health")
    versioned = anonymous_client.get("/api/v1/health")
    assert versioned.status_code == 200
    assert versioned.json()["status"] == root.json()["status"]


def test_request_id_header_is_returned(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/health")
    assert response.headers.get("X-Request-ID")


def test_unknown_route_uses_error_envelope(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_error"
