"""
tests/conftest.py

Shared pytest fixtures for the SpineXR backend test suite.

Design goals:
  • Every test gets a clean DB session (nested transaction → rollback).
  • Auth is short-circuited: override get_current_active_user per client.
  • S3 and AI dispatch are monkeypatched to no-ops so tests stay offline.
  • `client`/`admin_client` merge their User fixture into the DB (rolled back
    at teardown like everything else) so FK-constrained writes — e.g.
    audit_logs.user_id — resolve correctly.
"""

import asyncio
import sys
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
from sqlalchemy.pool import NullPool

from app.api.deps import get_current_active_user, get_db
from app.config import settings
from app.db.session import Base
from app.main import app
from app.models.user import User

# asyncpg does not support Windows' default ProactorEventLoop (it raises
# "another operation is in progress" / "attached to a different loop" under
# concurrent ASGI request handling). Must be set before any event loop is
# created, so it runs at import time, before pytest-asyncio starts a loop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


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
# NullPool: pytest-asyncio gives each test function its own event loop, but a
# pooled connection is bound to whichever loop was running when it was first
# checked out. Reusing a pooled connection across two different tests' loops
# raises asyncpg "attached to a different loop" / "another operation is in
# progress". NullPool opens a fresh physical connection per checkout (bound to
# whatever loop is current at that moment), which sidesteps the mismatch —
# the standard fix for async SQLAlchemy engines shared across pytest-asyncio
# test functions.
@pytest.fixture(scope="session")
def test_engine():
    engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)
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
# The user row IS persisted (merged) into db_session here, inside the same
# rolled-back transaction as the rest of the test. Routes that call
# app.core.audit.log(db, ..., user_id=user.id, ...) need a real `users` row to
# satisfy audit_logs.user_id's FK — without this, any audited write raises
# IntegrityError deep inside audit.log()'s own try/except, which poisons the
# transaction for the remainder of the test even though log() swallows it.
@pytest_asyncio.fixture
async def client(db_session: AsyncSession, doctor_user: User) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient authenticated as doctor_user."""
    await db_session.merge(doctor_user)
    await db_session.flush()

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
async def anon_client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """
    AsyncClient with NO authentication at all — no user row, no dependency
    override for get_current_active_user.

    Use this for the public trial routes (/v1/trial/*), which take no
    current_user. It's the only fixture that can prove they really are reachable
    without a session; `client` would mask a regression because it overrides the
    auth dependency whether or not the route actually declares it.
    """

    async def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def admin_client(db_session: AsyncSession, admin_user: User) -> AsyncGenerator[AsyncClient, None]:
    """AsyncClient authenticated as admin_user."""
    await db_session.merge(admin_user)
    await db_session.flush()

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
