"""Authentication: token verification and unauthenticated access."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.errors import AuthenticationError, ConfigurationError
from app.core.security import decode_access_token

SECRET = "test-secret-value-not-a-real-key"


def _settings(**overrides: object) -> Settings:
    base = {
        "supabase_url": "",
        "supabase_jwt_secret": "",
        "supabase_jwks_url": "",
        "supabase_jwt_audience": "authenticated",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def _token(
    secret: str,
    *,
    exp_delta: int = 3600,
    aud: str = "authenticated",
    iss: str | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, object] = {
        "sub": "99999999-9999-9999-9999-999999999999",
        "email": "student@example.edu",
        "aud": aud,
        "role": "authenticated",
        "iat": now,
        "exp": now + timedelta(seconds=exp_delta),
    }
    if iss is not None:
        payload["iss"] = iss
    return jwt.encode(payload, secret, algorithm="HS256")


def test_valid_hs256_token_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.security.get_settings", lambda: _settings(supabase_jwt_secret=SECRET)
    )
    user = decode_access_token(_token(SECRET))
    assert user.id == "99999999-9999-9999-9999-999999999999"
    assert user.email == "student@example.edu"


def test_expired_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.security.get_settings", lambda: _settings(supabase_jwt_secret=SECRET)
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(_token(SECRET, exp_delta=-60))


def test_token_signed_with_other_secret_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.security.get_settings", lambda: _settings(supabase_jwt_secret=SECRET)
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(_token("a-different-secret"))


def test_wrong_audience_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.core.security.get_settings", lambda: _settings(supabase_jwt_secret=SECRET)
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(_token(SECRET, aud="service_role"))


def test_issuer_is_checked_when_derived_from_supabase_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(
        supabase_url="https://project-ref.supabase.co",
        supabase_jwt_secret=SECRET,
    )
    monkeypatch.setattr("app.core.security.get_settings", lambda: settings)
    issuer = "https://project-ref.supabase.co/auth/v1"
    user = decode_access_token(_token(SECRET, iss=issuer))
    assert user.id == "99999999-9999-9999-9999-999999999999"
    with pytest.raises(AuthenticationError):
        decode_access_token(_token(SECRET, iss="https://other-project.supabase.co/auth/v1"))
    with pytest.raises(AuthenticationError):
        decode_access_token(_token(SECRET))


def test_explicit_issuer_overrides_derived_value(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(
        supabase_url="https://project-ref.supabase.co",
        supabase_jwt_secret=SECRET,
        supabase_jwt_issuer="https://issuer.example.test/auth/v1/",
    )
    monkeypatch.setattr("app.core.security.get_settings", lambda: settings)
    user = decode_access_token(
        _token(SECRET, iss="https://issuer.example.test/auth/v1")
    )
    assert user.id == "99999999-9999-9999-9999-999999999999"
    with pytest.raises(AuthenticationError):
        decode_access_token(
            _token(SECRET, iss="https://project-ref.supabase.co/auth/v1")
        )


def test_missing_configuration_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.core.security.get_settings", lambda: _settings())
    with pytest.raises(ConfigurationError):
        decode_access_token(_token(SECRET))


def test_profile_requires_authentication(anonymous_client: TestClient) -> None:
    response = anonymous_client.get("/api/v1/profile")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "not_authenticated"
    assert response.headers.get("WWW-Authenticate") == "Bearer"


def test_dashboard_requires_authentication(anonymous_client: TestClient) -> None:
    assert anonymous_client.get("/api/v1/dashboard").status_code == 401


def test_unconfigured_auth_returns_configuration_error(
    anonymous_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no Supabase secret, a bearer token must not be trusted."""
    monkeypatch.setattr("app.core.security.get_settings", lambda: _settings())
    response = anonymous_client.get(
        "/api/v1/profile", headers={"Authorization": f"Bearer {_token(SECRET)}"}
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "configuration_required"
