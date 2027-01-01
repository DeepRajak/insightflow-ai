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
# These build lists from lists or text from text, and nothing tells how long the result will be. They take the
# server's memory before DuckDB can count it. No question about a table needs them.
_MULTIPLIES = re.compile(
    r"\b((?:list_|array_)?(?:transform|apply|grade_up)|map_concat|(?:to_)?(?:hex|base64|binary)|bin|url_encode)\"?\s*\(",
    re.IGNORECASE,
)
# SQL inside a string, which none of these checks would see.
_RUNS_TEXT = re.compile(r"\b(query|query_table|json_execute_serialized_sql)\"?\s*\(", re.IGNORECASE)
_MAX_WRITTEN_OUT = 20
# The way past the limits that query_service puts on functions. U&"" spells a name in codes.
_BUILT_IN = re.compile(r"""\bsystem"?\s*\.\s*"?\w+"?\s*[.(]|\bU&["']""", re.IGNORECASE)
# Comments, strings, quoted names and $$ strings, where any character may appear. An E or a $ that ends a
# name does not start a string: reading `DATE'\\'` or `a$$` as one would hide what comes after it.
_QUOTED = re.compile(
    r"""--[^\r\n]*|/\*.*?\*/|(?<![\w$])[eE]'(?:[^'\\]|\\.|'')*'|'(?:[^']|'')*'|"(?:[^"]|"")*"|(?<![\w$])(\$\w*\$).*?\1""",
    re.DOTALL,
)


def _code(sql: str) -> str:
    """The query without comments and without the text in strings. Quoted names stay, because they can name a function."""
    return _QUOTED.sub(lambda m: m[0] if m[0][0] == '"' else " " if m[0][0] in "-/" else "''", sql)


_WORD = re.compile(r'"(?:[^"]|"")*"|\w+|[^\w\s]')
_CONSTANTS = {"null", "true", "false", "date", "timestamp", "interval"}


def _written_out(code: str) -> str | None:
    """Why a list, struct or tuple in the query is refused: made in a loop, or too many items that are not constants.

    It copies every list it holds, for 2,048 rows at once.
    """
    opened: list[list[Any]] = []  # bracket or None for a function call, items with a name in them, has this one a name
    before = ""
    for word in _WORD.findall(code):
        if word in "[{(":
            call = word == "(" and before not in ("row", "select", "then", "else") and (before[:1].isalnum() or before[:1] in '_"')
            opened.append([None if call else word, 0, False])
        elif opened:
            inside = opened[-1]
            if word in "]}),":
                inside[1] += inside[2]
                inside[2] = False
                if inside[0] and inside[1] > _MAX_WRITTEN_OUT:
                    return f"A list in the query can hold up to {_MAX_WRITTEN_OUT} columns. Use fewer, or turn them into rows."
                if word != ",":
                    opened.pop()
                    if opened and inside[1]:
                        opened[-1][2] = True
            elif word == ":":
                inside[2] = False  # that was the name of a field
            elif word.lower() == "for" and inside[0] == "[":
                return "A list made with FOR is not allowed. Use unnest(...) and work on its rows."
            elif (word[0] in '_"' or word[0].isalpha()) and word.lower() not in _CONSTANTS:
                inside[2] = True
        before = word.lower()
    return None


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
    code = _code(sql)
    match = _MULTIPLIES.search(code)
    if match:
        return False, f"Function not allowed: {match.group(1)}. It can fill the server's memory. Use unnest(...) to work on a list."
    match = _RUNS_TEXT.search(code)
    if match:
        return False, f"Function not allowed: {match.group(1)}. Write the query itself instead."
    why = _written_out(code)
    if why:
        return False, why
    if _BUILT_IN.search(code):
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
