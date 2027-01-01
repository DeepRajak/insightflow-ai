"""Shared pytest fixtures.

Everything runs on an in-memory SQLite database and a temporary folder, so no service is needed.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool, StaticPool

# Of an empty database that the migrations have run on. Everything in it is deleted.
POSTGRES = os.environ.get("TEST_POSTGRES_URL", "")

# Set test env BEFORE importing app — settings is cached at import.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("SYNC_DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("REDIS_URL", "memory://")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-do-not-use-in-prod-min-32-chars")
os.environ.setdefault("ENCRYPTION_KEY", "1WGcvyU2j9YOAQfH7P9wPyhDPCFsbGlYbW9k_FrkVHo=")
os.environ.setdefault("DEPLOYMENT_PROFILE", "bootstrap")
os.environ.setdefault("SCHEDULER_MODE", "github_actions")
os.environ.setdefault("LLM_DEFAULT_PROVIDER", "gemini-flash")
os.environ.setdefault("GOOGLE_GEMINI_API_KEY", "test-key")
os.environ.setdefault("AI_CALLS_PER_MINUTE", "0")  # test_ai_limits.py turns it on
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ.setdefault("AWS_S3_BUCKET", "test-bucket")
os.environ.setdefault("AWS_REGION", "us-east-1")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("CRON_HMAC_SECRET", "test-hmac-secret")


@pytest.fixture(autouse=True)
def fresh_limits():
    """Every test comes from the same address, so each one starts with empty rate limits."""
    from app.middleware import rate_limit

    rate_limit.reset_counts()


@pytest.fixture(autouse=True)
def room_in_memory(monkeypatch):
    """All tests share one process, which may hold more than the server is allowed to."""
    from app.services import query_limits

    monkeypatch.setattr(query_limits, "resident_bytes", lambda: 0)


@pytest.fixture(autouse=True)
def own_storage(tmp_path, monkeypatch):
    """Uploaded files go to a folder of the test's own, never into the project."""
    from app.config import settings

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never call a real model. Without `fake_ai`, every AI call fails."""
    from app.services.ai import budget, router

    budget.reset()
    monkeypatch.setattr(router, "provider_chain", lambda: [])


@pytest.fixture
def fake_ai(monkeypatch):
    """A scripted model. Append replies (dict or str) to `.replies`; read `.requests` back."""
    from app.services.ai import router
    from app.services.ai.base import LLMResponse

    class FakeProvider:
        name = "fake-model"

        def __init__(self):
            self.replies, self.requests = [], []

        async def complete(self, req):
            self.requests.append(req)
            if not self.replies:
                raise RuntimeError("no scripted reply left")
            reply = self.replies.pop(0)
            parsed = reply if isinstance(reply, dict) else None
            return LLMResponse(str(reply), parsed, 10, 5, False, self.name)

    provider = FakeProvider()
    monkeypatch.setattr(router, "provider_chain", lambda: [provider])
    return provider


@pytest_asyncio.fixture
async def load(db, test_user, tmp_path, monkeypatch):
    """Turn a frame into an analysed dataset. Pass `into` to load it over an existing one."""
    import io

    from sqlalchemy import select

    from app.config import settings
    from app.models import Dataset, Workspace
    from app.services import pipeline, query_service, storage_service

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    made = []

    async def _load(frame, name="Shop orders", into=None):
        workspace = await db.scalar(select(Workspace).where(Workspace.owner_id == test_user.id))
        buffer = io.BytesIO()
        frame.write_parquet(buffer)
        key = await storage_service.upload_bytes(buffer.getvalue(), "shop.parquet", workspace.id)
        ds = into or Dataset(workspace_id=workspace.id, user_id=test_user.id, name=name, source_type="parquet")
        ds.file_path = key
        db.add(ds)
        await db.commit()
        made.append(str(ds.id))
        query_service.evict_dataset(str(ds.id))
        await pipeline.refresh_dataset(db, ds, introduce=not into)
        ds.eda_status = "done"
        await db.commit()
        return ds

    yield _load
    for dataset_id in made:
        query_service.evict_dataset(dataset_id)


@pytest_asyncio.fixture
async def shop(load):
    """The made-up shop from tests/data/shop.py, loaded and profiled."""
    from tests.data.shop import shop_frame

    return await load(shop_frame())


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def test_engine():
    """A new in-memory SQLite database for each test, or the migrated Postgres in TEST_POSTGRES_URL, emptied after it."""
    if POSTGRES:
        from app.models import Base

        engine = create_async_engine(POSTGRES, poolclass=NullPool)
        yield engine
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {', '.join(t.name for t in Base.metadata.sorted_tables)} CASCADE"))
        await engine.dispose()
        return

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Import models so metadata is registered
    from app.models import Base

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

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

    return await create_user(
        db,
        name="Test User",
        email=f"test-{uuid.uuid4().hex[:6]}@example.com",
        password="testpassword123",
        provider="email",
    )


@pytest_asyncio.fixture
async def authed_client(test_user, test_engine) -> AsyncIterator[tuple[AsyncClient, str]]:
    """An httpx.AsyncClient with a valid bearer token for `test_user`."""
    from app.database.session import get_db
    from app.main import app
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
async def client(authed_client) -> AsyncClient:
    """The signed-in client on its own, for tests that do not need the token."""
    return authed_client[0]


@pytest_asyncio.fixture
async def anon_client(test_engine) -> AsyncIterator[AsyncClient]:
    """Unauthenticated httpx client.

    Overrides get_db so requests hit our isolated in-memory SQLite test DB
    instead of the live Postgres container. Without this, registration tests
    collide with each other (and with prior runs) on email uniqueness.
    """
    from app.database.session import get_db
    from app.main import app

    SessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)

    async def _override_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = _override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
