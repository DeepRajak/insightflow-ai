"""Private values never reach a model. These tests read everything that was sent to one."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import polars as pl
import pytest

from app.models import Dataset
from app.services import privacy, query_service
from app.services.ai import service as ai_service
from app.services.ai.service import run_ai_query
from app.services.mcp_tools import TOOLS
from app.services.query_service import QueryError
from tests.data.shop import shop_frame
from tests.test_services.test_answers import plan

PEOPLE = [f"{n.lower()}.{s.lower()}@mail.test" for n in ("Ada", "Bo", "Cy", "Di") for s in ("Hart", "Ito", "Jain")]


def people_frame() -> pl.DataFrame:
    df = shop_frame()
    picks = [PEOPLE[i % 12] if i % 12 < 8 else PEOPLE[0] for i in range(df.height)]
    return df.with_columns(
        pl.Series("customer_email", picks),
        pl.Series("customer_name", [p.split("@")[0].replace(".", " ").title() for p in picks]),
    )


SECRETS = [*PEOPLE, *(p.split("@")[0].replace(".", " ").title() for p in PEOPLE), "mail.test"]


def leaked(text: str) -> list[str]:
    return [s for s in SECRETS if s.lower() in text.lower()]


def sent(fake_ai) -> str:
    return " ".join(
        f"{r.system_prompt} {r.cacheable_prefix or ''} {r.user_prompt} {getattr(r, 'history', '') or ''}"
        for r in fake_ai.requests
    )


@pytest.mark.parametrize(("column", "values", "kind"), [
    ("contact", ["a@b.co", "c@d.org", "e@f.net"], "email"),
    ("notes", ["call back", "write to jo@acme.com", "ok", "fine", "late", "new"], "email"),
    ("customer_name", ["Ada", "Bo", "Cy"], "name"),
    ("reach", ["+44 20 7946 0958", "+44 20 7946 0959", "+44 20 7946 0960"], "phone"),
    ("paid_with", ["4111 1111 1111 1111", "5500 0000 0000 0004", "3400 0000 0000 009"], "card"),
    ("host", ["10.0.0.1", "10.0.0.2", "192.168.1.9"], "ip"),
    ("date_of_birth", ["1990-01-01", "1991-01-01", "1992-01-01"], "birth"),
])
def test_personal_columns_are_found(column, values, kind):
    assert privacy.detect(pl.DataFrame({column: values})) == {column: kind}


@pytest.mark.parametrize("column", [
    "order_id", "product_name", "shipping_cost", "region", "phone_model_count", "ip_revenue", "account_manager_region",
    "address_count", "emails_sent",
])
def test_ordinary_columns_are_left_alone(column):
    values = ["2026-01-01", "2026-01-02", "2026-01-03"] if column == "region" else ["100200300", "100200301", "77"]
    assert privacy.detect(pl.DataFrame({column: values})) == {}


PERSONS = ["Ana Ruiz", "Leo Brand", "Priya Sharma", "Tom O'Neil", "Mei-Ling Wu", "Kwame Boateng"]


@pytest.mark.parametrize("column", [
    "name", "customer", "client", "contact", "buyer", "sales_rep", "employee", "account_manager", "primary_contact",
    "assigned_to", "customers", "sales_rep_name",
])
def test_people_are_found_under_a_plain_heading(column):
    assert privacy.detect(pl.DataFrame({column: PERSONS})) == {column: "name"}


@pytest.mark.parametrize(("column", "values"), [
    ("customer", ["Ruiz, Ana", "Brand, Leo"]),
    ("customer", ["Ana", "Leo", "Priya", "Zsofi"]),
    ("customer", ["Dr. Ana Ruiz", "Acme Ltd", "Ludwig van der Berg", "Juan de la Cruz"]),
    ("client", ["\u738b\u4f1f", "\u674e\u5a1c"]),
    ("name", ["ANA RUIZ", "LEO BRAND", "ZSOFI NAGY"]),
])
def test_names_are_found_however_they_are_written(column, values):
    assert privacy.detect(pl.DataFrame({column: values})) == {column: "name"}


@pytest.mark.parametrize(("column", "values"), [
    ("name", ["Gadget Pro", "Widget Mini", "Running Shoes", "Rose Gold Ring", "Desk Lamp", "Garden Chair"]),
    ("name", ["New York", "San Francisco", "London", "Paris", "Austin", "Los Angeles", "Berlin"]),
    ("name", ["North West", "South East", "Central"]),
    ("customer", ["Acme Corp", "Globex", "Initech Systems", "Stark Industries", "Umbrella Ltd"]),
    ("customer", ["C-1001", "C-1002", "C-1003"]),
    ("client", ["Acme", "Globex", "Initech"]),
    ("contact", ["phone", "email", "in person"]),
    ("product", PERSONS), ("company", ["Ana Ruiz", "Leo Brand"]), ("customer_city", ["San Jose", "Santa Ana"]),
    ("customer_type", ["New Business", "Old Business"]), ("region", ["North West", "South East"]),
])
def test_things_companies_and_places_are_not_people(column, values):
    assert privacy.detect(pl.DataFrame({column: values})) == {}


def test_the_table_on_our_own_landing_page():
    df = pl.DataFrame({
        "name": ["Ana Ruiz", "Leo Brand", "Mia Chen"], "email": ["ana@mail.test", "leo@mail.test", "mia@mail.test"],
        "region": ["West", "North", "West"], "product": ["Gadget Pro", "Widget Mini", "Gadget Pro"],
        "revenue": [120.0, 80.5, 60.0],
    })
    assert privacy.detect(df) == {"name": "name", "email": "email"}


async def test_nothing_private_is_sent_while_loading(load, fake_ai):
    ds = await load(people_frame())
    assert set(privacy.hidden_columns(ds)) == {"customer_email", "customer_name"}
    assert fake_ai.requests, "the summary and definitions should have been asked for"
    assert leaked(sent(fake_ai)) == []
    assert "customer_email" in sent(fake_ai)  # the column is known, its values are not


async def test_answer_names_people_the_model_never_saw(db, test_user, load, fake_ai):
    ds = await load(people_frame())
    fake_ai.requests.clear()
    # Two figures each, so a model has to word it.
    sql = "SELECT customer_email, SUM(revenue) AS revenue, COUNT(*) AS n FROM data GROUP BY 1 ORDER BY 2 DESC LIMIT 3"
    copy = await privacy.run_on_copy(ds, sql)
    top, total = copy.rows[0][0], copy.rows[0][1]
    fake_ai.replies = [plan(sql, x_column="customer_email"), f"{top} spent the most, {total:,.0f}."]
    a = await run_ai_query(db=db, user=test_user, dataset=ds, question="Who spent most?", conversation_history=[])
    assert leaked(sent(fake_ai)) == []
    assert "PRIVATE_" in fake_ai.requests[-1].user_prompt
    assert a.insight.startswith(PEOPLE[0]) and "PRIVATE_" not in a.insight
    assert a.result_data["rows"][0][0] == PEOPLE[0]


async def test_a_definition_that_spells_out_a_private_value_is_not_sent(db, test_user, load, fake_ai):
    from app.models import Metric, Workspace
    from app.services.ai.service import dataset_context

    ds = await load(people_frame())
    for name, expression in (
        ("one_person", f"SUM(revenue) FILTER (WHERE customer_name = '{PEOPLE[0]}')"),
        ("customers", 'COUNT(DISTINCT "customer_email")'),
    ):
        db.add(Metric(dataset_id=ds.id, kind="measure", name=name, expression=expression))
    await db.commit()
    context = await dataset_context(db, ds)
    assert PEOPLE[0] not in context and "one_person" not in context
    ws = await db.get(Workspace, ds.workspace_id)
    described = await TOOLS["describe_dataset"].run(db, test_user, ws, {"dataset_id": str(ds.id)})
    assert leaked(str(described)) == [] and "customers" in [d["name"] for d in described["definitions"]]
    assert 'COUNT(DISTINCT "customer_email")' in context  # how many there are says nothing about them


async def test_a_name_in_a_simple_answer_needs_no_model(db, test_user, load, fake_ai):
    ds = await load(people_frame())
    fake_ai.requests.clear()
    fake_ai.replies = [plan("SELECT customer_email, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 2 DESC LIMIT 3")]
    a = await run_ai_query(db=db, user=test_user, dataset=ds, question="Who spent most?", conversation_history=[])
    assert a.insight.startswith(f"{PEOPLE[0]} has the highest revenue, ") and len(fake_ai.requests) == 1
    assert leaked(sent(fake_ai)) == []
    assert any(c["label"] == "Privacy" for c in a.evidence["checks"])


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) AS n FROM data WHERE customer_email LIKE '%hart%'",
    "SELECT split_part(customer_email, '@', 2) AS host, COUNT(*) AS n FROM data GROUP BY 1",
    "SELECT MAX(LENGTH(customer_name)) AS longest FROM data",
])
async def test_when_the_copy_differs_the_model_sees_nothing(db, test_user, load, fake_ai, sql):
    ds = await load(people_frame())
    fake_ai.requests.clear()
    fake_ai.replies = [plan(sql, x_column="n", y_column="n")]
    a = await run_ai_query(db=db, user=test_user, dataset=ds, question="A question", conversation_history=[])
    assert len(fake_ai.requests) == 1  # planning only: no request to write about the result
    assert a.evidence["written_by"] == "rules"
    assert any(c["label"] == "Privacy" for c in a.evidence["checks"])


WAYS_AROUND = [
    "SELECT customer_email FROM main.data",
    'SELECT customer_email FROM "main"."data"',
    "SELECT customer_email FROM main/* x */.data",
    "SELECT customer_email FROM main -- x\n.data",
    "SELECT customer_email FROM memory.main.data",
    'SELECT customer_email FROM U&"m\\0061in".data',
    "WITH data AS (SELECT customer_email FROM main.data) SELECT * FROM data LIMIT 5",
    "SELECT * FROM query('SELECT * FROM ' || 'ma' || 'in.data')",
    "SELECT * FROM \"query\"('FROM data')",
    "SELECT * FROM query_table('data')",
    "SELECT * FROM pragma_storage_info('data')",
    "SELECT * FROM duckdb_columns()",
    "SELECT * FROM duckdb_databases()",
    "SELECT * FROM information_schema.columns",
    *[f"SELECT * FROM main{space}.data" for space in ("\u200b", "\u2060", "\ufeff", "\u00a0", "\u3000")],
    "WITH x AS (SELECT 1) MERGE INTO data USING x ON false WHEN MATCHED THEN DELETE",
]


@pytest.mark.parametrize("sql", WAYS_AROUND)
async def test_no_way_of_naming_the_table_reaches_the_real_one(load, sql):
    """The copy is a separate database, so there is nothing else to find."""
    ds = await load(people_frame())
    try:
        res = await privacy.run_on_copy(ds, sql)
    except QueryError as exc:
        assert leaked(str(exc)) == []
        return
    assert leaked(str(res.rows)) == []


async def test_a_column_nobody_has_looked_at_counts_as_private(load):
    """A connected source can gain a column between two loads."""
    ds = await load(shop_frame())
    df = shop_frame().with_columns(pl.Series("contact", [PEOPLE[i % 12] for i in range(shop_frame().height)]))
    await query_service.prime(ds, df)
    assert privacy.hidden_columns(ds) == []
    res = await privacy.run_on_copy(ds, "SELECT * FROM data LIMIT 3")
    assert res.columns[-1] == "contact" and leaked(str(res.rows)) == []
    real = await query_service.run_sql(ds, "SELECT * FROM data LIMIT 3")
    safe = await privacy.for_model(ds, "SELECT * FROM data LIMIT 3", real)
    assert safe.real and leaked(str(safe.rows)) == []


@pytest.mark.parametrize(("sql", "shown"), [
    ("SELECT customer_email AS a FROM data", True),
    ("SELECT COLUMNS('cust.*') FROM data", True),
    ("SELECT #7 AS a FROM data", True),
    ("SELECT data FROM data", True),
    ("SELECT t FROM data t", True),
    ("SELECT max(t) FROM data AS t", True),
    ("WITH t AS (SELECT * FROM data) SELECT t AS x FROM t", True),
    ("SELECT * FROM data AS t(a, b, c)", True),
    ("SELECT * FROM (SELECT * FROM data) t(a, b, c)", True),
    ("WITH t(a, b) AS (SELECT * FROM data) SELECT a FROM t", True),
    ("SELECT 'a', 'b' UNION ALL SELECT * FROM data", True),
    ("SELECT * FROM (SUMMARIZE data)", True),
    ("SELECT * FROM query('FROM data')", True),
    ("SELECT {'a': d} AS x FROM data d", True),
    ("SELECT [d] AS x FROM data d", True),
    ("SELECT CASE WHEN true THEN d END AS x FROM data d", True),
    ("SELECT list(d ORDER BY 1) AS x FROM data d", True),
    ("SELECT x: d FROM data d", True),
    ("SELECT d || '' AS x FROM data d", True),
    ("SELECT x FROM (SELECT d x FROM data d)", True),
    ("SELECT main.data AS x FROM data", True),
    ("SELECT memory.main.data x FROM data", True),
    ('SELECT "D" AS x FROM data AS "d"', True),
    ("FROM data d SELECT d", True),
    ("SELECT struct_pack(*COLUMNS(*)) AS x FROM data", True),
    ("SELECT unnest(d) FROM data d", True),
    ("SELECT customer_email_1 AS x FROM (SELECT * FROM data a JOIN data b USING (order_id))", True),
    ("SELECT x FROM data d, LATERAL (SELECT d.*) t(x)", True),
    ("WITH d AS MATERIALIZED (SELECT * FROM data) SELECT d AS x FROM d", True),
    ("SELECT x FROM query_table('data') t(x)", True),
    ("SELECT c FROM data t(a, b, c)", True),
    ("SELECT e FROM (FROM data) AS t(a, b, c, d, e)", True),
    ("WITH a AS (SELECT * FROM data), b AS (SELECT * FROM a) SELECT to_json(b) AS x FROM b", True),
    ("SELECT x FROM data d, LATERAL (SELECT d AS x)", True),
    ("SELECT (SELECT * EXCLUDE (region, product, revenue) FROM data LIMIT 1) AS x", True),
    ("SELECT * REPLACE (d AS region) FROM data d", True),
    ("SELECT x FROM (SELECT region AS x FROM data UNION ALL SELECT * EXCLUDE (region, product) FROM data)", True),
    ("SELECT * FROM (VALUES (1)) v JOIN data d ON true WHERE max(d) IS NOT NULL", True),
    ("SELECT nothing that can be read (", True),
    ("SELECT COUNT(DISTINCT customer_email) AS buyers FROM data", False),
    ("SELECT d.region, SUM(d.revenue) AS r FROM data d GROUP BY d.region ORDER BY ALL", False),
    ("SELECT data.region FROM main.data WHERE data.revenue > 5", False),
    ("WITH d AS (SELECT * FROM data WHERE revenue > 5) SELECT region, COUNT(*) AS n FROM d GROUP BY ALL", False),
    ("WITH revenue AS (SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1) SELECT revenue FROM revenue", False),
    ("SELECT region FROM data d WHERE EXISTS (SELECT * FROM data e WHERE e.region = d.region AND e.revenue > 9)", False),
    ("SELECT g.day, SUM(revenue) AS r FROM generate_series(DATE '2026-01-01', DATE '2026-01-05', INTERVAL 1 DAY) g(day) "
     "LEFT JOIN data ON order_date = g.day GROUP BY 1", False),
    ("SELECT 'data' AS label, SUM(revenue) FILTER (WHERE region = 'data') AS r FROM data", False),
    ("SELECT x.r FROM (SELECT region AS r FROM data) x(r)", False),
    ("SUM(revenue) FILTER (WHERE region = 'West')", False),  # a definition
    ("WITH d AS MATERIALIZED (SELECT * FROM data) SELECT region, SUM(revenue) AS r FROM d GROUP BY 1", False),
    ("COUNT(*)", False),
    ("MAX(data)", True),
    ("", False),
    ("SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1", False),
    ("WITH m AS (SELECT region, SUM(revenue) AS r FROM data GROUP BY 1), n AS (SELECT * FROM m) SELECT * FROM n", False),
    ("SELECT * FROM (SELECT region, ROW_NUMBER() OVER (ORDER BY revenue) AS n FROM data) WHERE (n < 5)", False),
    ("SELECT region, SUM(revenue) AS r FROM data WHERE (region = 'West') GROUP BY 1 UNION ALL SELECT 'All', SUM(revenue) FROM data", False),
])
def test_a_result_that_shows_a_private_column_is_recognised(sql, shown):
    """Before something is made public. The check reads the SQL, which may not name the column."""
    assert privacy.shows_private(sql, {"columns": ["x"], "rows": []}, ["customer_email"]) is shown


@pytest.mark.parametrize("sql", [
    "SELECT * FROM data LIMIT 5",
    "SELECT data.customer_email FROM data LIMIT 5",
    "WITH x AS (SELECT customer_email AS e FROM data) SELECT e FROM x LIMIT 5",
    "SELECT (SELECT MAX(customer_email) FROM data) AS m",
    "SELECT data FROM data LIMIT 2",
    "SELECT list(DISTINCT customer_name) AS l FROM data",
    "SELECT * FROM histogram('data', 'customer_email')",
    "SELECT * FROM (SUMMARIZE data)",
    "SELECT stats(customer_email) AS s FROM data LIMIT 1",
])
async def test_the_copy_holds_no_private_value(load, sql):
    ds = await load(people_frame())
    try:
        res = await privacy.run_on_copy(ds, sql)
    except QueryError as exc:
        assert leaked(str(exc)) == []
        return
    assert leaked(str(res.rows)) == []


async def test_stand_ins_keep_counts_and_order(load):
    ds = await load(people_frame())
    sql = "SELECT customer_email, COUNT(*) AS n FROM data GROUP BY 1 ORDER BY 1"
    real, copy = await query_service.run_sql(ds, sql), await privacy.run_on_copy(ds, sql)
    assert [r[1] for r in real.rows] == [r[1] for r in copy.rows]


async def test_mcp_never_returns_private_values(db, test_user, load, fake_ai):
    from app.models import Workspace

    ds = await load(people_frame())
    ds.last_refreshed -= timedelta(minutes=1)  # SQLite stores whole seconds, and the cache compares times
    await db.commit()
    ws = await db.get(Workspace, ds.workspace_id)
    args = {"dataset_id": str(ds.id)}
    seen = str(await TOOLS["describe_dataset"].run(db, test_user, ws, args))
    sql = "SELECT customer_email, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 2 DESC"
    seen += str(await TOOLS["run_sql"].run(db, test_user, ws, {**args, "sql": sql}))
    top = (await privacy.run_on_copy(ds, sql)).rows[0]
    rich = "SELECT customer_email, SUM(revenue) AS revenue, COUNT(*) AS n FROM data GROUP BY 1 ORDER BY 2 DESC"
    fake_ai.replies = [plan(rich, x_column="customer_email"), f"{top[0]} spent the most."]
    answer = await TOOLS["ask_dataset"].run(db, test_user, ws, {**args, "question": "Who spent most?"})
    assert answer["answer"] == f"{top[0]} spent the most."
    # Asked again, it comes from the stored answer, which holds the real name.
    again = await TOOLS["ask_dataset"].run(db, test_user, ws, {**args, "question": "Who spent most?"})
    fake_ai.replies = [plan(sql)]  # simple enough for rules, which wrote the real name for the person
    plain = await TOOLS["ask_dataset"].run(db, test_user, ws, {**args, "question": "Who is the top buyer?"})
    assert plain["answer"].startswith(f"{top[0]} has the highest revenue, ")
    seen += str(answer) + str(again) + str(plain)
    seen += str(await TOOLS["investigate_change"].run(db, test_user, ws, args))
    seen += str(await TOOLS["get_brief"].run(db, test_user, ws, {}))
    assert leaked(seen) == []


async def test_mcp_writes_a_trend_about_one_person_without_the_name(db, test_user, load, fake_ai):
    from app.models import Workspace

    ds = await load(people_frame())
    ws = await db.get(Workspace, ds.workspace_id)
    trend = (
        "SELECT customer_email, date_trunc('month', order_date) AS month, SUM(revenue) AS revenue FROM data "
        "WHERE customer_email = (SELECT MIN(customer_email) FROM data) GROUP BY 1, 2 ORDER BY 2"
    )
    simple = "SELECT customer_email, SUM(revenue) AS revenue FROM data WHERE order_date >= DATE '2026-01-01' GROUP BY 1 ORDER BY 2 DESC"
    for i, sql in enumerate((trend, simple)):
        fake_ai.replies = [plan(sql, x_column="customer_email")]
        args = {"dataset_id": str(ds.id), "question": f"Question number {'abc'[i]}?"}
        answer = await TOOLS["ask_dataset"].run(db, test_user, ws, args)
        assert leaked(str(answer)) == [] and "PRIVATE_" in str(answer["rows"]), answer
    assert "2026" in answer["answer"]  # which days it is about, as the person was told


async def test_findings_do_not_split_by_private_columns(load):
    from app.services.profile import build_profile

    ds = await load(people_frame())
    profile = build_profile(ds, [])
    assert "customer_email" not in profile.dimensions and "region" in profile.dimensions


def _dataset(columns, marks):
    return Dataset(schema_info={"columns": [{"name": c, "type": "categorical"} for c in columns]}, sensitive_columns=marks)


def test_a_persons_choice_outlives_a_reload():
    ds = _dataset(["customer_email"], {"customer_email": {"kind": "email", "source": "person", "hidden": False}})
    privacy.refresh(ds, pl.DataFrame({"customer_email": ["a@b.co", "c@d.co", "e@f.co"]}))
    assert privacy.hidden_columns(ds) == []


def test_a_private_column_stays_private_when_renamed():
    ds = _dataset(["salary", "region"], {"salary": {"kind": "other", "source": "person", "hidden": True}})
    privacy.refresh(ds, pl.DataFrame({"pay": [1, 2, 3], "region": ["a", "b", "c"]}))
    ds.schema_info = {"columns": [{"name": "pay"}, {"name": "region"}]}
    assert privacy.hidden_columns(ds) == ["pay"]


def test_the_mark_of_a_column_that_is_gone_is_kept():
    """Charts and answers from before still hold its values."""
    detected = {"kind": "email", "source": "detected", "hidden": True}
    ds = _dataset(["email", "region"], {"email": detected})
    for _ in range(2):
        privacy.refresh(ds, pl.DataFrame({"region": ["a", "b", "c"]}))
        ds.schema_info = {"columns": [{"name": "region"}]}
    assert privacy.hidden_columns(ds) == [] and privacy.marked_columns(ds) == ["email"]
    # It hid nothing new, so a column added much later is looked at like any other.
    privacy.refresh(ds, pl.DataFrame({"region": ["a", "b", "c"], "units": [1, 2, 3]}))
    assert privacy.marked_columns(ds) == ["email"]
    privacy.refresh(ds, pl.DataFrame({"region": ["a", "b", "c"], "email": ["-", "-", "-"]}))
    ds.schema_info = {"columns": [{"name": "region"}, {"name": "email"}]}
    assert privacy.hidden_columns(ds) == ["email"]  # back again, and not judged by one load


def test_a_column_that_looks_harmless_now_stays_private_until_a_person_says_so():
    ds = _dataset(["contact"], {"contact": {"kind": "email", "source": "detected", "hidden": True}})
    privacy.refresh(ds, pl.DataFrame({"contact": ["n/a", "none", "-"]}))
    assert privacy.hidden_columns(ds) == ["contact"]
    ds.sensitive_columns = {"contact": {"kind": "email", "source": "person", "hidden": False}}
    privacy.refresh(ds, pl.DataFrame({"contact": ["n/a", "none", "-"]}))
    assert privacy.marked_columns(ds) == []


@pytest.mark.parametrize("change", ["renamed", "dropped"])
async def test_what_was_stored_about_a_private_column_stays_private(db, test_user, load, change):
    from app.models import Investigation, Query
    from app.services import dashboard_service, share_service

    ds = await load(people_frame())
    sql = "SELECT customer_email, SUM(revenue) AS revenue FROM data GROUP BY 1"
    result = await query_service.run_sql(ds, sql)
    stored = {"columns": result.columns, "rows": result.rows}
    chart = Query(dataset_id=ds.id, user_id=test_user.id, type="ai", input_text="Who?", generated_sql=sql, result_data=stored)
    row = Investigation(
        workspace_id=ds.workspace_id, dataset_id=ds.id, user_id=test_user.id, title="x", params={}, steps=[],
        status="done", result={"evidence": [{"id": "E1", "title": "x", "sql": sql, **stored}]},
    )
    chart.verified_at, chart.verified_by = datetime.now(UTC), test_user.id
    db.add_all([chart, row])
    await db.commit()
    frame = people_frame()
    await load(frame.rename({"customer_email": "contact"}) if change == "renamed" else frame.drop("customer_email", "customer_name"), into=ds)

    layout = [{"id": "c1", "type": "chart", "size": 6, "query_id": str(chart.id)}]
    assert len(await dashboard_service.private_widgets(db, layout, ds.workspace_id)) == 1
    with pytest.raises(share_service.CannotShare):
        await share_service.share(db, row, test_user.id, days=None, include_receipts=True)
    assert (await privacy.for_model(ds, sql, result)).rows is None
    assert "customer_email" not in await ai_service.dataset_context(db, ds)


CARD = 4111111111111111


@pytest.mark.parametrize(("sql", "says"), [
    ("SELECT CAST(customer_email AS INTEGER) FROM data", "Conversion Error"),
    ("SELECT CAST(card_number AS INTEGER) FROM data", "Conversion Error"),
    ("SELECT CAST(card_number AS SMALLINT) + 1 FROM data", "Error"),
    ("SELECT card_number * card_number * card_number FROM data", "Out of Range Error"),
    ("SELECT error(customer_email) FROM data", "Invalid Input Error"),
    ("SELECT error(chr(10) || 'LINE 1: ' || customer_email) FROM data", "Invalid Input Error"),
    ("SELECT CAST('O''Brien ' || customer_email AS DATE) FROM data", "Conversion Error"),
    ("SELECT timezone(customer_email, now()::TIMESTAMP) FROM data", "Error"),
    ("SELECT date_part(customer_email, order_date) FROM data", "Error"),
])
async def test_an_error_does_not_quote_private_values(load, sql, says):
    frame = people_frame().with_columns(pl.lit(CARD).alias("card_number"))
    ds = await load(frame)
    assert "card_number" in privacy.hidden_columns(ds)
    with pytest.raises(QueryError) as caught:
        await query_service.run_untrusted_sql(ds, sql)
    text = str(caught.value)
    assert says in text and leaked(text) == [] and str(CARD) not in text, text
    assert len(text.splitlines()[0]) > 50  # it still says what to do


def test_a_pivot_makes_column_names_of_values():
    ds = _dataset(["email"], {"email": {"hidden": True}})
    message = 'Binder Error: Referenced column "nope" not found\nCandidate bindings: "ada@mail.test"'
    assert "ada" not in privacy.safe_error(ds, message, "SELECT nope FROM (PIVOT data ON email)")
    assert "nope" in privacy.safe_error(ds, message, "SELECT nope FROM data")


async def test_an_error_still_says_where_it_is(load):
    ds = await load(people_frame())
    with pytest.raises(QueryError, match='"nope" not found') as caught:
        await query_service.run_untrusted_sql(ds, "SELECT nope FROM data")
    assert "LINE 1: SELECT nope" in str(caught.value) and str(caught.value).endswith("^")
    sql = "SELECT region,\n  CAST(customer_email AS INTEGER) AS x FROM data"
    with pytest.raises(QueryError) as caught:
        await query_service.run_untrusted_sql(ds, sql)
    *_, line, caret = str(caught.value).splitlines()
    assert line == "LINE 2:   CAST(customer_email AS INTEGER) AS x FROM data LIMIT 1001" and caret.strip() == "^"


async def test_without_private_columns_an_error_is_shown_in_full(load):
    ds = await load(shop_frame())
    with pytest.raises(QueryError, match="'West'|'East'|'North'|'South'"):
        await query_service.run_untrusted_sql(ds, "SELECT CAST(region AS INTEGER) FROM data")
