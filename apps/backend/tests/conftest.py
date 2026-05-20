"""Shared pytest fixtures.

We use an in-memory SQLite DB for unit tests — fast, no infra. Tests that
genuinely need pgvector or Postgres-specific features are marked
@pytest.mark.integration and skip by default.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

# Set test env BEFORE importing app — settings is cached at import.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("SYNC_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "memory://")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-do-not-use-in-prod-min-32-chars")
os.environ.setdefault("ENCRYPTION_KEY", "1WGcvyU2j9YOAQfH7P9wPyhDPCFsbGlYbW9k_FrkVHo=")
os.environ.setdefault("DEPLOYMENT_PROFILE", "bootstrap")
os.environ.setdefault("BILLING_ENABLED", "false")
os.environ.setdefault("WORKER_MODE", "in_process")
os.environ.setdefault("SCHEDULER_MODE", "github_actions")
os.environ.setdefault("EMBEDDING_PROVIDER", "google")
os.environ.setdefault("LLM_DEFAULT_PROVIDER", "gemini-flash")
os.environ.setdefault("GOOGLE_GEMINI_API_KEY", "test-key")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ.setdefault("AWS_S3_BUCKET", "test-bucket")
os.environ.setdefault("AWS_REGION", "us-east-1")
os.environ.setdefault("CRON_HMAC_SECRET", "test-hmac-secret")


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def test_engine():
    """Per-test in-memory async SQLite engine."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Import models so metadata is registered
    from app.models.base import Base
    from app.models import (  # noqa: F401
        AIQueryCache,
        ApiKey,
        Dashboard,
        Dataset,
        Insight,
        Metric,
        Query,
        Report,
        User,
        Workspace,
        WorkspaceMember,
    )

    # SQLite can't compile pgvector's Vector column — exclude ai_query_cache
    # from the test schema since none of the current tests exercise it.
    tables_for_sqlite = [
        t for t in Base.metadata.tables.values() if t.name != "ai_query_cache"
    ]

    async with engine.begin() as conn:
        await conn.run_sync(lambda sync_conn: Base.metadata.create_all(
            bind=sync_conn, tables=tables_for_sqlite,
        ))

    yield engine

    await engine.dispose()


@pytest_asyncio.fixture
async def db(test_engine) -> AsyncIterator[AsyncSession]:
    SessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)
    async with SessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def test_user(db: AsyncSession):
    """A registered user + auto-created default workspace."""
    from app.services.auth_service import create_user

    user = await create_user(
        db,
        name="Test User",
        email=f"test-{uuid.uuid4().hex[:6]}@example.com",
        password="testpassword123",
        provider="email",
    )
    return user


@pytest_asyncio.fixture
async def authed_client(test_user, test_engine) -> AsyncIterator[tuple[AsyncClient, str]]:
    """An httpx.AsyncClient with a valid bearer token for `test_user`."""
    from app.main import app
    from app.database.session import get_db
    from app.utils.jwt import create_access_token

    # Override get_db to use our test engine session
    SessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)

    async def _override_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db

    token = create_access_token(str(test_user.id))
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        yield client, token

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def anon_client(test_engine) -> AsyncIterator[AsyncClient]:
    """Unauthenticated httpx client.

    Overrides get_db so requests hit our isolated in-memory SQLite test DB
    instead of the live Postgres container. Without this, registration tests
    collide with each other (and with prior runs) on email uniqueness.
    """
    from app.main import app
    from app.database.session import get_db

    SessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)

    async def _override_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
