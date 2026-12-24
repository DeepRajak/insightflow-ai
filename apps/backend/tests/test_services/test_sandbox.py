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
from app.services import query_service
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
