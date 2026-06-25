"""
tests/conftest.py

Shared pytest fixtures for the SpineXR backend test suite.

Design goals:
  • Every test gets a clean DB session (nested transaction → rollback).
  • Auth is short-circuited: override get_current_active_user per client.
  • S3 and AI dispatch are monkeypatched to no-ops so tests stay offline.
  • No test inserts users into the DB — User fixtures are in-memory objects.
"""

import uuid
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.api.deps import get_current_active_user, get_db
from app.config import settings
from app.db.session import Base
from app.main import app
from app.models.user import User


# ── Test DB URL (always points at the *_test database) ───────────────────────
# We keep asyncpg so FK/JSONB behaviour matches production.
def _derive_test_db_url(url: str) -> str:
    """
    Point a DATABASE_URL at its test database by suffixing the db NAME with
    `_test` (idempotent).

    Only the trailing path segment (the database name) is rewritten. A plain
    ``url.replace("/spinexr", "/spinexr_test")`` also matches the username in
    ``//spinexr`` and silently rewrites it to ``spinexr_test`` — which then
    fails auth, because CI's Postgres service only creates the ``spinexr`` role.
    """
    base, sep, db_name = url.rpartition("/")
    if not sep or not db_name or db_name.endswith("_test"):
        return url
    return f"{base}/{db_name}_test"


TEST_DATABASE_URL = _derive_test_db_url(settings.DATABASE_URL)


# ── Engine (session-scoped: created once per test run) ───────────────────────
@pytest.fixture(scope="session")
def test_engine():
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    yield engine


# ── Schema lifecycle ──────────────────────────────────────────────────────────
@pytest_asyncio.fixture(scope="session", autouse=True)
async def create_tables(test_engine):
    """Create all tables before the session, drop them after."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


# ── Per-test DB session (nested transaction → rollback) ───────────────────────
@pytest_asyncio.fixture
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    """
    Each test runs inside a SAVEPOINT.  After the test the savepoint is
    rolled back so the next test starts with a clean slate.
    """
    TestSessionLocal = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with TestSessionLocal() as session:
        async with session.begin():
            # Open a nested (SAVEPOINT) transaction.
            nested = await session.begin_nested()
            yield session
            # Roll back to the savepoint regardless of test outcome.
            await nested.rollback()


# ── In-memory User fixtures (never inserted into DB) ─────────────────────────
@pytest.fixture
def doctor_user() -> User:
    return User(
        id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
        email="doctor@spinexr.test",
        hashed_password="",
        full_name="Test Doctor",
        role="doctor",
        is_active=True,
    )


@pytest.fixture
def admin_user() -> User:
    return User(
        id=uuid.UUID("00000000-0000-0000-0000-000000000003"),
        email="admin@spinexr.test",
        hashed_password="",
        full_name="Test Admin",
        role="admin",
        is_active=True,
    )


# ── HTTP clients with auth overrides ─────────────────────────────────────────
@pytest_asyncio.fixture
async def client(db_session: AsyncSession, doctor_user: User) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient authenticated as doctor_user."""

    async def _override_db():
        yield db_session

    async def _override_user():
        return doctor_user

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_active_user] = _override_user

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def admin_client(db_session: AsyncSession, admin_user: User) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient authenticated as admin_user."""

    async def _override_db():
        yield db_session

    async def _override_user():
        return admin_user

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_active_user] = _override_user

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


# ── S3 mock (autouse: every test runs offline) ────────────────────────────────
@pytest.fixture(autouse=True)
def mock_s3(monkeypatch):
    """
    Replace all functions in app.core.storage with MagicMocks so no test
    ever makes a real AWS call.

    In individual tests you can configure return values:
        mock_s3["generate_presigned_put"].return_value = {"url": "...", "fields": {}}
    """
    import app.core.storage as storage_module

    mocks: dict[str, Any] = {}

    for fn_name in [
        "generate_presigned_put",
        "generate_presigned_get",
        "check_object_exists",
        "delete_object",
        "get_object_bytes",
        "put_object",
    ]:
        mock = MagicMock(name=fn_name)
        monkeypatch.setattr(storage_module, fn_name, mock)
        mocks[fn_name] = mock

    # Sensible defaults so tests don't need to configure everything.
    mocks["check_object_exists"].return_value = True
    mocks["generate_presigned_put"].return_value = {
        "url": "https://s3.example.com/",
        "fields": {"key": "test-key"},
    }
    mocks["generate_presigned_get"].return_value = "https://s3.example.com/signed"
    mocks["get_object_bytes"].return_value = b""

    return mocks


# ── AI dispatch mock (autouse: never fire real HTTP in tests) ─────────────────
@pytest.fixture(autouse=True)
def mock_dispatch(monkeypatch):
    """
    Replace dispatch_inference with an AsyncMock that returns True by default.

    Override in specific tests:
        mock_dispatch.return_value = False
    """
    import app.core.inference as inference_module

    mock = AsyncMock(return_value=True)
    monkeypatch.setattr(inference_module, "dispatch_inference", mock)
    return mock
