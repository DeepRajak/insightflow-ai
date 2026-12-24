"""Migration 0009 on a database that already has rows, up and down.

The first migrations need Postgres, so SQLite starts from the tables of today without the new columns.
"""
from __future__ import annotations

import importlib
import io
import uuid

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.dialects import postgresql

from app.models import Base

endings = importlib.import_module("app.database.migrations.versions.0009_endings")
NEW = {
    "insights": ["retired_at"], "investigations": ["outcome", "outcome_by", "outcome_at"], "audit_events": ["target_id"],
}


@pytest.fixture
def old():
    """Yesterday's database: no new columns, and one investigation of a finding."""
    engine = sa.create_engine("sqlite://", poolclass=sa.pool.StaticPool)
    with engine.connect() as conn:
        tables = sa.MetaData()
        for table in Base.metadata.sorted_tables:
            copy = table.to_metadata(tables)
            for name in NEW.get(table.name, []):
                copy.constraints -= {c for c in copy.foreign_key_constraints if name in c.column_keys}
                copy._columns.remove(copy.c[name])
        tables.create_all(conn)
        ids = {k: uuid.uuid4().hex for k in ("user", "workspace", "dataset", "insight", "investigation")}
        for sql in (
            "INSERT INTO insights (id, dataset_id, workspace_id, kind, severity, narrative, delivered_via) "
            "VALUES (:insight, :dataset, :workspace, 'anomaly', 'warning', 'Revenue fell', '[]')",
            "INSERT INTO investigations (id, workspace_id, dataset_id, user_id, insight_id, title, status, params, steps, result) "
            "VALUES (:investigation, :workspace, :dataset, :user, :insight, 'Why?', 'done', '{}', '[]', '{\"verdict\": \"solid\"}')",
        ):
            conn.execute(sa.text(sql), ids)
        conn.commit()
        yield conn, ids


def _run(conn, step):
    with Operations.context(MigrationContext.configure(conn)):
        step()


def _columns(conn, table):
    return {c["name"] for c in sa.inspect(conn).get_columns(table)}


def test_up_and_down_keeps_the_rows(old):
    conn, ids = old
    before = {t: _columns(conn, t) for t in NEW}
    assert not any(set(names) & before[t] for t, names in NEW.items())
    was = conn.execute(sa.text("SELECT * FROM investigations")).mappings().one()

    _run(conn, endings.upgrade)
    assert {t: _columns(conn, t) for t in NEW} == {t: before[t] | set(names) for t, names in NEW.items()}
    row = conn.execute(sa.text("SELECT * FROM investigations")).mappings().one()
    assert {k: row[k] for k in was} == dict(was) and row["outcome"] is row["outcome_by"] is row["outcome_at"] is None
    [link] = [k for k in sa.inspect(conn).get_foreign_keys("investigations") if k["constrained_columns"] == ["outcome_by"]]
    assert link["referred_table"] == "users" and link["options"] == {"ondelete": "SET NULL"}
    # The indexes and the other references survive the copy SQLite makes.
    assert {i["name"] for i in sa.inspect(conn).get_indexes("investigations")} == {
        i.name for i in Base.metadata.tables["investigations"].indexes}
    assert len(sa.inspect(conn).get_foreign_keys("investigations")) == 5

    conn.execute(sa.text("UPDATE investigations SET outcome = 'Out of stock', outcome_by = :user"), ids)
    conn.execute(sa.text("UPDATE insights SET retired_at = '2026-12-24'"))
    _run(conn, endings.downgrade)
    assert {t: _columns(conn, t) for t in NEW} == before
    assert dict(conn.execute(sa.text("SELECT * FROM investigations")).mappings().one()) == dict(was)
    assert conn.execute(sa.text("SELECT narrative FROM insights")).scalar_one() == "Revenue fell"


def test_postgres_gets_plain_alters():
    out = io.StringIO()
    context = MigrationContext.configure(
        dialect=postgresql.dialect(), opts={"as_sql": True, "output_buffer": out}
    )
    with Operations.context(context):
        endings.upgrade()
        up = out.getvalue()
        endings.downgrade()
    assert "CREATE TABLE" not in out.getvalue() and up.count("ADD COLUMN") == 5
    assert "ADD COLUMN outcome_by UUID" in up and "ADD COLUMN retired_at TIMESTAMP WITH TIME ZONE" in up
    assert "FOREIGN KEY(outcome_by) REFERENCES users (id) ON DELETE SET NULL" in up
    assert out.getvalue().count("DROP COLUMN") == 5


def test_the_chain_has_one_end():
    assert (endings.revision, endings.down_revision) == ("0009", "0008")
