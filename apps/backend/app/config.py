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

    # ── Deployment ─────────────────────────────────────────────
    # "production" asks the file storage to encrypt what is saved (AES256). "bootstrap" leaves that to the storage.
    DEPLOYMENT_PROFILE: Literal["production", "bootstrap"] = "bootstrap"
    # The scheduled jobs are signed requests from outside, whatever sends them. Any other value switches those routes off.
    SCHEDULER_MODE: Literal["celery_beat", "github_actions"] = "github_actions"
    LLM_DEFAULT_PROVIDER: Literal["claude", "gemini-pro", "gemini-flash"] = "gemini-flash"
    LLM_FAILOVER_PROVIDER: Literal["claude", "gemini-pro", "gemini-flash"] = "gemini-flash"
    ENVIRONMENT: Literal["development", "production", "test"] = "development"

    # ── Database / cache / storage ─────────────────────────────
    DATABASE_URL: str
    SYNC_DATABASE_URL: str | None = None
    REDIS_URL: str = "redis://redis:6379/0"

    # "s3" for MinIO/R2/S3; "local" writes to LOCAL_STORAGE_DIR (development only)
    STORAGE_BACKEND: Literal["s3", "local"] = "s3"
    LOCAL_STORAGE_DIR: str = ".local-storage"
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

    # Model names live in config because providers retire them: gemini-2.5-flash
    # stopped on 1 Dec 2026 and its traffic was silently sent to another model.
    # Default measured Dec 2026 on the free tier: 3.5-flash-lite answered in 1-4s,
    # 3.8-flash took over 50s. With a paid key, try GEMINI_MODEL=gemini-3.8-flash.
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_FALLBACK_MODEL: str = "gemini-3.1-flash-lite"  # its own free quota, answered in 1-6s
    ANTHROPIC_MODEL: str = "claude-sonnet-4-6"
    LLM_TIMEOUT_SECONDS: int = 25

    # Self-hosters whose database is on a private network can turn this on.
    ALLOW_PRIVATE_HOSTS: bool = False

    # ── Query engine ──────────────────────────────────────────
    # Sized for a 512 MB server: the app itself takes about 190 MB before any data.
    DUCKDB_MEMORY_LIMIT: str = "96MB"
    DUCKDB_CACHE_SIZE: int = 2
    SQL_TIMEOUT_SECONDS: int = 20

    # ── Size limits ───────────────────────────────────────────
    # Cleaning needs several times the file size in memory, and wide text needs the most (see file_limits.py).
    # Raise both on a larger server.
    MAX_UPLOAD_MB: int = 10
    MAX_CELLS: int = 5_000_000  # rows x columns, checked before a compressed file is unpacked

    # ── The demo ──────────────────────────────────────────────
    # A temporary account that needs no sign-up. It is deleted with everything in it after this long.
    GUEST_HOURS: int = 24
    MAX_GUESTS: int = 40
    GUEST_UPLOAD_MB: int = 3

    # ── Behind a proxy ────────────────────────────────────────
    # The header that carries the visitor's address, for example CF-Connecting-IP. Empty means
    # the connecting address is used. Set it only if the proxy always overwrites that header.
    CLIENT_IP_HEADER: str | None = None

    # ── Scheduled jobs ────────────────────────────────────────
    # The server reads connected sources and sends the Brief by itself while it is awake. Off leaves
    # that to the signed requests below. Both may be used: neither repeats what the other has done.
    IN_PROCESS_SCHEDULE: bool = True
    # Signs the requests that start the scheduled jobs. Whatever sends them needs the same value.
    CRON_HMAC_SECRET: str = "dev-hmac-secret-change-in-prod"

    # ── Notifications ─────────────────────────────────────────
    RESEND_API_KEY: str | None = None
    EMAIL_FROM: str | None = None  # an address on a domain verified with Resend

    # ── Observability ─────────────────────────────────────────
    SENTRY_DSN: str | None = None

    # ── MCP ───────────────────────────────────────────────────
    MCP_SERVER_NAME: str = "insightflow"

    # ── Misc ──────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"
    API_PUBLIC_URL: str = "http://localhost:8000"
    # AI calls, whatever they are for. A question takes one or two, an upload two.
    WORKSPACE_DAILY_AI_CEILING: int = 200
    APP_DAILY_AI_CEILING: int = 1000  # all workspaces together
    # Demos, and accounts whose address nobody has confirmed: anyone can make as many as they like. So
    # each gets less, and together they may use only this share of the app's day. The rest is always
    # there for people who have shown who they are.
    UNCONFIRMED_DAILY_AI_CEILING: int = 20
    UNCONFIRMED_SHARE: float = 0.6
    # What the provider allows the whole project, per model. The free tier allows 15. 0 turns it off.
    AI_CALLS_PER_MINUTE: int = 15

    def unsafe_secrets(self) -> list[str]:
        """Names of the secrets that still have the value anyone can read in this repository."""
        names = ["JWT_SECRET_KEY", "ENCRYPTION_KEY"]
        if self.SCHEDULER_MODE == "github_actions":
            names.append("CRON_HMAC_SECRET")
        known = {n: type(self).model_fields[n].default for n in names}
        return [
            n for n in names
            if getattr(self, n).strip() in ("", known[n]) or getattr(self, n).startswith("changeme")
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
