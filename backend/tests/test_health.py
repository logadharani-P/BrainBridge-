"""Health and meta endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_root_reports_service_metadata(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["name"]
    assert body["version"]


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
