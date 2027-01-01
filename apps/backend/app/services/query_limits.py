"""Limits on what one query may take, for what DuckDB does not limit itself: long values and turns.

`query_service` puts both to use.
"""
from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar
from weakref import WeakValueDictionary

import duckdb
import pyarrow as pa
import pyarrow.compute as pc

T = TypeVar("T")

# ── Functions that build long values ──────────────────────────────────

# `repeat('x', 1000000)` turns a small number into a value of any size. DuckDB works out 2,048 rows at once and does
# not count that text towards its memory limit, so one such query could end the process. It cannot be interrupted in
# the middle of those rows either, so the size has to be known before. A macro of the same name is found first. The
# validator refuses `system.`, which is the only way to call the function behind it.
LONGEST = 5000
TOO_LONG = (
    f"A text or list in this query is too long. Keep each one under {LONGEST:,} characters or items. "
    "A longer series works as a table: FROM generate_series(...)."
)
NO_ROOM = "This query needs more memory than the server has. Add a filter, or group into fewer rows."

MAX_AT_ONCE = 16_000_000  # bytes that one function may build for the 2,048 rows
# Of the 512 MB on the free server. The rest is for what is going on at the same time.
MEMORY_CEILING = 400_000_000
_SMALL = 1000  # bytes for one row. 2,048 of these never matter, so they are not added up


def resident_bytes() -> int:
    """Memory this process takes now. 0 where that is not in a file, as on Windows."""
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, AttributeError):
        return 0


def _no_room(sizes: pa.ChunkedArray) -> pa.ChunkedArray:
    """Called by DuckDB before it builds values of these sizes, for all the rows it works on together."""
    total = pc.sum(sizes).as_py() or 0
    # Checked each time, because twenty columns can each stay under the first limit.
    if total > MAX_AT_ONCE or (total > MAX_AT_ONCE // 16 and resident_bytes() + total > MEMORY_CEILING):
        raise ValueError(NO_ROOM)
    return pa.array([False] * len(sizes), pa.bool_())


_OPTIONS = ("", "i", "c", "s", "m", "g", "gi", "ig")  # those with a g are for regexp_replace


def _capped(name: str, *forms: tuple[str, str | None, str], written: str = "") -> str:
    """`forms` are (arguments, when to refuse, bytes it will take for one row).

    A macro is pasted into the query, and its arguments with it, once for each time they are named. Ten functions
    around each other would make a query of millions of parts. So the arguments go into a struct, `x`, and are
    written once. Those in `written` stay out, because DuckDB wants to see them as they are: a pattern, for one.
    """
    def form(args: str, refuse: str | None, size: str) -> str:
        names = args.split(", ")
        moved = [a for a in names if a not in written.split()]

        def of_x(sql: str) -> str:
            return re.sub(rf"(?<![\w'.])({'|'.join(moved)})(?![\w'])", r"x.\1", sql)

        call = f'system.main."{name}"({of_x(args)})'
        if names[-1] == "o":  # DuckDB only makes the macro when the options of a pattern are written out
            given = " ".join(f"WHEN '{o}' THEN {call[:-2]}'{o}')" for o in _OPTIONS if name == "regexp_replace" or "g" not in o)
            call = f"CASE o {given} ELSE error('Use one of these options for a pattern: i, c, s or m.') END"
        first = f"WHEN {of_x(refuse)} THEN error('{TOO_LONG}') " if refuse else ""
        checked = f"CASE {first}WHEN {_room(of_x(size))} THEN NULL ELSE {call} END"
        return f"({args}) AS {_once(', '.join(f'{a} := {a}' for a in moved), checked)}"

    return f'CREATE MACRO "{name}"' + ", ".join(form(*f) for f in forms)


def _room(size: str) -> str:
    """Sizes are added up in Python only when a row is not small, because that takes longer than most queries."""
    return f"CASE WHEN {size} > {_SMALL} THEN _no_room(({size})::BIGINT) ELSE false END"


def _once(fields: str, body: str) -> str:
    """`body`, in which `x` is a struct of these."""
    row = f"system.main.list_value(system.main.struct_pack({fields}))"
    return f"system.main.list_extract(system.main.list_transform({row}, lambda x: {body}), 1)"


def _names(n: int) -> str:
    return ", ".join(f"a{i}" for i in range(n))


def _past(steps: int) -> str:
    """Whether a series goes further than this. That can be past the last date there is."""
    return f"CASE WHEN a + s > a THEN TRY(a + s * {steps}) < b ELSE TRY(a + s * {steps}) > b END"


_SERIES = (
    ("b", f"b > {LONGEST}", "8 * b"),
    ("a, b", f"b - a > {LONGEST}", "8 * (b - a)"),
    # With dates the number of steps is not a subtraction.
    ("a, b, s", _past(LONGEST), f"8 * CASE WHEN {_past(400)} THEN {LONGEST} WHEN {_past(100)} THEN 400 ELSE 100 END"),
)


def _all(n: int) -> str:
    """Each argument by itself, because the text of them together would be a copy."""
    return " + ".join(f"coalesce(strlen(a{i}::VARCHAR), 0)" for i in range(n)) or "0"


def _filled(name: str, mark: str, wide: str) -> str:
    """A width of five digits is refused, or one that is itself an argument. The pattern can name an argument twice."""
    times = f"(1 + strlen(f) - strlen(system.main.replace(f, '{mark}', '')))"
    return _capped(name, *(
        (f"f, {_names(n)}" if n else "f", f"regexp_matches(f, '{wide}')", f"{times} * ({_all(n)})") for n in range(13)
    ))


# 16 bytes for each piece of a text that is cut at a separator. Counted only when it can matter.
_PIECES = (
    "CASE WHEN strlen(s) > 60 THEN 16 * CASE WHEN p = '' THEN strlen(s) ELSE "
    "1 + (strlen(s) - strlen(system.main.replace(s, p, ''))) // greatest(strlen(p), 1) END ELSE 0 END"
)
# How often a pattern matches is not known before. One piece for every four characters is more than words have.
_MATCHES = "4 * strlen(s)"
_ITEMS = "system.main.list_aggregate(system.main.list_transform(l, lambda y: {}), 'sum')"
_GROWN = "CASE WHEN strlen(s) * strlen(b) > 20000 THEN strlen(s) * (strlen(b) + 1) ELSE 0 END"
_REPLACED = (
    "CASE WHEN strlen(s) * strlen(b) > 1000 THEN strlen(s) + strlen(b) * "
    "((strlen(s) - strlen(system.main.replace(s, a, ''))) // greatest(strlen(a), 1)) ELSE 0 END"
)

CAPS = [
    _capped("repeat", ("s, n", f"len(s) * n > {LONGEST}", "strlen(s::VARCHAR) * n")),
    _capped("lpad", ("s, n, c", f"n > {LONGEST}", "n")),
    _capped("rpad", ("s, n, c", f"n > {LONGEST}", "n")),
    _capped("bitstring", ("s, n", f"n > {LONGEST}", "n")),
    _capped("range", *_SERIES),
    _capped("generate_series", *_SERIES),
    *(
        _capped(f, ("l, n", f"n > {LONGEST}", "16 * n"), ("l, n, v", f"n > {LONGEST}", "n * (16 + strlen(v::VARCHAR))"))
        for f in ("list_resize", "array_resize")
    ),
    _filled("format", "{", r"\{[^{}]*(\d{5}|:[^{}]*\{)"),
    _filled("printf", "%", r"%[^a-zA-Z%]*(\d{5}|\*)"),
    _capped("replace", ("s, a, b", f"strlen(b) > 20 AND strlen(s) * strlen(b) > {LONGEST * 20}", _REPLACED)),
    _capped("regexp_replace", ("s, r, b", None, _GROWN), ("s, r, b, o", None, _GROWN), written="r o"),
    # Joined to itself a few times, a text doubles each time. Weighing what is added is enough to stop that, and
    # costs nothing for the constants in `a || ' ' || b`. Four times, because every step copies what came before.
    'CREATE MACRO "||"(a, b) AS system.main."||"(a, '
    + _once("b := b", f"CASE WHEN {_room('4 * strlen(x.b::VARCHAR)')} THEN NULL ELSE x.b END") + ")",
    *(
        _capped(f, *((_names(n), None, _all(n)) for n in range(least, most)))
        for f, least, most in (
            ("concat", 1, 17), ("concat_ws", 2, 17),
            ("list_concat", 1, 5), ("list_cat", 1, 5), ("array_concat", 1, 5), ("array_cat", 1, 5),
        )
    ),
    _capped("flatten", ("l", None, "16 * " + _ITEMS.format("len(y)"))),
    *(_capped(f, *((_names(n), None, f"4 * ({_all(n)})") for n in range(1, 9))) for f in ("list_zip", "array_zip")),
    _capped("map", ("k, v", None, "48 * len(k)")),
    _capped("map_from_entries", ("l", None, "48 * len(l)")),
    *(_capped(f, ("s, p", None, _PIECES)) for f in ("string_split", "str_split", "split", "string_to_array")),
    *(
        _capped(f, ("s, r", None, _MATCHES), ("s, r, o", None, _MATCHES), written="r o")
        for f in ("regexp_split_to_array", "string_split_regex", "str_split_regex")
    ),
    _capped(
        "regexp_extract_all",
        ("s, r", None, _MATCHES), ("s, r, g", None, _MATCHES), ("s, r, g, o", None, _MATCHES), written="r g o",
    ),
    _capped("array_to_string", ("l, p", None, _ITEMS.format("strlen(y::VARCHAR) + strlen(p)")), written="p"),
]


def put_limits(conn: duckdb.DuckDBPyConnection) -> None:
    conn.create_function("_no_room", _no_room, ["BIGINT"], "BOOLEAN", type="arrow", null_handling="special")  # type: ignore[arg-type]
    for macro in CAPS:
        conn.execute(macro)


# ── Turns ─────────────────────────────────────────────────────────────

AT_ONCE = 3
# Queries written by a person or a model have threads of their own. On the shared ones, a few slow
# queries would hold up uploads, sign-ins and everything else that needs a thread.
_threads = ThreadPoolExecutor(AT_ONCE, thread_name_prefix="sql")
_places = asyncio.Semaphore(AT_ONCE)
_workspaces: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


async def start_in_turn(work: Callable[[], T], workspace: str, patience: float) -> asyncio.Future[T]:
    """Start a query when it is its turn: one at a time for a workspace, three in all, first come first served.

    Raises TimeoutError when that takes too long. The turn ends with the query, and not when nobody waits
    for it any more, because one that is being stopped still takes a thread and memory. Nothing waits for
    anything else during a turn, so turns cannot block each other.
    """
    own = _workspaces.setdefault(workspace, asyncio.Lock())
    async with asyncio.timeout(patience):
        # Its own workspace first, so that ten queries of one workspace wait for one place and not for three.
        await own.acquire()
        try:
            await _places.acquire()
        except BaseException:
            own.release()
            raise

    def over(_: object = None) -> None:
        _places.release()
        own.release()

    try:
        running = asyncio.get_running_loop().run_in_executor(_threads, work)
    except BaseException:
        over()
        raise
    running.add_done_callback(over)
    return running
