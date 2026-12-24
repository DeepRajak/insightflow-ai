"""Ending sessions, confirmed addresses, saved clean data, dashboard link expiry, and indexes for common reads.

Additive only: new nullable columns and new indexes.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-24 12:00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

COLUMNS = [
    ("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)),
    ("users", sa.Column("token_version", sa.Integer, nullable=True)),
    ("datasets", sa.Column("clean_path", sa.Text, nullable=True)),
    ("datasets", sa.Column("source_error", sa.Text, nullable=True)),
    ("datasets", sa.Column("last_scanned_at", sa.DateTime(timezone=True), nullable=True)),
    ("dashboards", sa.Column("share_expires_at", sa.DateTime(timezone=True), nullable=True)),
    ("dashboards", sa.Column("share_queries", sa.Boolean, nullable=True)),
]
INDEXES = [
    ("ix_queries_dataset_created", "queries", ["dataset_id", "created_at"]),
    ("ix_workspaces_owner_id", "workspaces", ["owner_id"]),
    ("ix_workspace_members_user_id", "workspace_members", ["user_id"]),
    ("ix_dataset_snapshots_dataset_loaded", "dataset_snapshots", ["dataset_id", "loaded_at"]),
]


def upgrade() -> None:
    for table, column in COLUMNS:
        op.add_column(table, column)
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
    for table, column in reversed(COLUMNS):
        op.drop_column(table, column.name)
