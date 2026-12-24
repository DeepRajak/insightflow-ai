"""Findings that end, what an investigation turned out to be, and which thing a line in the log is about.

Additive only: new nullable columns.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-24 21:30:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("insights", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("audit_events", sa.Column("target_id", UUID(as_uuid=True), nullable=True))
    # In a batch, because SQLite cannot add a reference to a table that exists. On Postgres these are
    # ordinary ALTER statements, and none of them rewrites the table.
    with op.batch_alter_table("investigations") as table:
        table.add_column(sa.Column("outcome", sa.Text, nullable=True))
        table.add_column(sa.Column("outcome_by", UUID(as_uuid=True), nullable=True))
        table.add_column(sa.Column("outcome_at", sa.DateTime(timezone=True), nullable=True))
        table.create_foreign_key(
            "investigations_outcome_by_fkey", "users", ["outcome_by"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("investigations") as table:
        table.drop_constraint("investigations_outcome_by_fkey", type_="foreignkey")
        table.drop_column("outcome_at")
        table.drop_column("outcome_by")
        table.drop_column("outcome")
    op.drop_column("audit_events", "target_id")
    op.drop_column("insights", "retired_at")
