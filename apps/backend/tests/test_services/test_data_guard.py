"""The data guard: quiet when nothing is wrong, specific when something is."""
from __future__ import annotations

import polars as pl
import pytest
from sqlalchemy import event, select

from app.models import Insight, Investigation, Query
from app.services import data_guard
from app.services.investigation import service as investigations
from tests.data.shop import shop_frame


async def reload(load, shop, db, frame):
    await load(frame, into=shop)
    return (await data_guard.latest(db, shop.id)).changes


async def test_same_data_again_is_silent(load, shop, db):
    assert await reload(load, shop, db, shop_frame()) == []
    assert (await db.execute(select(Insight).where(Insight.kind == "data_change"))).first() is None


async def test_new_days_are_normal(load, shop, db):
    changes = await reload(load, shop, db, shop_frame(extra_days=9))
    assert changes == []


async def test_first_load_claims_nothing(shop, db):
    first = await data_guard.latest(db, shop.id)
    assert first.changes == [] and not first.state["compared"]
    assert data_guard.as_investigation_check(first, "revenue") is None


async def test_renamed_column_is_named(load, shop, db):
    changes = await reload(load, shop, db, shop_frame().rename({"revenue": "net_sales"}))
    gone = next(c for c in changes if c["kind"] == "column_gone")
    assert gone["renamed_to"] == "net_sales" and gone["severity"] == "critical"
    assert any(c["kind"] == "definition_broken" for c in changes)


async def test_missing_rows(load, shop, db):
    changes = await reload(load, shop, db, shop_frame().sample(fraction=0.4, seed=1))
    assert changes[0]["kind"] == "rows_dropped" and changes[0]["severity"] == "critical"
    assert "60%" in changes[0]["text"]


async def test_blanks_jump(load, shop, db):
    df = shop_frame().with_row_index("i").with_columns(
        pl.when(pl.col("i") % 2 == 0).then(None).otherwise(pl.col("region")).alias("region")
    ).drop("i")
    changes = await reload(load, shop, db, df)
    assert [c["column"] for c in changes if c["kind"] == "blanks"] == ["region"]


async def test_misspelt_label(load, shop, db):
    df = shop_frame().with_row_index("i").with_columns(
        pl.when((pl.col("i") < 40) & (pl.col("product") == "Gadget Pro")).then(pl.lit("Gadgt Pro"))
        .otherwise(pl.col("product")).alias("product")
    ).drop("i")
    changes = await reload(load, shop, db, df)
    assert 'misspelling of "Gadget Pro"' in next(c for c in changes if c["kind"] == "label_typo")["text"]


async def test_restated_history(load, shop, db):
    """An old week changes after it was reported."""
    import datetime

    old_week = pl.col("order_date").is_between(datetime.date(2026, 3, 2), datetime.date(2026, 3, 8))
    df = shop_frame().with_columns(
        pl.when(old_week).then(pl.col("revenue") * 0.8).otherwise(pl.col("revenue")).alias("revenue")
    )
    changes = await reload(load, shop, db, df)
    assert [c["kind"] for c in changes] == ["restated"]
    assert changes[0]["metric"] == "revenue" and len(changes[0]["periods"]) == 1
    assert changes[0]["periods"][0]["change_pct"] == pytest.approx(-20)
    insight = await db.scalar(select(Insight).where(Insight.kind == "data_change"))
    assert "at the last load" in insight.narrative


async def test_late_orders_for_the_newest_week_are_normal(load, shop, db):
    """A few more orders for last week is not history being rewritten."""
    df = shop_frame()
    late = df.filter(pl.col("order_date") >= df["order_date"].max() - pl.duration(days=3)).head(6)
    assert await reload(load, shop, db, pl.concat([df, late])) == []


async def test_verified_answer_that_stops_working(load, shop, db):
    db.add(Query(
        dataset_id=shop.id, user_id=shop.user_id, type="ai", input_text="Sales in the West?",
        generated_sql="SELECT SUM(revenue) FROM data WHERE region = 'West' HAVING COUNT(*) > 0",
        result_data={"columns": ["x"], "rows": [[1]]}, verified_at=shop.last_refreshed,
    ))
    await db.commit()
    changes = await reload(load, shop, db, shop_frame().filter(pl.col("region") != "West"))
    assert any(c["kind"] == "answer_broken" and "now finds nothing" in c["text"] for c in changes)
    assert any(c["kind"] == "label_gone" and "West" in c["text"] for c in changes)


async def test_investigation_doubts_restated_data(load, shop, db):
    df = shop_frame().sample(fraction=0.6, seed=3)
    await reload(load, shop, db, df)
    row = Investigation(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id,
                        title="t", status="running", params={}, steps=[])
    db.add(row)
    await db.commit()
    await investigations.run_investigation(db, row)
    check = next(c for c in row.result["checks"] if c["id"] == "guard")
    assert check["status"] == "warn" and row.result["verdict"] != "solid"


async def test_only_recent_snapshots_are_kept(load, shop, db, monkeypatch):
    monkeypatch.setattr(data_guard, "KEEP", 2)
    for _ in range(3):
        await load(shop_frame(), into=shop)
    assert len(await data_guard.history(db, shop.id)) <= 3


async def test_private_values_are_not_in_a_snapshot(load, db):
    df = shop_frame().with_columns(pl.lit("ada@mail.test").alias("customer_email"))
    ds = await load(df)
    assert "ada@mail.test" not in str((await data_guard.latest(db, ds.id)).state)


async def test_a_retest_never_reads_stored_results(load, shop, db, test_engine):
    """A stored answer can hold a thousand rows. Whether it had any is on its receipt."""
    for name, rows in (("Had rows?", 3), ("Was empty?", 0)):
        db.add(Query(
            dataset_id=shop.id, user_id=shop.user_id, type="ai", input_text=name,
            generated_sql="SELECT * FROM data WHERE region = 'West'", evidence={"rows_returned": rows},
            result_data={"columns": ["x"], "rows": [[1]] * rows}, verified_at=shop.last_refreshed,
        ))
    await db.commit()
    asked = []

    def note(conn, cursor, statement, *rest):
        asked.append(statement)

    event.listen(test_engine.sync_engine, "before_cursor_execute", note)
    changes = await reload(load, shop, db, shop_frame().filter(pl.col("region") != "West"))
    event.remove(test_engine.sync_engine, "before_cursor_execute", note)
    broken = [c["text"] for c in changes if c["kind"] == "answer_broken"]
    assert broken == ['The verified answer to "Had rows?" now finds nothing.']
    assert not any("result_data" in statement for statement in asked)


async def test_recent_loads_and_the_last_one(load, shop, db):
    await load(shop_frame().drop("product"), into=shop)
    newest, first = await data_guard.history(db, shop.id)
    assert (newest.compared, first.compared) == (True, False) and newest.changes and not first.changes
    last = (await data_guard.at_last_load(db, [shop.id]))[shop.id]
    assert last["newest_date"] == shop_frame()["order_date"].max().isoformat()
    assert last["changed"]["text"] == newest.changes[0]["text"] and last["changed"]["more"] == len(newest.changes) - 1
