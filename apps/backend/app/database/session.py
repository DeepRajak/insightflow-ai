"""Async SQLAlchemy engine + session factory."""
from __future__ import annotations

import re
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings

IS_SQLITE = settings.DATABASE_URL.startswith("sqlite")


# SQLite (tests, local demo) has its own pool classes that reject sizing options.
_pool_options: dict[str, Any] = {} if IS_SQLITE else {
    "pool_pre_ping": True,
    "pool_size": 5,
    "max_overflow": 15,
    "pool_timeout": 30,
}

# asyncpg's own cache of prepared statements does not suit a pooler that hands each transaction another
# connection. SQLAlchemy still names the ones it prepares, which Neon's pooler supports.
_connect_args: dict[str, Any] = {}
if "neon.tech" in settings.DATABASE_URL or "pooler" in settings.DATABASE_URL:
    _connect_args = {"statement_cache_size": 0}

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    connect_args=_connect_args,
    **_pool_options,
)

# In JSON the character is written \u0000. After another backslash those six characters are only text.
_NUL_IN_JSON = re.compile(r"(?<!\\)((?:\\\\)*)\\u0000")


def without_nul(value: Any) -> Any:
    """Postgres stores no NUL character, in text or in JSON, and one would fail the whole request."""
    if isinstance(value, str) and ("\x00" in value or "\\u0000" in value):
        return _NUL_IN_JSON.sub(r"\1", value.replace("\x00", ""))
    return value


@event.listens_for(engine.sync_engine, "before_cursor_execute", retval=True)
def _strip_nul(conn, cursor, statement, parameters, context, executemany):
    if isinstance(parameters, list):  # one tuple for each row
        return statement, [tuple(map(without_nul, row)) for row in parameters]
    return statement, tuple(map(without_nul, parameters))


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
