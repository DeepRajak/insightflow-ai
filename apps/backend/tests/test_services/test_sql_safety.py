"""The SQL safety validator: what it lets through, and the tricks it has to catch."""
from __future__ import annotations

import time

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
    # Any character may appear inside quotes and comments
    "SELECT 'a\u00a0b\u200bc' AS \"zero\u200bwidth\" FROM data -- caf\u00e9\u00a0au lait",
    "SELECT caf\u00e9, \u6771\u4eac FROM data",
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
    # DuckDB takes this for one statement that starts with WITH
    "WITH x AS (SELECT 1 AS a) MERGE INTO data USING x ON false WHEN NOT MATCHED THEN INSERT VALUES (1)",
    "PIVOT data ON region",
    'SELECT * FROM "read_text"(\'/etc/passwd\')',
]


@pytest.mark.parametrize("sql", FORBIDDEN)
def test_forbidden_sql_fails(sql: str):
    ok, reason = validate_sql(sql)
    assert not ok, f"Should have been rejected: {sql}"


# ─── Bypass attempts that a list of forbidden words would miss ────────────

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


# DuckDB reads every one of these as a space. A check that looks for "main." does not.
@pytest.mark.parametrize("space", list("\u00a0\u2000\u2003\u2009\u200b\u202f\u205f\u2060\u3000\ufeff\u200d\u00ad\x0b\x0c\x00"))
@pytest.mark.parametrize("sql", ["SELECT * FROM main{}.data", "SELECT{}* FROM data", "SELECT 1 -- it's\nFROM main{}.data -- '"])
def test_unusual_spaces_are_named(sql, space):
    ok, reason = validate_sql(sql.format(space))
    assert not ok and f"U+{ord(space):04X}" in reason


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
    # People write LIMIT on a line of its own. A second one would make DuckDB refuse the query.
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


@pytest.mark.parametrize("sql", [
    "SELECT " + "(" * 600 + "1" + ")" * 600,
    "SELECT " + "+".join(["n"] * 600) + " FROM data",
    "SELECT " + ", ".join(f"a{i}" for i in range(1500)) + " FROM data",
])
def test_a_long_query_does_not_hold_up_the_server(sql):
    """Everyone shares one process, and this runs in it before the query does."""
    start = time.perf_counter()
    validate_sql(sql)
    assert enforce_limit(sql, 5) == f"{sql} LIMIT 5"
    assert time.perf_counter() - start < 0.5


def test_comments_go_and_the_rest_stays_as_it_was_written():
    sql = "SELECT a -- one\n, 'x -- y' AS b /* two */ FROM data;  "
    assert enforce_limit(sql, 5).split() == "SELECT a , 'x -- y' AS b FROM data LIMIT 5".split()
    assert enforce_limit("SELECT 1 AS limit_ -- LIMIT 3") == "SELECT 1 AS limit_ LIMIT 1000"
    assert validate_sql("SELECT 1; ; -- done") == (True, "") and not validate_sql("SELECT 1; SELECT 2;")[0]


# ── Lists and structs written out ─────────────────────────────────────

MANY = ", ".join(f"c{i}" for i in range(21))


@pytest.mark.parametrize("sql", [
    f"SELECT [{MANY}] FROM data", f"SELECT ({MANY}) FROM data", f"SELECT row({MANY}) FROM data",
    "SELECT {" + ", ".join(f"'k{i}': c" for i in range(21)) + "} FROM data",
])
def test_a_list_of_many_columns_is_refused(sql):
    ok, why = validate_sql(sql)
    assert not ok and "up to 20 columns" in why


@pytest.mark.parametrize("sql", [
    f"SELECT [{', '.join(map(str, range(300)))}][1] AS a",
    f"SELECT * FROM data WHERE a IN ({MANY})",
    f"SELECT coalesce({MANY}) FROM data GROUP BY ({MANY})",
    f"SELECT * EXCLUDE ({MANY}) FROM data",
    f"SELECT * FROM data UNPIVOT (v FOR m IN ({MANY}))",
    "SELECT 'hex(', bin, query, substring(a FROM 1 FOR 2) FROM data",
    "SELECT {'a': x, 'b': 1} AS s, [x, y] AS l FROM data",
])
def test_long_lists_of_other_kinds_are_fine(sql):
    assert validate_sql(sql) == (True, "")
