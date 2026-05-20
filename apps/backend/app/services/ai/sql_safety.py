"""AST-based SQL safety validator (sqlparse). Replaces keyword regex per directive §3.1.e."""
from __future__ import annotations

import re

import sqlparse
from sqlparse.sql import Statement
from sqlparse.tokens import DDL, DML, Keyword

FORBIDDEN = {
    "DROP", "DELETE", "UPDATE", "INSERT", "CREATE", "ALTER",
    "TRUNCATE", "EXEC", "EXECUTE", "CALL", "ATTACH", "COPY",
    "PRAGMA", "LOAD", "INSTALL", "GRANT", "REVOKE",
}

# Word-boundary LIMIT detection — matches LIMIT regardless of surrounding
# whitespace (newline, tab, space). Previous version checked " LIMIT " with
# literal spaces and missed `\nLIMIT 100`, producing a double-LIMIT crash.
_LIMIT_RE = re.compile(r"\bLIMIT\b", re.IGNORECASE)


def validate_sql(sql: str) -> tuple[bool, str]:
    """Returns (is_safe, reason_if_unsafe)."""
    if not sql or not sql.strip():
        return False, "Empty SQL"
    stripped = sqlparse.format(sql, strip_comments=True).strip()
    statements = [s for s in sqlparse.parse(stripped) if str(s).strip()]
    if len(statements) != 1:
        return False, f"Expected exactly 1 statement, found {len(statements)}"
    stmt: Statement = statements[0]
    first = stmt.token_first(skip_cm=True)
    if first is None:
        return False, "Empty statement"
    head = first.normalized.upper()
    if head not in ("SELECT", "WITH"):
        return False, f"Only SELECT/WITH allowed (got {head})"
    for token in stmt.flatten():
        if token.ttype in (Keyword, DDL, DML):
            if token.normalized.upper() in FORBIDDEN:
                return False, f"Forbidden keyword: {token.normalized}"
    return True, ""


def enforce_limit(sql: str, max_rows: int = 1000) -> str:
    """Append LIMIT N if no LIMIT clause is already present.

    Uses a word-boundary regex (not a literal " LIMIT " substring) so that
    newline-prefixed LIMIT clauses are detected — otherwise we'd produce
    `SELECT ... LIMIT 100 LIMIT 1000` and DuckDB rejects double-LIMIT.
    """
    stripped = sqlparse.format(sql, strip_comments=True).strip().rstrip(";")
    if _LIMIT_RE.search(stripped):
        return stripped
    return f"{stripped} LIMIT {max_rows}"
