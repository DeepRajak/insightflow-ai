"""Team invites, activity log, goals, load snapshots, delivery, share links, private columns.

Additive only: no existing column or row is changed.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-23 00:00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _id() -> sa.Column:
    return sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _ref(name: str, table: str, on_delete: str | None = "CASCADE", *, nullable: bool = False) -> sa.Column:
    return sa.Column(
        name, UUID(as_uuid=True), sa.ForeignKey(f"{table}.id", ondelete=on_delete), nullable=nullable
    )


def _time(name: str, *, nullable: bool = True, now: bool = False) -> sa.Column:
    default = {"server_default": sa.func.now()} if now else {}
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, **default)


def upgrade() -> None:
    op.add_column("datasets", sa.Column("sensitive_columns", JSONB, nullable=True))
    op.add_column("api_keys", _ref("workspace_id", "workspaces", nullable=True))

    op.create_table(
        "workspace_invites",
        _id(),
        _ref("workspace_id", "workspaces"),
        _ref("invited_by", "users", "SET NULL", nullable=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        _time("expires_at", nullable=False),
        _time("accepted_at"),
        _time("created_at", now=True),
    )
    op.create_index("ix_workspace_invites_workspace_id", "workspace_invites", ["workspace_id"])

    op.create_table(
        "audit_events",
        _id(),
        _ref("workspace_id", "workspaces"),
        _ref("user_id", "users", "SET NULL", nullable=True),
        sa.Column("actor", sa.String(255), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target", sa.Text, nullable=True),
        sa.Column("detail", JSONB, server_default=sa.text("'{}'::jsonb")),
        sa.Column("via", sa.String(20), nullable=False, server_default=sa.text("'web'")),
        _time("created_at", nullable=False),
    )
    op.create_index("ix_audit_events_workspace_time", "audit_events", ["workspace_id", "created_at"])

    op.create_table(
        "goals",
        _id(),
        _ref("workspace_id", "workspaces"),
        _ref("dataset_id", "datasets"),
        _ref("user_id", "users", None),
        sa.Column("metric", sa.String(100), nullable=False),
        sa.Column("grain", sa.String(10), nullable=False),
        sa.Column("target", sa.Float, nullable=False),
        sa.Column("direction", sa.String(10), nullable=False, server_default=sa.text("'at_least'")),
        sa.Column("progress", JSONB, nullable=True),
        _time("created_at", now=True),
    )
    op.create_index("ix_goals_workspace_id", "goals", ["workspace_id"])
    op.create_index("ix_goals_dataset_id", "goals", ["dataset_id"])

    op.create_table(
        "dataset_snapshots",
        _id(),
        _ref("dataset_id", "datasets"),
        _time("loaded_at", nullable=False),
        sa.Column("row_count", sa.Integer, nullable=False),
        sa.Column("state", JSONB, server_default=sa.text("'{}'::jsonb")),
        sa.Column("changes", JSONB, server_default=sa.text("'[]'::jsonb")),
    )
    op.create_index("ix_dataset_snapshots_dataset_id", "dataset_snapshots", ["dataset_id"])

    op.create_table(
        "delivery_channels",
        _id(),
        _ref("workspace_id", "workspaces"),
        _ref("created_by", "users", "SET NULL", nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("config", sa.Text, nullable=False),
        sa.Column("cadence", sa.String(10), nullable=False),
        sa.Column("only_news", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        _time("last_sent_at"),
        _time("last_checked_at"),
        sa.Column("last_error", sa.Text, nullable=True),
        _time("created_at", now=True),
    )
    op.create_index("ix_delivery_channels_workspace_id", "delivery_channels", ["workspace_id"])

    op.create_table(
        "share_links",
        _id(),
        _ref("investigation_id", "investigations"),
        _ref("created_by", "users", "SET NULL", nullable=True),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("include_receipts", sa.Boolean, nullable=False, server_default=sa.true()),
        _time("expires_at"),
        _time("revoked_at"),
        sa.Column("views", sa.Integer, nullable=False, server_default=sa.text("0")),
        _time("created_at", now=True),
    )
    op.create_index("ix_share_links_investigation_id", "share_links", ["investigation_id"])


def downgrade() -> None:
    for table in (
        "share_links", "delivery_channels", "dataset_snapshots", "goals", "audit_events", "workspace_invites",
    ):
        op.drop_table(table)
    op.drop_column("api_keys", "workspace_id")
    op.drop_column("datasets", "sensitive_columns")
