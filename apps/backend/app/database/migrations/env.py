"""Alembic env — sync migrations via SYNC_DATABASE_URL (psycopg)."""
from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.config import settings
from app.models import Base  # noqa: F401  — imports all models for autogen

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)

# Prefer the dedicated sync URL (direct Neon endpoint, bypasses PgBouncer pooler).
# Falls back to converting the async URL if SYNC_DATABASE_URL is not set.
_sync_url = settings.SYNC_DATABASE_URL or settings.DATABASE_URL.replace(
    "postgresql+asyncpg://", "postgresql+psycopg://"
).replace("ssl=require", "sslmode=require")

config.set_main_option("sqlalchemy.url", _sync_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=_sync_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(_sync_url, poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
