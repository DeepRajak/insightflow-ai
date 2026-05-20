"""Centralized settings — all env vars accessed via this module only."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── Profile selector ───────────────────────────────────────
    DEPLOYMENT_PROFILE: Literal["production", "bootstrap"] = "bootstrap"
    BILLING_ENABLED: bool = False
    WORKER_MODE: Literal["celery", "in_process"] = "in_process"
    SCHEDULER_MODE: Literal["celery_beat", "github_actions"] = "github_actions"
    EMBEDDING_PROVIDER: Literal["openai", "google"] = "google"
    LLM_DEFAULT_PROVIDER: Literal["claude", "gemini-pro", "gemini-flash"] = "gemini-flash"
    LLM_FAILOVER_PROVIDER: Literal["claude", "gemini-pro", "gemini-flash"] = "gemini-flash"
    ENVIRONMENT: Literal["development", "production", "test"] = "development"

    # ── Database / cache / storage ─────────────────────────────
    DATABASE_URL: str
    SYNC_DATABASE_URL: str | None = None
    REDIS_URL: str = "redis://redis:6379/0"

    AWS_ACCESS_KEY_ID: str = "minioadmin"
    AWS_SECRET_ACCESS_KEY: str = "minioadmin"
    AWS_S3_BUCKET: str = "insightflow-uploads"
    AWS_REGION: str = "us-east-1"
    AWS_ENDPOINT_URL_S3: str | None = "http://minio:9000"

    # ── Auth ──────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "dev-only-change-in-production-please"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ENCRYPTION_KEY: str = "dev-fernet-key-32-bytes-changeplz"

    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None

    # ── AI providers ──────────────────────────────────────────
    GOOGLE_GEMINI_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None

    # ── Cron / scheduler (Profile B) ──────────────────────────
    CRON_HMAC_SECRET: str = "dev-hmac-secret-change-in-prod"

    # ── Billing (Profile A — unused in bootstrap) ─────────────
    STRIPE_SECRET_KEY: str | None = None
    STRIPE_WEBHOOK_SECRET: str | None = None
    STRIPE_PRICE_PRO: str | None = None
    STRIPE_PRICE_BUSINESS: str | None = None
    STRIPE_PRICE_AI_OVERAGE: str | None = None

    # ── Notifications ─────────────────────────────────────────
    RESEND_API_KEY: str | None = None

    # ── Observability ─────────────────────────────────────────
    SENTRY_DSN: str | None = None
    POSTHOG_API_KEY: str | None = None

    # ── MCP ───────────────────────────────────────────────────
    MCP_SERVER_NAME: str = "insightflow"

    # ── Misc ──────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"
    DEMO_RATE_LIMIT_PER_HOUR: int = 5
    WORKSPACE_DAILY_AI_CEILING: int = 200  # Profile B safeguard


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
