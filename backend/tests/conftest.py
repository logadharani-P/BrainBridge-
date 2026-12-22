"""Shared pytest fixtures.

The database is an in-memory SQLite instance so tests never touch real data.
Authentication is overridden with a synthetic identity for tests that focus on
authorization/persistence; token verification itself is tested separately
against real signed JWTs.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.core.security import AuthenticatedUser
from app.database.base import Base
from app.database.session import get_db
from app.main import create_app

# Real credentials may exist in the developer's backend/.env. Tests must never
# read them or make live provider calls, so clear these values to empty (which
# outranks .env in pydantic-settings) for every test.
_EXTERNAL_SETTING_NAMES = (
    "DATABASE_URL",
    "GEMINI_API_KEY",
    "YOUTUBE_API_KEY",
    "GOOGLE_BOOKS_API_KEY",
    "SUPABASE_URL",
    "SUPABASE_JWKS_URL",
    "SUPABASE_JWT_SECRET",
    "SUPABASE_SERVICE_ROLE_KEY",
)


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> Iterator[None]:
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def _isolate_external_credentials(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in _EXTERNAL_SETTING_NAMES:
        monkeypatch.setenv(name, "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def build_client(
    factory: sessionmaker[Session], user: AuthenticatedUser | None = None
) -> TestClient:
    app = create_app()

    def _override_db() -> Iterator[Session]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    if user is not None:
        app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


@pytest.fixture()
def anonymous_client(session_factory: sessionmaker[Session]) -> TestClient:
    return build_client(session_factory)


@pytest.fixture()
def student_a() -> AuthenticatedUser:
    return AuthenticatedUser(id="11111111-1111-1111-1111-111111111111", email="a@example.edu")


@pytest.fixture()
def student_b() -> AuthenticatedUser:
    return AuthenticatedUser(id="22222222-2222-2222-2222-222222222222", email="b@example.edu")


@pytest.fixture()
def client_a(session_factory: sessionmaker[Session], student_a: AuthenticatedUser) -> TestClient:
    return build_client(session_factory, student_a)


@pytest.fixture()
def client_b(session_factory: sessionmaker[Session], student_b: AuthenticatedUser) -> TestClient:
    return build_client(session_factory, student_b)
