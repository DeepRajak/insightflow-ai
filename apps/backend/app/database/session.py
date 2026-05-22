"""Async SQLAlchemy engine + session factory."""
from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

# Neon's PgBouncer pooler (transaction mode) doesn't support prepared statements.
# Disable them to prevent "prepared statement already exists" errors under the pooler.
_CONNECT_ARGS: dict = {}
if "neon.tech" in settings.DATABASE_URL or "pooler" in settings.DATABASE_URL:
    _CONNECT_ARGS = {"statement_cache_size": 0}

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=15,
    pool_timeout=30,
    connect_args=_CONNECT_ARGS,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async DB session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ── Sync session (used by Stripe webhook handlers and other sync contexts) ──────
_sync_url = settings.SYNC_DATABASE_URL or settings.DATABASE_URL.replace(
    "postgresql+asyncpg://", "postgresql+psycopg://"
)
_sync_engine = create_engine(_sync_url, pool_pre_ping=True, pool_size=2, max_overflow=5)
SyncSession = sessionmaker(bind=_sync_engine, class_=Session, expire_on_commit=False)
