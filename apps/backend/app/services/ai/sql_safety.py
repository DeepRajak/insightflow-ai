"""SQL safety validator.

First of two layers: this gives a clear error for anything that is not a single
read-only query. The second layer is the locked DuckDB in query_service, which
has no file or network access even if something slips past this one.
"""
from __future__ import annotations

import re
import unicodedata
from itertools import pairwise
from typing import Any

import duckdb
from sqlparse import lexer
from sqlparse.tokens import DDL, DML, Comment, Keyword

FORBIDDEN = {
    "DROP", "DELETE", "UPDATE", "INSERT", "CREATE", "ALTER",
    "TRUNCATE", "EXEC", "EXECUTE", "CALL", "ATTACH", "COPY",
    "PRAGMA", "LOAD", "INSTALL", "GRANT", "REVOKE", "MERGE",
}

_FILE_FUNCTIONS = re.compile(
    r"\b(read_\w+|\w+_scan|glob|sniff_csv|parquet_\w+|getenv|duckdb_secrets|which_secret|"
    # Each step can double the text before it, so thirty steps make a gigabyte.
    r"(?:list_|array_)?reduce)\"?\s*\(",
    re.IGNORECASE,
)
# The way past the limits that query_service puts on functions. U&"" spells a name in codes.
_BUILT_IN = re.compile(r"""\bsystem"?\s*\.\s*"?\w+"?\s*[.(]|\bU&["']""", re.IGNORECASE)
_STRING = re.compile(r"'(?:[^']|'')*'")
# Comments, strings, quoted names and $$ strings, where any character may appear.
_QUOTED = re.compile(r"""--[^\r\n]*|/\*.*?\*/|[eE]'(?:[^'\\]|\\.|'')*'|'(?:[^']|'')*'|"(?:[^"]|"")*"|(\$\w*\$).*?\1""", re.DOTALL)


def _read(sql: str) -> list[tuple[Any, str]]:
    """The query as (kind, text), without comments.

    Only sqlparse's lexer is used. Its parser took seconds for a long query or one with many brackets, and
    everyone's requests wait meanwhile.
    """
    return [
        (kind, text) if kind not in Comment else (None, "\n" if text.endswith("\n") else " ")
        for kind, text in lexer.tokenize(sql)
    ]


def _hidden_character(sql: str) -> str | None:
    """A space or invisible character outside quotes that DuckDB skips and a reader does not see.

    `main<U+200B>.data` looks like one word to every check written for ordinary spaces.
    """
    for ch in _QUOTED.sub("''", sql):
        if ch in " \t\r\n":
            continue
        if ch.isspace() or unicodedata.category(ch) in ("Cc", "Cf", "Cn", "Co", "Cs", "Zs", "Zl", "Zp"):
            return f"U+{ord(ch):04X}"
    return None


def _statement_types(sql: str) -> list[duckdb.StatementType] | None:
    """What DuckDB itself reads the text as. None when it cannot: running it gives the better message."""
    try:
        return [s.type for s in duckdb.extract_statements(sql)]
    except duckdb.Error:
        return None


def validate_sql(sql: str) -> tuple[bool, str]:
    """Returns (is_safe, reason_if_unsafe)."""
    if not sql or not sql.strip():
        return False, "Empty SQL"
    if re.search("[\ud800-\udfff]", sql):
        return False, "There is a broken character in the query. Delete it and type it again."
    hidden = _hidden_character(sql)
    if hidden:
        return False, f"There is an invisible or unusual space ({hidden}) in the query. Delete it and type a normal space."
    read = _read(sql)
    words = [(kind, text) for kind, text in read if text.strip()]
    texts = [text for _, text in words]
    statements = sum(before == ";" != text for before, text in pairwise([";", *texts]))
    if statements != 1:
        return False, f"Expected exactly 1 statement, found {statements}"
    head = next(text for text in texts if text != ";").upper()
    if head not in ("SELECT", "WITH"):
        return False, f"Only SELECT/WITH allowed (got {head[:40]})"
    for kind, text in words:
        if kind in (Keyword, DDL, DML) and text.upper() in FORBIDDEN:
            return False, f"Forbidden keyword: {text.upper()}"
    stripped = "".join(text for _, text in read)
    match = _FILE_FUNCTIONS.search(stripped)
    if match:
        return False, f"Function not allowed: {match.group(1)}"
    if _BUILT_IN.search(_STRING.sub("''", stripped)):
        return False, "Call functions by their plain name, without system. or U& in front"
    # The checks above read the text with another parser. This one asks the engine that will run it.
    types = _statement_types(sql)
    if types is not None and types != [duckdb.StatementType.SELECT]:
        return False, "Only one SELECT statement is allowed"
    return True, ""


def enforce_limit(sql: str, max_rows: int = 1000) -> str:
    """Append LIMIT N unless the outermost query already has one.

    A LIMIT inside a subquery or CTE does not bound the final result, so only
    tokens at parenthesis depth zero count.
    """
    words = _read(sql)
    stripped = "".join(text for _, text in words).strip().rstrip("; \t\r\n")
    depth = 0
    for kind, text in words:
        if text == "(":
            depth += 1
        elif text == ")":
            depth -= 1
        elif depth == 0 and kind is not None and kind in Keyword and text.upper() == "LIMIT":
            return stripped
    return f"{stripped} LIMIT {max_rows}"
