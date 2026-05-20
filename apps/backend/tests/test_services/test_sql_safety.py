"""Fuzz suite for the SQL safety validator.

Per directive §3.1.e and Phase 7 review checklist — the regex blocklist v2.0
approach was REPLACED. This file proves the AST-based validator catches every
class of bypass that broke the old approach.
"""
from __future__ import annotations

import pytest

from app.services.ai.sql_safety import enforce_limit, validate_sql


# ─── Allowed queries (should pass) ─────────────────────────────────────────

ALLOWED = [
    "SELECT * FROM data",
    "SELECT * FROM data LIMIT 10",
    "SELECT col1, col2 FROM data WHERE col1 > 0",
    "WITH t AS (SELECT 1) SELECT * FROM t",
    "SELECT COUNT(*) FROM data",
    "SELECT region, SUM(amount) FROM data GROUP BY region",
    "SELECT region, SUM(amount) FROM data GROUP BY region ORDER BY 2 DESC LIMIT 5",
    # SELECT with subquery
    "SELECT * FROM (SELECT col FROM data) AS x",
    # WITH … SELECT
    "WITH ranked AS (SELECT *, ROW_NUMBER() OVER () AS rn FROM data) SELECT * FROM ranked WHERE rn <= 10",
    # Trailing semicolon
    "SELECT 1;",
    # Whitespace
    "  SELECT * FROM data  ",
    # All lowercase
    "select * from data",
    # Mixed case
    "SeLeCt * FROM data",
    # Multiline with comments
    "-- this is the lede\nSELECT 1",
    "SELECT 1 /* inline comment */ FROM data",
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed_sql_passes(sql: str):
    ok, reason = validate_sql(sql)
    assert ok, f"Expected to pass, got: {reason}\nSQL: {sql}"


# ─── Forbidden DDL/DML (should fail) ───────────────────────────────────────

FORBIDDEN = [
    "DROP TABLE users",
    "DELETE FROM data",
    "UPDATE data SET col = 0",
    "INSERT INTO data VALUES (1, 2)",
    "CREATE TABLE foo (x INT)",
    "ALTER TABLE data DROP COLUMN col",
    "TRUNCATE TABLE data",
    "ATTACH DATABASE 'evil.db' AS evil",
    "COPY data TO '/etc/passwd'",
    "PRAGMA table_info(data)",
    "LOAD spatial",
    "INSTALL spatial",
    "GRANT ALL ON data TO public",
    "REVOKE ALL ON data FROM public",
    "EXEC sp_dangerous",
    "CALL stored_proc()",
]


@pytest.mark.parametrize("sql", FORBIDDEN)
def test_forbidden_sql_fails(sql: str):
    ok, reason = validate_sql(sql)
    assert not ok, f"Should have been rejected: {sql}"


# ─── Bypass attempts the old regex blocklist missed ───────────────────────

@pytest.mark.parametrize(
    "sql,reason_hint",
    [
        # Multi-statement
        ("SELECT 1; DROP TABLE users", "1 statement"),
        ("SELECT 1; SELECT 2", "1 statement"),
        # Comment-hidden injection
        ("SELECT 1 /* nope */; DROP TABLE x", "1 statement"),
        ("SELECT 1 -- and now\n; DELETE FROM data", "1 statement"),
        # SQL injection-style nested DML
        ("SELECT * FROM data WHERE 1=1; DELETE FROM data; --", "1 statement"),
        # Mixed-case bypass attempts
        ("dRoP TABLE users", "SELECT/WITH"),
        # Empty / whitespace-only
        ("", "Empty"),
        ("   ", "Empty"),
        ("; ;", ""),
        # Pure DDL
        ("ALTER TABLE", "SELECT/WITH"),
        # SHOW / DESCRIBE etc. — not in our allowlist
        ("SHOW TABLES", "SELECT/WITH"),
        ("EXPLAIN SELECT * FROM data", "SELECT/WITH"),
    ],
)
def test_bypass_attempts_rejected(sql: str, reason_hint: str):
    ok, reason = validate_sql(sql)
    assert not ok, f"Should be blocked: {sql!r}"
    if reason_hint:
        assert reason_hint.lower() in reason.lower(), (
            f"Expected reason to mention {reason_hint!r}, got {reason!r}"
        )


# ─── enforce_limit ─────────────────────────────────────────────────────────

def test_enforce_limit_appends_when_absent():
    out = enforce_limit("SELECT * FROM data")
    assert "LIMIT 1000" in out


def test_enforce_limit_does_not_double_when_present():
    sql = "SELECT * FROM data LIMIT 5"
    out = enforce_limit(sql)
    # Count occurrences of LIMIT — should be 1, not 2
    assert out.upper().count("LIMIT") == 1


def test_enforce_limit_strips_trailing_semicolon():
    out = enforce_limit("SELECT 1;")
    assert not out.endswith(";")


def test_enforce_limit_respects_custom_max():
    out = enforce_limit("SELECT * FROM data", max_rows=50)
    assert "LIMIT 50" in out


def test_enforce_limit_case_insensitive():
    out = enforce_limit("select * from data limit 5")
    assert out.upper().count("LIMIT") == 1


def test_enforce_limit_detects_newline_prefixed_limit():
    # Regression: the Monaco SQL editor produces multi-line SQL where LIMIT
    # is on its own line. Previously the substring " LIMIT " check failed
    # and we appended a second LIMIT, crashing DuckDB.
    sql = "SELECT *\nFROM data\nLIMIT 100"
    out = enforce_limit(sql)
    assert out.upper().count("LIMIT") == 1, f"Expected single LIMIT, got: {out!r}"


def test_enforce_limit_detects_tab_prefixed_limit():
    sql = "SELECT *\n\tLIMIT\t50"
    out = enforce_limit(sql)
    assert out.upper().count("LIMIT") == 1, f"Expected single LIMIT, got: {out!r}"


def test_enforce_limit_does_not_match_limit_inside_identifier():
    # A column or alias literally called "limit_amount" must NOT be treated as
    # an existing LIMIT clause — \b boundaries handle this.
    sql = "SELECT limit_amount FROM data"
    out = enforce_limit(sql)
    assert "LIMIT 1000" in out.upper(), f"Should have appended LIMIT, got: {out!r}"
