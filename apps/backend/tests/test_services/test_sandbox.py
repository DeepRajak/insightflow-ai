"""SQL runs on a locked database: no files, no network, no runaway queries."""
from __future__ import annotations

import asyncio
import threading
import time
import uuid
from types import SimpleNamespace

import duckdb
import polars as pl
import pytest
import pytest_asyncio

from app.config import settings
from app.services import query_limits, query_service
from app.services.ai.sql_safety import enforce_limit, validate_sql
from app.services.query_service import QueryError


@pytest_asyncio.fixture
async def dataset():
    ds = SimpleNamespace(id=uuid.uuid4())
    await query_service.prime(ds, pl.DataFrame({"n": list(range(3000)), "x": [float("nan")] * 3000}))
    yield ds
    query_service.evict_dataset(str(ds.id))


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_text('{path}')",
    "SELECT * FROM '{path}'",
    "SELECT * FROM read_csv_auto('{path}')",
    "SELECT * FROM glob('{path}')",
    "COPY data TO '{path}.out'",
    "SET enable_external_access=true",
    "ATTACH '{path}.db'",
    "INSTALL httpfs",
])
async def test_sandbox_blocks_files_even_without_the_validator(dataset, tmp_path, sql):
    secret = tmp_path / "secret.csv"
    secret.write_text("a\ntop secret")
    with pytest.raises(QueryError):
        await query_service.run_sql(dataset, sql.format(path=secret.as_posix()))
    assert [p.name for p in tmp_path.iterdir()] == ["secret.csv"]


async def test_python_variables_are_out_of_reach(dataset):
    leaked = pl.DataFrame({"a": [1]})  # noqa: F841
    with pytest.raises(QueryError):
        await query_service.run_sql(dataset, "SELECT * FROM leaked")


def test_validator_names_the_problem():
    assert validate_sql("SELECT * FROM read_text('/etc/passwd')") == (False, "Function not allowed: read_text")
    assert validate_sql("SELECT 1; SELECT 2")[0] is False
    assert validate_sql('WITH t AS (SELECT 1 AS a) SELECT a FROM t')[0] is True


async def test_results_are_capped_and_json_safe(dataset):
    res = await query_service.run_untrusted_sql(dataset, "SELECT n, x FROM data")
    assert len(res.rows) == 1000 and res.truncated
    assert res.rows[0] == [0, None]


async def test_slow_queries_are_stopped(dataset, monkeypatch):
    monkeypatch.setattr(settings, "SQL_TIMEOUT_SECONDS", 0.3)
    with pytest.raises(QueryError, match="was stopped"):
        await query_service.run_sql(dataset, "SELECT SUM(sin(a.n * b.n + c.n)) FROM data a, data b, data c")
    assert (await query_service.run_sql(dataset, "SELECT 1")).rows == [[1]]


def test_limit_inside_a_subquery_does_not_count():
    sql = "SELECT * FROM (SELECT * FROM data LIMIT 5) t"
    assert enforce_limit(sql, 10).endswith("LIMIT 10")
    assert enforce_limit("SELECT 1\nLIMIT 3;") == "SELECT 1\nLIMIT 3"


@pytest.mark.parametrize("sql", [
    "MERGE INTO data USING (SELECT 1 AS a) s ON false WHEN NOT MATCHED THEN INSERT VALUES (1, 1)",
    "WITH s AS (SELECT 1 AS a) MERGE INTO data USING s ON true WHEN MATCHED THEN DELETE",
    "DELETE FROM data",
])
async def test_the_table_cannot_be_changed_even_without_the_validator(dataset, sql):
    """Everyone who asks about a dataset reads the same copy of it."""
    with pytest.raises(QueryError):
        await query_service.run_sql(dataset, sql)
    assert (await query_service.run_sql(dataset, "SELECT COUNT(*) FROM data")).rows == [[3000]]


# ── How large an answer may be ────────────────────────────────────────


async def test_an_answer_stops_at_a_size_and_not_only_at_a_number_of_rows(dataset, monkeypatch):
    monkeypatch.setattr(query_service, "MAX_ANSWER_BYTES", 10_000)
    for sql in (
        "SELECT repeat('x', 1000) AS a FROM range(110)",
        "SELECT string_agg(n::VARCHAR, ',') AS a FROM data",  # one value, built from every row
        "SELECT list(n) AS a FROM data",
        "SELECT {'a': list(n)} AS a FROM data",
        "SELECT 'x' || string_agg(n::VARCHAR, '') AS a FROM data",
    ):
        with pytest.raises(QueryError, match="larger than"):
            await query_service.run_untrusted_sql(dataset, sql)
    assert len((await query_service.run_untrusted_sql(dataset, "SELECT n FROM data")).rows) == 1000


@pytest.mark.parametrize("sql", [
    "SELECT repeat('x', 6000) AS a",
    "SELECT main.repeat('x', 3000 * n) AS a FROM data WHERE n < 5",
    "SELECT repeat(repeat('x', 100), 100) AS a",
    "SELECT lpad('x', 6000, ' ') AS a",
    "SELECT rpad('x', 6000, ' ') AS a",
    "SELECT len(range(6000)) AS a",
    "SELECT len(range(1, 6000)) AS a",
    "SELECT len(range(6000, 1, -1)) AS a",
    "SELECT len(generate_series(TIMESTAMP '2026-01-01', TIMESTAMP '2027-01-01', INTERVAL 1 MINUTE)) AS a",
    "SELECT len(list_resize([1], 6000)) AS a",
    "SELECT len(array_resize([1], 6000, 0)) AS a",
    "SELECT format('{:>60000}', 'x') AS a",
    "SELECT format('{:>{}}', 'x', 60000) AS a",
    "SELECT printf('%60000d', 1) AS a",
    "SELECT printf('%*d', 60000, 1) AS a",
    "SELECT len(bitstring('1', 60000)) AS a",
    "SELECT len(replace(repeat('x', 1000), 'x', repeat('y', 1000))) AS a",
])
async def test_a_huge_value_is_refused_before_it_is_built(dataset, sql):
    """Functions build a value for 2,048 rows at once, outside the memory DuckDB counts."""
    with pytest.raises(QueryError, match="too long"):
        await query_service.run_untrusted_sql(dataset, sql)


@pytest.mark.parametrize("sql", [
    "SELECT system.main.repeat('x', 6000)",
    "SELECT system.repeat('x', 6000)",
    'SELECT "system"."main"."repeat"(\'x\', 6000)',
    'SELECT U&"syst\\0065m".main.repeat(\'x\', 6000)',
    "SELECT list_reduce(['x', 'x', 'x'], lambda a, b: a || a)",
    "SELECT array_reduce(['x', 'x', 'x'], lambda a, b: a || a)",
    "SELECT E'\\'', system.main.repeat('x', 6000), ''",  # the quotes read wrongly hid the middle
    "SELECT DATE'\\', system.main.repeat('x', 6000), '",
    "SELECT * FROM query('SELECT system.main.repeat(''x'', 6000)')",
    "SELECT list_transform([1, 2], x -> x)",
    "SELECT [1, 2].apply(x -> x)",
    "SELECT [x + 1 for x in [1, 2]]",
    "SELECT hex(hex('a'))",
])
async def test_there_is_no_way_round_the_limits(dataset, sql):
    with pytest.raises(QueryError, match="SQL rejected"):
        await query_service.run_untrusted_sql(dataset, sql)


@pytest.mark.parametrize(("sql", "rows"), [
    ("SELECT repeat('ab', 3) AS a, repeat(NULL, 3) AS b, repeat([1, 2], 2) AS c", [["ababab", None, [1, 2, 1, 2]]]),
    ("SELECT lpad(n::VARCHAR, 3, '0') AS a, rpad(n::VARCHAR, 3, '.') AS b FROM data WHERE n = 7", [["007", "7.."]]),
    ("SELECT range(3) AS a, range(1, 4) AS b, range(9, 1, -4) AS c, generate_series(2) AS d", [[[0, 1, 2], [1, 2, 3], [9, 5], [0, 1, 2]]]),
    ("SELECT unnest(generate_series(DATE '2026-01-01', DATE '2026-02-01', INTERVAL 1 MONTH))::DATE AS a", [["2026-01-01"], ["2026-02-01"]]),
    ("SELECT COUNT(*) AS a FROM range(100000)", [[100000]]),
    ("SELECT x FROM generate_series(1, 3) t(x)", [[1], [2], [3]]),
    ("SELECT format('{:>4}|{:,}', 'x', 1234567) AS a, printf('%05.1f', 2.5) AS b", [["   x|1,234,567", "002.5"]]),
    ("SELECT replace('a,b', ',', '; ') AS a, replace(NULL, 'a', 'b') AS b", [["a; b", None]]),
    ("SELECT list_resize([1], 2) AS a, list_resize([1], 2, 0) AS b", [[[1, None], [1, 0]]]),
    ("SELECT n, 'a' || n AS a, n FROM data ORDER BY n DESC LIMIT 2", [[2999, "a2999", 2999], [2998, "a2998", 2998]]),
    ("SELECT (n % 2)::INT AS k, list(n ORDER BY n) AS l, {'a': 1} AS s, 1.5 AS d FROM data WHERE n < 4 GROUP BY 1 ORDER BY 1 DESC",
     [[1, [1, 3], {"a": 1}, 1.5], [0, [0, 2], {"a": 1}, 1.5]]),
])
async def test_ordinary_use_of_those_functions_is_the_same_as_before(dataset, sql, rows):
    assert (await query_service.run_untrusted_sql(dataset, sql)).rows == rows


# 2,048 rows are worked out at once. Each of these values is allowed by itself, and so many together are not.
LONG_LIST = "SELECT range(n, n + 1200) AS r FROM data"
LONG_TEXT = "SELECT repeat(n || ' some text', 300) AS s FROM data"


@pytest.mark.parametrize("sql", [
    "SELECT sum(len(flatten([r, r]))) FROM (SELECT range(n, n + 700) AS r FROM data)",
    "SELECT sum(len(list_zip(r, r))) FROM (SELECT range(n, n + 700) AS r FROM data)",
    "SELECT sum(len(list_concat(r, r))) FROM (SELECT range(n, n + 700) AS r FROM data)",
    f"SELECT sum(len(r)) FROM ({LONG_LIST})",
    "SELECT sum(len(range(n, n + 4000, 1))) FROM data",
    "SELECT sum(len(generate_series(DATE '2026-01-01' + n::INT, DATE '2030-01-01' + n::INT, INTERVAL 1 DAY))) FROM data",
    f"SELECT sum(len(s || s || s || s)) FROM ({LONG_TEXT})",
    f"SELECT sum(len(concat(s, s, s, s))) FROM ({LONG_TEXT})",
    f"SELECT sum(len(format('{{0}}{{0}}{{0}}{{0}}', s))) FROM ({LONG_TEXT})",
    f"SELECT sum(len(replace(s, 'e', '12345678901234567890'))) FROM ({LONG_TEXT})",
    f"SELECT sum(len(regexp_replace(s, '.', '1234567890', 'g'))) FROM ({LONG_TEXT})",
    f"SELECT sum(len(string_split(s, ''))) FROM ({LONG_TEXT})",
    f"SELECT sum(len(array_to_string([s, s, s, s], ''))) FROM ({LONG_TEXT})",
    f"SELECT sum(len(list_resize([s], 100, s))) FROM ({LONG_TEXT})",
    "SELECT sum(cardinality(map(range(n, n + 400), range(n, n + 400)))) FROM data",
    # Joined to itself again and again.
    "WITH a AS (SELECT repeat(n || ' ', 100) s FROM data), b AS (SELECT s || s || s || s AS s FROM a), "
    "c AS (SELECT s || s || s || s AS s FROM b), d AS (SELECT s || s || s || s AS s FROM c) SELECT sum(len(s || s)) FROM d",
])
async def test_many_long_values_at_once_are_refused_before_they_are_built(dataset, sql):
    with pytest.raises(QueryError) as told:
        await query_service.run_untrusted_sql(dataset, sql)
    assert str(told.value) == query_limits.NO_ROOM


async def test_less_is_allowed_when_the_server_is_nearly_full(dataset, monkeypatch):
    sql = "SELECT len(range(n, n + 300)) AS a FROM data"  # 5 MB
    assert len((await query_service.run_untrusted_sql(dataset, sql)).rows) == 1000
    monkeypatch.setattr(query_limits, "resident_bytes", lambda: query_limits.MEMORY_CEILING - 1_000_000)
    with pytest.raises(QueryError, match="more memory"):
        await query_service.run_untrusted_sql(dataset, sql)
    small = "SELECT concat(n, '-', n) AS a, replace('a' || n, 'a', 'b') AS b FROM data LIMIT 1"
    assert (await query_service.run_untrusted_sql(dataset, small)).rows == [["0-0", "b0"]]


async def test_functions_around_each_other_stay_quick(dataset):
    """A macro that names its argument twice doubles the query for each level."""
    inner = "n::VARCHAR"
    for digit in range(10):
        inner = f"replace({inner}, '{digit}', '{digit}')"
    joined = " || ' ' || ".join(["n"] * 20)
    start = time.perf_counter()
    res = await query_service.run_untrusted_sql(dataset, f"SELECT {inner} AS a, {joined} AS b FROM data LIMIT 2")
    assert res.rows[1] == ["1", " ".join(["1"] * 20)] and time.perf_counter() - start < 5


@pytest.mark.parametrize(("sql", "rows"), [
    ("SELECT 'a' || 1 AS a, NULL || 'a' AS b, [1] || [2] AS c", [["a1", None, [1, 2]]]),
    ("SELECT concat('a', NULL, 1) AS a, concat_ws(', ', 'a', NULL, 'b') AS b", [["a1", "a, b"]]),
    ("SELECT flatten([[1], [2, 3]]) AS a, flatten(NULL) AS b, list_concat([1], [2]) AS c", [[[1, 2, 3], None, [1, 2]]]),
    ("SELECT string_split('a b', ' ') AS a, regexp_split_to_array('a  b', '\\s+') AS b, split_part('a b', ' ', 2) AS c",
     [[["a", "b"], ["a", "b"], "b"]]),
    ("SELECT regexp_replace('abcA', 'a', '-', 'gi') AS a, regexp_extract_all('a1b2', '[a-z](\\d)', 1) AS b", [["-bc-", ["1", "2"]]]),
    ("SELECT strftime(DATE '2026-01-02', '%Y' || '-%m') AS a", [["2026-01"]]),  # a format has to be a constant
    ("SELECT quantile_cont(n, [0.5]) AS a FROM data", [[[1499.5]]]),
    ("SELECT replace((SELECT 'abc'), 'b', max(n)::VARCHAR) AS a FROM data", [["a2999c"]]),
    ("SELECT array_to_string(list(n ORDER BY n), ', ') AS a FROM data WHERE n < 3", [["0, 1, 2"]]),
    ("SELECT MAP {'a': 1} AS a, list_filter([1, 2], x -> x > 1) AS b", [[{"a": 1}, [2]]]),
])
async def test_ordinary_text_and_lists_are_the_same_as_before(dataset, sql, rows):
    assert (await query_service.run_untrusted_sql(dataset, sql)).rows == rows


async def test_column_names_and_places_of_errors_are_the_same_as_before(dataset):
    res = await query_service.run_untrusted_sql(dataset, "SELECT string_agg('a', ''), n, n FROM data WHERE n = 1 GROUP BY n")
    assert res.columns == ["string_agg('a', '')", "n", "n"]
    with pytest.raises(QueryError) as told:
        await query_service.run_untrusted_sql(dataset, "SELECT CAST('a' || n AS INTEGER) FROM data")
    *_, line, caret = str(told.value).splitlines()
    assert line.startswith("LINE 1: SELECT CAST(") and line[caret.index("^"):].startswith("CAST(")


async def test_only_the_first_rows_of_a_large_result_are_stored(dataset, monkeypatch):
    monkeypatch.setattr(query_service, "MAX_STORED_BYTES", 5_000)
    res = await query_service.run_untrusted_sql(dataset, "SELECT n, 'text ' || n AS a FROM data LIMIT 900")
    kept = res.to_store()
    assert len(res.rows) == 900 and not res.truncated
    assert 0 < len(kept["rows"]) < 900 and kept["truncated"] and kept["rows"][0] == [0, "text 0"]
    small = await query_service.run_untrusted_sql(dataset, "SELECT n FROM data LIMIT 3")
    assert small.to_store() == {"columns": ["n"], "rows": [[0], [1], [2]], "truncated": False}


# ── Stopping a query ──────────────────────────────────────────────────

SLOW = "SELECT SUM(sin(a.range * b.range)) FROM range(20000) a, range(10000) b"  # seconds, not minutes, if it is not stopped


@pytest.fixture
def late_start(monkeypatch):
    """The thread reaches the query only after the first interrupt, as on a busy server."""
    seen = SimpleNamespace(ended=threading.Event(), error=None)
    real = query_service._run

    def slowly(*args):
        time.sleep(0.4)
        try:
            return real(*args)
        except BaseException as exc:
            seen.error = exc
            raise
        finally:
            seen.ended.set()

    monkeypatch.setattr(query_service, "_run", slowly)
    return seen


async def test_a_query_that_had_not_started_yet_is_stopped_too(dataset, monkeypatch, late_start):
    monkeypatch.setattr(settings, "SQL_TIMEOUT_SECONDS", 0.1)
    with pytest.raises(QueryError, match="was stopped"):
        await query_service.run_sql(dataset, SLOW)
    assert await asyncio.to_thread(late_start.ended.wait, 5)
    assert isinstance(late_start.error, duckdb.InterruptException)


async def test_a_query_nobody_waits_for_is_stopped(dataset, late_start):
    task = asyncio.create_task(query_service.run_sql(dataset, SLOW))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await asyncio.to_thread(late_start.ended.wait, 5)
    assert isinstance(late_start.error, duckdb.InterruptException)


async def test_a_value_python_has_no_type_for_is_explained(dataset):
    with pytest.raises(QueryError, match="cannot be shown"):
        await query_service.run_untrusted_sql(dataset, "SELECT INTERVAL '10000000 years' AS a")


async def test_half_a_character_is_refused(dataset):
    with pytest.raises(QueryError, match="broken character"):
        await query_service.run_untrusted_sql(dataset, "SELECT '\ud83d' AS a")


# ── Turns ─────────────────────────────────────────────────────────────


@pytest.fixture
def held(monkeypatch):
    """Queries that name `held` stay in their thread until they are let go."""
    seen = SimpleNamespace(go=threading.Event(), now=0, most=0)
    real, count = query_service._run, threading.Lock()

    def run(cursor, sql, *args):
        with count:
            seen.now += 1
            seen.most = max(seen.most, seen.now)
        try:
            if "held" in sql:
                seen.go.wait(10)
            return real(cursor, sql, *args)
        finally:
            with count:
                seen.now -= 1

    monkeypatch.setattr(query_service, "_run", run)
    yield seen
    seen.go.set()


HELD = "SELECT 1 AS held"


async def _in_workspaces(number):
    frame = pl.DataFrame({"n": [1]})
    conn = query_service.open_sandbox(frame)  # one is enough, and more would not fit in the cache
    return [SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4(), conn=conn) for _ in range(number)]


async def _run(ds, sql, **kwargs):
    return await query_service.run_sql(ds, sql, conn=ds.conn, **kwargs)


async def test_a_workspace_runs_one_query_and_the_next_gives_up_after_a_while(held):
    one, other = await _in_workspaces(2)
    first = asyncio.create_task(_run(one, HELD))
    await asyncio.sleep(0.05)
    with pytest.raises(query_service.Busy, match="still running"):
        await _run(one, "SELECT 2", patience=0.1)
    assert (await _run(other, "SELECT 2", patience=5)).rows == [[2]]  # nobody else waits for it
    waiting = asyncio.create_task(_run(one, "SELECT 3"))
    held.go.set()
    assert (await first).rows == [[1]] and (await waiting).rows == [[3]]


async def test_three_run_at_once_and_everything_else_goes_on(held):
    spaces = await _in_workspaces(5)
    slow = [asyncio.create_task(_run(ds, HELD)) for ds in spaces]
    await asyncio.sleep(0.1)
    assert held.now == 3
    with pytest.raises(query_service.Busy):
        await _run(SimpleNamespace(**{**vars(spaces[0]), "workspace_id": uuid.uuid4()}), "SELECT 1", patience=0.1)
    # Our own queries and other work have the shared threads to themselves.
    assert await asyncio.wait_for(asyncio.to_thread(lambda: "done"), 2) == "done"
    held.go.set()
    assert [r.rows for r in await asyncio.gather(*slow)] == [[[1]]] * 5
    assert held.most == 3


async def test_many_queries_of_one_page_all_get_their_turn(dataset, held):
    results = await asyncio.gather(*(query_service.run_untrusted_sql(dataset, f"SELECT {i} AS a") for i in range(20)))
    assert [r.rows[0][0] for r in results] == list(range(20)) and held.most == 1


async def test_a_query_that_was_given_up_keeps_its_turn_until_it_ends(held, monkeypatch):
    monkeypatch.setattr(settings, "SQL_TIMEOUT_SECONDS", 0.1)
    (ds,) = await _in_workspaces(1)
    with pytest.raises(QueryError, match="was stopped"):
        await _run(ds, HELD)
    with pytest.raises(query_service.Busy):
        await _run(ds, "SELECT 2", patience=0.1)
    gone = asyncio.create_task(_run(ds, "SELECT 2"))  # leaves the line
    await asyncio.sleep(0.05)
    gone.cancel()
    held.go.set()
    assert (await _run(ds, "SELECT 2", patience=5)).rows == [[2]]
