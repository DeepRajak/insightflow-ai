"""Evidence, verified answers, investigations, snooze that ends, dataset notes.

Additive only: no existing column or row is changed. The ai_query_cache table is
no longer used by the application and is left in place on purpose.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-23 00:00:00
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("queries", sa.Column("evidence", JSONB, nullable=True))
    op.add_column("queries", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "queries",
        sa.Column(
            "verified_by", UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
    )
    op.create_index(
        "idx_queries_verified", "queries", ["dataset_id", "verified_at"],
        postgresql_where=sa.text("verified_at IS NOT NULL"),
    )

    op.add_column("datasets", sa.Column("context_notes", sa.Text, nullable=True))
    op.add_column("datasets", sa.Column("pulse", JSONB, nullable=True))

    op.add_column("insights", sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column("insights", sa.Column("fingerprint", sa.String(64), nullable=True))
    op.create_index("ix_insights_fingerprint", "insights", ["fingerprint"])

    op.create_table(
        "investigations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "workspace_id", UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "dataset_id", UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "insight_id", UUID(as_uuid=True),
            sa.ForeignKey("insights.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'queued'")),
        sa.Column("params", JSONB, server_default=sa.text("'{}'::jsonb")),
        sa.Column("steps", JSONB, server_default=sa.text("'[]'::jsonb")),
        sa.Column("result", JSONB, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_investigations_workspace_id", "investigations", ["workspace_id"])
    op.create_index("ix_investigations_dataset_id", "investigations", ["dataset_id"])


def downgrade() -> None:
    op.drop_table("investigations")
    op.drop_index("ix_insights_fingerprint", table_name="insights")
    op.drop_column("insights", "fingerprint")
    op.drop_column("insights", "snoozed_until")
    op.drop_column("datasets", "pulse")
    op.drop_column("datasets", "context_notes")
    op.drop_index("idx_queries_verified", table_name="queries")
    op.drop_column("queries", "verified_by")
    op.drop_column("queries", "verified_at")
    op.drop_column("queries", "evidence")
