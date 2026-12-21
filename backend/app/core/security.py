"""Supabase access-token verification.

Supabase issues JWTs signed either with a shared HS256 secret (legacy projects)
or with an asymmetric key published via JWKS (current projects). Both are
supported. The token is never trusted without a signature check.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

import jwt
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError

from app.core.config import get_settings
from app.core.errors import AuthenticationError, ConfigurationError

logger = logging.getLogger("brainbridge.security")

_ASYMMETRIC_ALGORITHMS = ["RS256", "RS384", "RS512", "ES256", "ES384", "ES512"]


@dataclass(frozen=True)
class AuthenticatedUser:
    """The verified identity behind a request."""

    id: str
    email: str | None = None
    role: str = "authenticated"


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True, lifespan=300)


def decode_access_token(token: str) -> AuthenticatedUser:
    settings = get_settings()

    if not settings.auth_is_configured:
        raise ConfigurationError(
            "Supabase authentication is not configured on the server. "
            "Set SUPABASE_JWT_SECRET or SUPABASE_URL."
        )

    audience = settings.supabase_jwt_audience or "authenticated"
    issuer = settings.resolved_jwt_issuer or None
    options: dict[str, object] = {
        "require": ["exp", "sub"] + (["iss"] if issuer else []),
    }
    decode_kwargs: dict[str, object] = {
        "audience": audience,
        "options": options,
    }
    if issuer:
        decode_kwargs["issuer"] = issuer

    try:
        if settings.supabase_jwt_secret.strip():
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret.strip(),
                algorithms=["HS256"],
                **decode_kwargs,
            )
        else:
            signing_key = _jwks_client(settings.resolved_jwks_url).get_signing_key_from_jwt(
                token
            )
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=_ASYMMETRIC_ALGORITHMS,
                **decode_kwargs,
            )
    except InvalidTokenError as exc:
        logger.info("Rejected access token: %s", type(exc).__name__)
        raise AuthenticationError("Your session is invalid or has expired. Please sign in again.")
    except Exception:  # network failure fetching JWKS, malformed key, etc.
        logger.exception("Token verification failed unexpectedly")
        raise AuthenticationError("Your session could not be verified. Please sign in again.")

    subject = claims.get("sub")
    if not subject:
        raise AuthenticationError("Your session is invalid. Please sign in again.")

    return AuthenticatedUser(
        id=str(subject),
        email=claims.get("email"),
        role=str(claims.get("role", "authenticated")),
    )
