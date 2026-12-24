"""Keep sensitive values away from language models.

A model never works on the real table when some of its columns are private. It gets
the column's name and type, no values. Its SQL runs on the real data for the person,
and again on a copy where each private value is replaced by a stand-in such as
PRIVATE_AA_AAAAB. The model reads the second result. The stand-ins are swapped back
in the finished sentence, after the model is done.

This is safe by construction: the copy is a separate database, so no way of writing the
query can reach the real values. If the two results do not line up (a filter on part of
an email, say), the model is shown nothing and the answer is written by rules.

The same goes for assistants connected over MCP. Private columns are also left out of
investigations, the Brief and shared links, see `profile.build_profile`.
"""
from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import duckdb
import polars as pl

from app.services import query_service
from app.services.ai.sql_safety import enforce_limit, validate_sql
from app.services.profile import mentions, quote
from app.services.query_service import QueryError, QueryResult

KINDS = {
    "email": "Email addresses", "phone": "Phone numbers", "card": "Card or bank numbers",
    "id": "Government or tax ID", "name": "People's names", "address": "Street addresses",
    "birth": "Dates of birth", "ip": "IP addresses", "secret": "Passwords or keys",
    "other": "Marked by your team",
}

# Column names are already lower snake_case here.
_NAMES = [
    ("email", re.compile(r"(^|_)e_?mails?($|_)")),
    ("ip", re.compile(r"(^|_)(ip|ip_?address|ipv4|ipv6)$")),
    ("phone", re.compile(r"(^|_)(phone|mobile|telephone|whatsapp|cell)(_?(no|num|number))?($|_)")),
    ("card", re.compile(r"(^|_)(card|account|iban|routing|sort)_?(no|num|number|code)$|(^|_)(iban|bic|cvv)$")),
    ("id", re.compile(r"(^|_)(ssn|passport|aadhaar|national_?id|tax_?id|nino?|social_security|driving_licen[cs]e)(_|$)|^pan_?(no|number)$")),
    ("birth", re.compile(r"(^|_)(dob|birth_?date|date_of_birth|birthday)$")),
    ("secret", re.compile(r"(^|_)(password|passwd|secret|api_?key|access_?token|auth_?token)($|_)")),
    ("address", re.compile(r"(^|_)(street|address|address_?line_?\d?|billing_address|shipping_address)$")),
    ("name", re.compile(
        r"^(customer|client|user|contact|employee|patient|student|guest|member|buyer|recipient|"
        r"first|last|full|given|family|middle)_?name$|^(surname|forename)$")),
]
# customer_email_status and emails_sent describe an address without holding one.
_ABOUT = re.compile(r"_(count|total|sent|opened|clicked|bounced|rate|pct|cost|fee|type|status|verified|valid|domain|opt_?in|model)$")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"^\+?\d[\d\s().-]{7,17}\d$")
_IP = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
_IBAN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9 ]{11,32}$")
_COUNTED = re.compile(r'\bCOUNT\s*\(\s*(DISTINCT\s+)?"?\w+"?\s*\)', re.IGNORECASE)
_STAND_IN = re.compile(r"PRIVATE_([A-Z]{2})_[A-Z]{5}")

# A column headed just "customer" or "sales_rep" holds people or companies, and one headed "name" can hold
# anything, so for these the values decide.
_PEOPLE = re.compile(
    r"^((primary|main|key|account|sales|support|service|project|team|store|order|billing|shipping|emergency|hiring|"
    r"assigned|reporting|line|area|regional|general|lead)_)*"
    r"(customer|client|contact|buyer|user|employee|patient|student|guest|member|recipient|person|people|rep|"
    r"representative|agent|owner|manager|seller|salesperson|salesman|saleswoman|staff|driver|teacher|instructor|"
    r"doctor|physician|nurse|author|assignee|passenger|tenant|landlord|applicant|candidate|subscriber|donor|payer|"
    r"payee|sender|receiver|cardholder|holder|attendee|participant|consultant|advisor|supervisor|worker|cashier|"
    r"technician|consignee|beneficiary|lead|"
    r"(sold|assigned|created|approved|requested|managed|ordered|handled|signed|reported|submitted|ship|bill)_(by|to))"
    r"s?(_(full_)?names?)?(_?\d)?$"
)
_LETTERS = re.compile(r"[^\W\d_](?:[^\W\d_]|[ ,.'\u2019-])*")
_TITLES = frozenset("mr mrs ms miss mx dr prof sir madam sr sra herr frau shri smt".split())
_COMPANY = frozenset(
    "inc llc ltd limited corp corporation co company gmbh ag sa plc pty pvt bv oy ab srl spa group holdings partners "
    "enterprises industries solutions systems services technologies technology tech software labs media studio studios "
    "agency consulting trading traders logistics foods stores store shop market mart bank insurance hotel hotels "
    "restaurant cafe bakery university college school hospital clinic foundation association council ministry "
    "department international global digital energy motors electronics supplies supply wholesale retail".split()
)
_GIVEN = frozenset(
    "aaron abdul abigail adam adrian ahmed aisha alan albert alejandro alex alexander alexandra ali alice alicia amanda "
    "amelia amina amir amit amy ana anand andrea andreas andrew andy angela anil anita anjali ann anna anne anthony "
    "antonio arjun arthur asha ashley ava barbara beatriz ben benjamin beth bilal bo bob bojan brandon brenda brian "
    "bruno camila carl carla carlos carmen carol caroline catherine cathy charles charlie charlotte chen chloe chris "
    "christian christina christine christopher claire clara claudia cristina cynthia dan daniel daniela david deborah "
    "deepak dennis diana diego dmitri dmitry donald donna dorothy edward elena eli elif elijah elizabeth ella ellen "
    "emily emma eric erik ethan eva evelyn fatima felix fernando fiona frank franz gabriel gary george gina giovanni "
    "giulia grace greg gregory hana hannah hans harold harry hassan heather helen henry hiroshi hugo ian ibrahim igor "
    "ines ingrid irene isaac isabel isabella ivan jack jacob james jamie jan jane janet jason javier jean jeff jeffrey "
    "jennifer jeremy jerry jessica jim jin joan joanna joao joe johan john jon jonathan jordan jorge jose joseph joshua "
    "juan judith julia julian julie jun justin karen karl karim kate katherine kathleen kavita keith kelly ken kenji "
    "kenneth kevin khalid kim kiran klaus kofi kumar kyle lars laura lauren layla lea leah lee leila leo leon li liam "
    "lily linda ling lisa liu logan lucas lucia lucy luis luka luke manuel marco margaret maria mariam marie mario mark "
    "marta martha martin mary mason matteo matthew maya megan mei melissa mia michael michelle miguel mike mina ming "
    "mohamed mohammad mohammed monica mustafa nadia nancy naomi natalia natalie neha nicholas nick nicole nikhil nina "
    "noah nora olga oliver olivia omar oscar owen pablo pamela patricia patrick paul paula pedro peter petra philip "
    "pierre pooja priya rachel rahul raj rajesh ravi raymond rebecca ricardo richard rita robert roberto rohan rohit "
    "ronald rosa ruth ryan sakura sally salma sam samantha samir samuel sandra sanjay sara sarah scott sean sebastian "
    "sergey sergio shreya simon sofia sonia sophia sophie stefan stephanie stephen steve steven sunil suresh susan "
    "svetlana sven tanya tatiana teresa thomas tim timothy tom tomas tony tyler uma valentina vanessa victor victoria "
    "vijay vikram vincent wang wei william xavier yan yasmin yuki yusuf zainab zhang zoe".split()
)


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[ ,.]+", text) if w and w.lower() not in _TITLES]


def _person(text: str) -> bool:
    """Two to five words of letters, beginning and ending with a capital. Some scripts have no capitals or spaces."""
    words = _words(text)
    if not words or not _LETTERS.fullmatch(text) or any(w.lower() in _COMPANY for w in words):
        return False
    if len(words) == 1:
        return text.upper() == text.lower() and 2 <= len(text) <= 5
    return len(words) <= 5 and all(w[0] == w[0].upper() for w in (words[0], words[-1]))


def _given(text: str) -> bool:
    words = _words(text)
    if not words or not _LETTERS.fullmatch(text) or any(w.lower() in _COMPANY for w in words):
        return False
    return words["," in text and len(words) > 1].lower().split("-")[0] in _GIVEN


def _holds_people(column: str, series: pl.Series) -> bool:
    bare = column in ("name", "names")
    if series.dtype != pl.Utf8 or not (bare or _PEOPLE.search(column)):
        return False
    values = [v.strip() for v in series.drop_nulls().unique().head(400).to_list() if v.strip()]
    if not values:
        return False
    people, given = (sum(map(test, values)) / len(values) for test in (_person, _given))
    if bare:  # "Gadget Pro" and "New York" look like people too, so some first names have to be known ones
        return given >= 0.2 and people >= 0.6 or given >= 0.6
    return people >= 0.5 or given >= 0.3


def _luhn(text: str) -> bool:
    digits = [int(c) for c in text if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    odd, even = digits[-1::-2], digits[-2::-2]
    return (sum(odd) + sum(sum(divmod(2 * d, 10)) for d in even)) % 10 == 0


def _kind_from_values(series: pl.Series) -> str | None:
    if not (series.dtype == pl.Utf8 or series.dtype.is_integer()):
        return None
    values = [str(v).strip() for v in series.drop_nulls().unique().head(400).to_list()]
    if len(values) < 3:
        return None

    def share(test: Any) -> float:
        return sum(1 for v in values if test(v)) / len(values)

    if series.dtype.is_integer():
        return "card" if share(_luhn) >= 0.9 else None
    if share(_EMAIL.search) >= 0.05:  # free text with a few addresses in it counts too
        return "email"
    if share(_IP.match) >= 0.8:
        return "ip"
    if share(_IBAN.match) >= 0.8 or share(lambda v: v.replace(" ", "").replace("-", "").isdigit() and _luhn(v)) >= 0.9:
        return "card"
    # Plain digits are more often an order number, so ask for a plus sign or punctuation.
    if share(lambda v: _PHONE.match(v) and re.search(r"[+() ]|-.*-", v) and not re.match(r"\d{4}-\d\d-\d\d", v)) >= 0.8:
        return "phone"
    return None


def detect(df: pl.DataFrame) -> dict[str, str]:
    """{column: kind} for columns that look personal or secret."""
    found: dict[str, str] = {}
    for column in df.columns:
        named = [] if _ABOUT.search(column) else _NAMES
        kind = next((k for k, pattern in named if pattern.search(column)), None)
        kind = kind or _kind_from_values(df[column]) or ("name" if _holds_people(column, df[column]) else None)
        if kind and df[column].null_count() < len(df):
            found[column] = kind
    return found


def refresh(dataset: Any, df: pl.DataFrame) -> None:
    """Mark newly detected columns. Only a person takes a mark away.

    It stays when the column is gone or looks harmless now, because stored answers still hold the old values.

    Call it before the stored schema is replaced: a private column that comes back under
    another name must stay private, so new columns are held back until someone looks.
    """
    marks = dict(getattr(dataset, "sensitive_columns", None) or {})
    before = [c["name"] for c in (dataset.schema_info or {}).get("columns", [])]
    if any(name not in df.columns for name in hidden_columns(dataset)):
        for column in df.columns:
            if column not in before:
                marks.setdefault(column, {"kind": "other", "source": "carried", "hidden": True})
    for column, kind in detect(df).items():
        marks.setdefault(column, {"kind": kind, "source": "detected", "hidden": True})
    dataset.sensitive_columns = marks


def marked_columns(dataset: Any) -> list[str]:
    """Every private column there ever was. Use it for what was stored earlier: a chart can outlive its column."""
    marks = getattr(dataset, "sensitive_columns", None) or {}
    return [name for name, mark in marks.items() if mark.get("hidden")]


def hidden_columns(dataset: Any) -> list[str]:
    """Of the table as it is now, in table order, so a stand-in keeps the same prefix."""
    hidden = set(marked_columns(dataset))
    names = [c["name"] for c in (getattr(dataset, "schema_info", None) or {}).get("columns", [])]
    return [n for n in names if n in hidden]


_reader: duckdb.DuckDBPyConnection | None = None


def _tree(sql: str) -> list[dict[str, Any]] | None:
    """The query as DuckDB itself reads it, without running it. None when it cannot be read."""
    global _reader
    if _reader is None:
        _reader = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "32MB"})
        _reader.execute("SET enable_external_access=false; SET lock_configuration=true")
    with _reader.cursor() as cursor:
        text = cursor.execute(
            "SELECT json_serialize_sql(?::VARCHAR, skip_null := true, skip_empty := true, skip_default := true)", [sql]
        ).fetchone()[0]
    tree = json.loads(text)
    return None if tree["error"] else [statement["node"] for statement in tree["statements"]]


def _parts(tree: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every part of a query, with the name of the place it stands in."""
    left = [("", tree)]
    while left:
        place, part = left.pop()
        if isinstance(part, dict):
            yield place, part
            left += [(f"{place}.{key}" if place == "orders" else key, value) for key, value in part.items()]
        elif isinstance(part, list):
            left += [(place, value) for value in part]


def _sources(ref: dict[str, Any]) -> list[dict[str, Any]]:
    return _sources(ref["left"]) + _sources(ref["right"]) if ref.get("type") == "JOIN" else [ref]


def _called(ref: dict[str, Any]) -> str:
    return (ref.get("alias") or ref.get("table_name") or "").lower()


def _is_whole(ref: dict[str, Any], whole: set[str]) -> bool:
    if ref.get("type") == "BASE_TABLE":
        return ref["table_name"].lower() in whole
    return ref.get("type") == "SUBQUERY" and _passes_on(ref["subquery"]["node"], whole)


def _passes_on(query: dict[str, Any], whole: set[str]) -> bool:
    """Whether a `*` in this query's result brings along every column of the table."""
    if query["type"] == "CTE_NODE":
        return _passes_on(query["child"], whole)
    if query["type"] != "SELECT_NODE":
        return any(_passes_on(query[side], whole) for side in ("left", "right") if side in query)
    stars = {e.get("relation_name", "").lower() for e in query.get("select_list", []) if e.get("class") == "STAR"}
    names = {_called(ref) for ref in _sources(query.get("from_table", {})) if _is_whole(ref, whole)}
    return bool(stars & (names | whole) or names and "" in stars)


# They see only what they are given. Others, such as query('FROM data'), can read the table by themselves.
_PLAIN_SOURCES = ("unnest", "range", "generate_series")


@lru_cache(maxsize=2000)
def _takes_columns_unnamed(sql: str) -> bool:
    """Whether a query can show a column without naming it: a row as one value, `*` under new names, a position."""
    tree = _tree(sql) or _tree(f"SELECT {sql} FROM data")  # a definition is only an expression
    if tree is None:
        return True
    parts = list(_parts(tree))
    refs = [p for _, p in parts if p.get("type") in ("BASE_TABLE", "SUBQUERY", "TABLE_FUNCTION") and "class" not in p]
    queries = [(p["key"].lower(), p["value"]) for place, p in parts if place == "map" and "query" in p.get("value", {})]

    # The table, and every name that stands for all of its columns.
    whole, before = {"data"}, 0
    while before < len(whole):
        before = len(whole)
        whole |= {_called(ref) for ref in refs if _is_whole(ref, whole)} - {""}
        whole |= {name for name, made in queries if _passes_on(made["query"]["node"], whole)}

    if any(ref.get("column_name_alias") and _is_whole(ref, whole) for ref in refs):
        return True
    if any(made.get("aliases") and _passes_on(made["query"]["node"], whole) for _, made in queries):
        return True
    if any(
        ref["type"] == "TABLE_FUNCTION" and ref["function"].get("function_name", "").lower() not in _PLAIN_SOURCES
        for ref in refs
    ):
        return True
    called = {_called(ref) for ref in refs}
    for place, part in parts:
        match part.get("class") or part.get("type"):
            case "STAR":  # in a list of columns each keeps its name, and ORDER BY ALL shows nothing
                if place != "orders.expression" and (place != "select_list" or part.get("columns")):
                    return True
            case "COLUMN_REF":  # d, or main.data, but not d.region
                names = [n.lower() for n in part["column_names"]]
                if names[-1] in whole and (len(names) == 1 or names[0] not in called):
                    return True
            case "SUBQUERY" if "class" in part:
                if part.get("subquery_type") != "EXISTS" and _passes_on(part["subquery"]["node"], whole):
                    return True
            case "SET_OPERATION_NODE" | "RECURSIVE_CTE_NODE":  # the names come from its first query
                if _passes_on(part, whole):
                    return True
            case "POSITIONAL_REFERENCE" | "PIVOT" | "SHOW_REF":
                return True
    return False


def exposes(sql: str, columns: list[str]) -> bool:
    """Whether a result could hold values of these columns under a name that hides it. Counting them is fine."""
    if not columns or not sql.strip():
        return False
    named = _COUNTED.sub("COUNT()", sql)
    # In a join of the table with itself, the second email is called email_1.
    return mentions(named, columns) or mentions(re.sub(r"(_\d+)+\b", "", named), columns) or _takes_columns_unnamed(sql)


def shows_private(sql: str | None, result: dict[str, Any] | None, columns: list[str]) -> bool:
    """For stored results that are about to be made public."""
    return bool(columns) and (
        exposes(sql or "", columns) or any(c in columns for c in (result or {}).get("columns", []))
    )


# ── The copy with stand-ins ───────────────────────────────────────────


def _letters(expr: str, length: int) -> str:
    return " || ".join(
        f"chr(CAST(65 + ({expr} // {26 ** p}) % 26 AS INTEGER))" for p in range(length - 1, -1, -1)
    )


def _prefix(index: int) -> str:
    return chr(65 + index // 26) + chr(65 + index % 26)


def _stand_in(column: str, index: int) -> str:
    """Equal values get equal stand-ins, in the same order, so counts, groups and sorting still work."""
    c = quote(column)
    rank = f"DENSE_RANK() OVER (ORDER BY {c})"
    return f"CASE WHEN {c} IS NULL THEN NULL ELSE 'PRIVATE_{_prefix(index)}_' || {_letters(rank, 5)} END"


async def private_columns(dataset: Any) -> list[str]:
    """Columns of the table as it is now whose values must not reach a model, in table order.

    A column that is not in the analysed schema has not been looked at, so it counts as private.
    """
    conn = await query_service.get_or_load_duckdb(dataset)  # may bring a newer list of private columns
    hidden = set(hidden_columns(dataset))
    known = {c["name"] for c in (getattr(dataset, "schema_info", None) or {}).get("columns", [])}
    table = (await query_service.run_sql(dataset, "SELECT * FROM data LIMIT 0", conn=conn)).columns
    return [c for c in table if c in hidden or (known and c not in known)]


async def _copy(dataset: Any, hidden: list[str]) -> duckdb.DuckDBPyConnection:
    """A locked database of its own, holding only the table with stand-ins."""
    replaced = ", ".join(f"{_stand_in(c, i)} AS {quote(c)}" for i, c in enumerate(hidden))

    real = await query_service.get_or_load_duckdb(dataset)  # not in `build`, which runs as heavy work already

    def make() -> duckdb.DuckDBPyConnection:
        with real.cursor() as cursor:
            # In the same order, so "the first ten" are the same ten.
            frame = cursor.execute(f"SELECT * REPLACE ({replaced}) FROM data ORDER BY rowid").pl()
        return query_service.open_sandbox(frame)

    async def build() -> duckdb.DuckDBPyConnection:
        return await asyncio.to_thread(make)

    return await query_service.companion(dataset, f"private {hidden}", build)


async def _run_on_copy(dataset: Any, sql: str, hidden: list[str], max_rows: int) -> QueryResult:
    ok, reason = validate_sql(sql)
    if not ok:
        raise QueryError(f"SQL rejected: {reason}")
    return await query_service.run_sql(
        dataset, enforce_limit(sql, max_rows + 1), max_rows=max_rows, conn=await _copy(dataset, hidden)
    )


async def run_on_copy(dataset: Any, sql: str, *, max_rows: int = query_service.MAX_ROWS) -> QueryResult:
    """Run SQL where private values cannot appear. Without private columns this is the real table."""
    hidden = await private_columns(dataset)
    if not hidden:
        return await query_service.run_untrusted_sql(dataset, sql, max_rows=max_rows)
    return await _run_on_copy(dataset, sql, hidden, max_rows)


@dataclass
class Safe:
    """What a model may read of a result. `rows` is None when it may read nothing."""

    rows: list[list[Any]] | None
    real: dict[str, str] = field(default_factory=dict)  # stand-in to value

    def restore(self, text: str) -> str | None:
        """Put the real values back. None if a stand-in was garbled and cannot be resolved."""
        out = _STAND_IN.sub(lambda m: self.real.get(m.group(), m.group()), text)
        return None if "PRIVATE_" in out else out


def _key(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{float(value):.9g}"
    return str(value)


async def _real_values(dataset: Any, hidden: list[str], rows: list[list[Any]]) -> dict[str, str]:
    """Look up the values behind the stand-ins that appear in a result."""
    seen = {m.group() for row in rows for v in row if isinstance(v, str) for m in _STAND_IN.finditer(v)}
    out: dict[str, str] = {}
    for i, column in enumerate(hidden):
        labels = sorted(s for s in seen if s.startswith(f"PRIVATE_{_prefix(i)}_"))
        if not labels:
            continue
        listed = ", ".join(f"'{s}'" for s in labels)
        res = await query_service.run_sql(
            dataset,
            f"SELECT DISTINCT label, value FROM (SELECT {_stand_in(column, i)} AS label, "
            f"CAST({quote(column)} AS VARCHAR) AS value FROM data) WHERE label IN ({listed})",
            max_rows=len(labels),
        )
        out |= dict(res.rows)
    return out


async def for_model(dataset: Any, sql: str, result: QueryResult) -> Safe:
    """The version of `result` that may be sent to a model."""
    hidden = await private_columns(dataset)
    if not hidden:
        # The result can be from before a private column was dropped.
        gone = shows_private(sql, {"columns": result.columns}, marked_columns(dataset))
        return Safe(None if gone else result.rows)
    try:
        copy = await _run_on_copy(dataset, sql, hidden, query_service.MAX_ROWS)
        real = await _real_values(dataset, hidden, copy.rows)
    except QueryError:
        return Safe(None)

    def restored(value: Any) -> str:
        return _STAND_IN.sub(lambda m: real.get(m.group(), m.group()), value) if isinstance(value, str) else _key(value)

    same = Counter(tuple(map(_key, r)) for r in result.rows) == Counter(tuple(map(restored, r)) for r in copy.rows)
    return Safe(copy.rows, real) if same else Safe(None)


# These are about names in the query. The others are about a value, and can quote it in many ways.
_ABOUT_NAMES = ("Binder Error", "Catalog Error", "Parser Error")
_ADVICE = {
    "Conversion Error": "A value could not be read as the type the query asks for. TRY_CAST leaves such values empty.",
    "Out of Range Error": "A number or date is too large for its type. Cast it to DOUBLE before calculating.",
}


def safe_error(dataset: Any, message: str, sql: str) -> str:
    """A database error that quotes no value, for a dataset with private columns. It keeps its kind and its place."""
    if not hidden_columns(dataset):
        return message
    found = re.match(r"[A-Z][A-Za-z ]{2,40} Error(?=:)", message)
    kind = found.group() if found else "Error"
    # PIVOT turns values into column names.
    if kind in _ABOUT_NAMES and not re.search("pivot", sql, re.IGNORECASE):
        return message
    advice = _ADVICE.get(kind, "A value does not suit the function or type it is used with.")
    safe = f"{kind}: {advice} It is not shown here, because this dataset has private columns."
    # The place repeats a line of the query. An error made by the query itself can only look like one.
    place = re.search(r"\nLINE \d+: (.*)\n *\^$", message)
    line = place.group(1).removeprefix("...").removesuffix("...").strip() if place else ""
    return f"{safe}\n{place.group()}" if line and line in sql else safe
