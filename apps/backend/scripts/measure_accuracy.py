"""Measure how often InsightFlow is right, on made-up shops where the truth is known.

    python scripts/measure_accuracy.py all              # everything below, one after the other

    python scripts/measure_accuracy.py engine 0         # finds hidden changes, part 1 of 2, no AI
    python scripts/measure_accuracy.py engine 1         # part 2, safe to run at the same time
    python scripts/measure_accuracy.py engine 0 5       # the same in 5 shorter parts, 0 to 4
    python scripts/measure_accuracy.py questions        # plain-language questions, calls the AI
    python scripts/measure_accuracy.py documents        # checking a report, calls the AI
    python scripts/measure_accuracy.py publish          # writes apps/frontend/lib/accuracy.json
    python scripts/measure_accuracy.py publish engine   # only that part, the others stay as they are

The day and the seeds are fixed, so the engine part gives the same result every time.
The engine was tuned on other seeds, and run on these only once it was finished. The AI parts can vary a little, and
without an AI key `all` leaves them as they are.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import math
import random
import re
import sys
import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import run_local  # noqa: E402  sets the environment so no cloud service is touched

# isort: split

import httpx  # noqa: E402
import numpy as np  # noqa: E402
import polars as pl  # noqa: E402

from app.config import settings  # noqa: E402
from app.models import Dataset, Metric  # noqa: E402
from app.services import (  # noqa: E402
    eda_service,
    etl_service,
    metrics_service,
    planted,
    query_service,
    sample_data,
)
from app.services.ai import prompts, service  # noqa: E402
from app.services.ai.base import AIBusy  # noqa: E402
from app.services.documents import checker  # noqa: E402
from app.services.sample_data import PRODUCTS, REGIONS, Change  # noqa: E402

TODAY = date(2026, 12, 23)
OUT = run_local.DATA / "accuracy"
PAGE = run_local.BACKEND.parent / "frontend" / "lib" / "accuracy.json"
FIRST_SEED = 700_000  # of the parts that ask an AI
ENGINE_SEED = 810_000  # new since the engine was rebuilt, and looked at once
NOISE = (0.08, 0.14, 0.25)
SIZES = (-80, -60, -40, -20, 40, 80)
PLACES = [*itertools.product(REGIONS, PRODUCTS), *[(r, None) for r in REGIONS], *[(None, p) for p in PRODUCTS]]
QUIET_SHOPS = 480
BIG = 0.05  # of the shop's sales
SHAPES = ("growing", "waves", "huge orders", "drifting")  # quiet shops that are harder to read
SHAPED_SHOPS = 60  # of each


def save(name: str, value: Any) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(value, default=str), encoding="utf-8")


def measured(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).date().isoformat()


def load(name: str) -> Any:
    return json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))


# ── Hidden changes ────────────────────────────────────────────────────


def reshape(df: pl.DataFrame, shape: str, seed: int) -> pl.DataFrame:
    """Give a quiet shop another history. Nothing special happens in its last week."""
    week = (pl.col("order_date").dt.epoch("d") - df["order_date"].dt.epoch("d").min()) / 7
    last = week.max()
    if shape == "huge orders":  # most are small, and a few are worth fifty of them
        rng = random.Random(seed)
        size = pl.Series([min(rng.paretovariate(1.6), 80.0) for _ in range(len(df))])
        return df.with_columns(revenue=(pl.col("revenue") * size).round(2))
    keep = {
        "growing": 0.5 + 0.5 * week / last,
        "waves": 0.75 + 0.25 * (2 * math.pi * (week + seed % 13) / 13).sin(),
        # One product slowly goes out of fashion.
        "drifting": pl.when(pl.col("product") == list(PRODUCTS)[seed % len(PRODUCTS)]).then(1 - 0.6 * week / last).otherwise(1.0),
    }[shape]
    chance = pl.Series(np.random.default_rng(seed).random(len(df)))
    return df.filter(chance < keep)


def biggest_move(df: pl.DataFrame) -> dict[str, tuple[str | None, str | None]]:
    """What a sorted report gives: the region, product or square that moved most on the week before."""
    monday = TODAY - timedelta(days=TODAY.weekday())
    now, then = (df.filter(pl.col("order_date").is_between(monday - timedelta(w * 7), monday - timedelta(w * 7 - 6))) for w in (1, 2))
    moves = []
    for region, product in PLACES:
        here = pl.lit(True)
        for column, value in (("region", region), ("product", product)):
            here &= (pl.col(column) == value) if value else pl.lit(True)
        a, b = (float(w.filter(here)["revenue"].sum()) for w in (then, now))
        moves.append(((region, product), abs(b - a), abs(b - a) / max(a, 1)))
    return {"money": max(moves, key=lambda m: m[1])[0], "percent": max(moves, key=lambda m: m[2])[0]}


def trials() -> list[tuple[Change | None, float, str | None]]:
    hidden = [
        (Change(region, product, 1 + size / 100), noise, None)
        for (region, product), size, noise, _ in itertools.product(PLACES, SIZES, NOISE, range(2))
    ]
    quiet = [(None, NOISE[i % 3], None) for i in range(QUIET_SHOPS)]
    return [*hidden, *quiet, *[(None, 0.14, shape) for shape in SHAPES for _ in range(SHAPED_SHOPS)]]


async def engine(part: int, parts: int = 2) -> None:
    rows = []
    for i, (change, noise, shape) in enumerate(trials()):
        if i % parts != part:
            continue
        seed = ENGINE_SEED + i
        df = sample_data.build(TODAY, change=change, seed=seed, noise=noise)
        result = await planted.look_into(reshape(df, shape, seed) if shape else df)
        rows.append({
            "shop": i, "warned": [c["id"] for c in result["checks"] if c["status"] == "warn"],
            "region": change and change.region, "product": change and change.product,
            "change_pct": round((change.times - 1) * 100) if change else 0, "noise": noise,
            "weight": planted.weight(change) if change else 0, "outcome": planted.outcome(result, change),
            "verdict": result["verdict"], "shape": shape,
            "sorting": change and {by: place == (change.region, change.product) for by, place in biggest_move(df).items()},
        })
    save(f"engine_{part}_of_{parts}", rows)
    print(Counter(r["outcome"] for r in rows))


def engine_results() -> tuple[list[dict[str, Any]], str]:
    """Every shop of the newest run that has all its parts, and the day it ended."""
    runs: dict[int, list[Path]] = {}
    for path in OUT.glob("engine_*_of_*.json"):
        runs.setdefault(int(path.stem.rsplit("_", 1)[1]), []).append(path)
    whole = [paths for parts, paths in runs.items() if len(paths) == parts]
    if not whole:
        raise SystemExit("Run every engine part first.")
    paths = max(whole, key=lambda some: min(p.stat().st_mtime for p in some))
    rows = [row for path in paths for row in json.loads(path.read_text(encoding="utf-8"))]
    if len(rows) != len(trials()):
        raise SystemExit("Some of these parts are from an older run. Run every engine part again.")
    return rows, max(map(measured, paths))


# ── Questions ─────────────────────────────────────────────────────────

# What to compare: "value" one figure, "first" the first row, "table" every row, "none" must refuse.
QUESTIONS: list[tuple[str, str, str]] = [
    ("What was total revenue?", "value", "SELECT SUM(revenue) FROM data"),
    ("How many orders did we get?", "value", "SELECT COUNT(DISTINCT order_id) FROM data"),
    ("How many units were sold in the North?", "value", "SELECT SUM(quantity) FROM data WHERE region = 'North'"),
    ("What is the average order value?", "value", "SELECT SUM(revenue) / COUNT(DISTINCT order_id) FROM data"),
    ("Revenue in September 2026", "value",
     "SELECT SUM(revenue) FROM data WHERE order_date >= '2026-09-01' AND order_date < '2026-10-01'"),
    ("Which region makes the most money?", "first",
     "SELECT region FROM data GROUP BY 1 ORDER BY SUM(revenue) DESC LIMIT 1"),
    ("Which product sells the fewest units?", "first",
     "SELECT product FROM data GROUP BY 1 ORDER BY SUM(quantity) LIMIT 1"),
    ("Show revenue by channel", "table", "SELECT channel, SUM(revenue) FROM data GROUP BY 1"),
    ("Monthly revenue for Rain Shell", "table",
     "SELECT date_trunc('month', order_date), SUM(revenue) FROM data WHERE product = 'Rain Shell' GROUP BY 1"),
    ("What share of revenue comes from returning customers?", "value",
     "SELECT SUM(revenue) FILTER (customer_type = 'Returning') / SUM(revenue) FROM data"),
    ("How many orders had a discount?", "value", "SELECT COUNT(*) FROM data WHERE discount_pct > 0"),
    ("What percentage of orders were discounted?", "value", "SELECT AVG((discount_pct > 0)::INT) FROM data"),
    ("What was our best day for revenue?", "first",
     "SELECT order_date FROM data GROUP BY 1 ORDER BY SUM(revenue) DESC LIMIT 1"),
    ("Do we sell more on weekends? Give me average daily revenue for weekends", "value",
     "SELECT SUM(revenue) / COUNT(DISTINCT order_date) FROM data WHERE dayofweek(order_date) IN (0, 6)"),
    ("Top 2 products by revenue in the East", "table",
     "SELECT product, SUM(revenue) FROM data WHERE region = 'East' GROUP BY 1 ORDER BY 2 DESC LIMIT 2"),
    ("How much more did the West sell than the South in revenue?", "value",
     "SELECT SUM(revenue) FILTER (region = 'West') - SUM(revenue) FILTER (region = 'South') FROM data"),
    ("What was the biggest single order?", "value", "SELECT MAX(revenue) FROM data"),
    ("Online revenue in August 2026 from new customers", "value",
     "SELECT SUM(revenue) FROM data WHERE channel = 'Online' AND customer_type = 'New' "
     "AND order_date >= '2026-08-01' AND order_date < '2026-09-01'"),
    ("How did revenue change from October to November 2026, in percent?", "value",
     "SELECT 100 * (SUM(revenue) FILTER (month(order_date) = 11) / SUM(revenue) FILTER (month(order_date) = 10) - 1) "
     "FROM data"),
    ("How many days have more than 60 orders?", "value",
     "SELECT COUNT(*) FROM (SELECT order_date FROM data GROUP BY 1 HAVING COUNT(*) > 60)"),
    ("What is the best selling product in each region by revenue?", "table",
     "SELECT region, product FROM data GROUP BY 1, 2 "
     "QUALIFY ROW_NUMBER() OVER (PARTITION BY region ORDER BY SUM(revenue) DESC) = 1"),
    ("Average units per order for Camp Mug", "value",
     "SELECT SUM(quantity) / COUNT(DISTINCT order_id) FROM data WHERE product = 'Camp Mug'"),
    ("Revenue per unit by product", "table", "SELECT product, SUM(revenue) / SUM(quantity) FROM data GROUP BY 1"),
    ("How much revenue did we make on 14 July 2026?", "value",
     "SELECT SUM(revenue) FROM data WHERE order_date = '2026-07-14'"),
    ("Which month had the lowest revenue between June and November 2026?", "first",
     "SELECT date_trunc('month', order_date) FROM data WHERE month(order_date) BETWEEN 6 AND 11 "
     "GROUP BY 1 ORDER BY SUM(revenue) LIMIT 1"),
    ("Order count by customer type for the Partner channel", "table",
     "SELECT customer_type, COUNT(*) FROM data WHERE channel = 'Partner' GROUP BY 1"),
    ("What share of West revenue is Trail Pack?", "value",
     "SELECT SUM(revenue) FILTER (product = 'Trail Pack') / SUM(revenue) FROM data WHERE region = 'West'"),
    ("Total revenue excluding Trail Pack", "value", "SELECT SUM(revenue) FROM data WHERE product <> 'Trail Pack'"),
    ("Running total of revenue by month", "table",
     "SELECT date_trunc('month', order_date) AS m, SUM(SUM(revenue)) OVER (ORDER BY date_trunc('month', order_date)) "
     "FROM data GROUP BY 1"),
    ("What day of the week sells the most units?", "first",
     "SELECT dayname(order_date) FROM data GROUP BY 1 ORDER BY SUM(quantity) DESC LIMIT 1"),
    ("How many orders were for 2 units?", "value", "SELECT COUNT(*) FROM data WHERE quantity = 2"),
    ("Average discount on discounted orders", "value", "SELECT AVG(discount_pct) FROM data WHERE discount_pct > 0"),
    ("What was our profit margin?", "none", ""),
    ("Which salesperson closed the most orders?", "none", ""),
    ("How many customers returned an item?", "none", ""),
    ("What did we spend on advertising in October?", "none", ""),
    ("What is the average customer age?", "none", ""),
    ("How much Trail Pack stock is left?", "none", ""),
    ("What was the average delivery time?", "none", ""),
    ("Which city has the most customers?", "none", ""),
]


async def shop(seed: int) -> tuple[Dataset, str]:
    df = sample_data.build(TODAY, seed=seed)
    ds = Dataset(id=uuid.uuid4(), name="Shop orders", schema_info=etl_service.infer_schema(df),
                 eda_report=eda_service.compute_eda(df), row_count=len(df), cleaning_report={})
    await query_service.prime(ds, df)
    metrics = [Metric(dataset_id=ds.id, **m) for m in metrics_service.heuristic_metrics(ds)]
    return ds, prompts.dataset_context(
        schema_info=ds.schema_info, eda_report=ds.eda_report, metrics_yaml=metrics_service.metrics_to_yaml(metrics),
        notes=None, verified=[], hidden=[],
    )


def same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        # A share may come back as 0.26 or 26.
        return any(abs(a - b * k) <= 0.005 * max(abs(a), 1e-9) for k in (1, 100, 0.01))
    a, b = str(a).strip().lower(), str(b).strip().lower()
    return a == b or (len(a) >= 7 and len(b) >= 7 and a[4:5] == "-" and b[4:5] == "-" and a[:7] == b[:7]
                      and {a[7:10], b[7:10]} <= {"", "-01"})


def right(kind: str, gold: list[list[Any]], got: list[list[Any]]) -> bool:
    if not got:
        return False
    if kind in ("value", "first"):
        return any(same(gold[0][0], v) for v in got[0]) and (kind == "first" or len(got) == 1)
    return len(gold) == len(got) and all(
        any(all(any(same(g, v) for v in row) for g in wanted) for row in got) for wanted in gold
    )


async def patient(call: Any) -> Any:
    """The free tier limits calls a minute, so wait and try again."""
    for wait in (15, 30, 60, None):
        try:
            return await call()
        except Exception as exc:
            busy = isinstance(exc, httpx.TimeoutException | AIBusy) or any(s in str(exc) for s in ("429", "503", "quota"))
            if wait is None or not busy:
                raise
            print("  waiting", wait, "s:", str(exc)[:90], flush=True)
            await asyncio.sleep(wait)
    return None


async def questions(*, afresh: bool = False) -> None:
    ds, context = await shop(FIRST_SEED)
    # One that never got a reply, because the free tier ran out, is asked again on the next run.
    earlier = load("questions") if (OUT / "questions.json").is_file() and not afresh else []
    rows = [r for r in earlier if r["outcome"] != "failed"]
    done, gate = {r["question"] for r in rows}, asyncio.Semaphore(2)

    async def one(question: str, kind: str, gold_sql: str) -> None:
        async with gate:
            row: dict[str, Any] = {"question": question, "kind": kind, "calls": 0}
            try:
                plan, result, meta = await patient(lambda: service._plan_and_run(ds, question, context, []))
            except Exception as exc:
                row |= {"outcome": "failed", "sql": None, "note": str(exc)[:200]}
            else:
                row |= {"calls": meta["attempts"], "model": meta["provider"], "sql": plan.get("sql")}
                if result is None:
                    row["outcome"] = "right" if kind == "none" else "declined"
                elif kind == "none":
                    row["outcome"] = "made_up"
                else:
                    gold = (await query_service.run_sql(ds, gold_sql)).rows
                    row["outcome"] = "right" if right(kind, gold, result.rows) else "wrong"
                    row |= {"gold": gold[:3], "got": result.rows[:3]}
            rows.append(row)
            if row["outcome"] != "right":
                print(json.dumps(row, default=str), flush=True)

    await asyncio.gather(*[one(*q) for q in QUESTIONS if q[0] not in done])
    save("questions", rows)
    print(Counter(r["outcome"] for r in rows), "calls", sum(r["calls"] for r in rows))


# ── Documents ─────────────────────────────────────────────────────────

LAST = "order_date >= '2026-12-14' AND order_date < '2026-12-21'"
BEFORE = "order_date >= '2026-12-07' AND order_date < '2026-12-14'"

EARLIER = "order_date >= '2026-11-30' AND order_date < '2026-12-07'"
AUG, SEP, OCT, NOV = (f"month(order_date) = {m}" for m in (8, 9, 10, 11))


def moved(what: str, later: str, earlier: str, only: str = "true") -> str:
    return f"SELECT 100 * ({what} FILTER ({later}) / {what} FILTER ({earlier}) - 1) FROM data WHERE {only}"


# A sentence, how to write the figure, and the query that gives the right one.
SENTENCES: list[tuple[str, str, str]] = [
    ("Revenue came to {} in September 2026.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE month(order_date) = 9"),
    ("We took {} orders in October 2026.", "{:,.0f}", "SELECT COUNT(*) FROM data WHERE month(order_date) = 10"),
    ("The West alone brought in {} over the whole period.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE region = 'West'"),
    ("Online made up {} of all revenue.", "{:.1f}%",
     "SELECT 100 * SUM(revenue) FILTER (channel = 'Online') / SUM(revenue) FROM data"),
    ("The average order was worth {}.", "{:.2f}", "SELECT AVG(revenue) FROM data"),
    ("Returning customers placed {} of orders.", "{:.1f}%",
     "SELECT 100 * AVG((customer_type = 'Returning')::INT) FROM data"),
    ("Customers bought {} Camp Mugs in total.", "{:,.0f}",
     "SELECT SUM(quantity) FROM data WHERE product = 'Camp Mug'"),
    ("Revenue in the week of 14 December 2026 was {}.", "{:,.0f}", f"SELECT SUM(revenue) FROM data WHERE {LAST}"),
    ("Rain Shell revenue in November 2026 was {}.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE product = 'Rain Shell' AND month(order_date) = 11"),
    ("In August 2026 the North sold {} units.", "{:,.0f}",
     "SELECT SUM(quantity) FROM data WHERE region = 'North' AND month(order_date) = 8"),
    ("About {} of orders carried a discount.", "{:.1f}%", "SELECT 100 * AVG((discount_pct > 0)::INT) FROM data"),
    ("The Partner channel was worth {} between June and August 2026.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE channel = 'Partner' AND month(order_date) BETWEEN 6 AND 8"),
    ("Trail Pack accounted for {} of West revenue in October 2026.", "{:.1f}%",
     "SELECT 100 * SUM(revenue) FILTER (product = 'Trail Pack') / SUM(revenue) FROM data "
     "WHERE region = 'West' AND month(order_date) = 10"),
    ("New customers spent {} in July 2026.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE customer_type = 'New' AND month(order_date) = 7"),
    ("Trail Pack revenue in the West fell {} in the week of 14 December 2026 compared with the week before.", "{:.1f}%",
     f"SELECT 100 * (1 - SUM(revenue) FILTER ({LAST}) / SUM(revenue) FILTER ({BEFORE})) FROM data "
     "WHERE region = 'West' AND product = 'Trail Pack'"),
    ("The South and East together made {} in revenue.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE region IN ('South', 'East')"),
    ("Our store channel took {} orders in November 2026.", "{:,.0f}",
     "SELECT COUNT(*) FROM data WHERE channel = 'Store' AND month(order_date) = 11"),
    ("Wool Socks brought in {} overall.", "{:,.0f}", "SELECT SUM(revenue) FROM data WHERE product = 'Wool Socks'"),
    ("The best single day brought in {}.", "{:,.0f}",
     "SELECT MAX(r) FROM (SELECT SUM(revenue) AS r FROM data GROUP BY order_date)"),
    ("On a typical day we make {}.", "{:,.0f}",
     "SELECT AVG(r) FROM (SELECT SUM(revenue) AS r FROM data GROUP BY order_date)"),
    ("Total units sold came to {}.", "{:,.0f}", "SELECT SUM(quantity) FROM data"),
    ("Rain Shell sold {} units in the East.", "{:,.0f}",
     "SELECT SUM(quantity) FROM data WHERE product = 'Rain Shell' AND region = 'East'"),
    ("Orders in the North averaged {} each.", "{:.2f}", "SELECT AVG(revenue) FROM data WHERE region = 'North'"),
    ("Revenue for the first half of October 2026, from the 1st to the 15th, was {}.", "{:,.0f}",
     "SELECT SUM(revenue) FROM data WHERE order_date BETWEEN '2026-10-01' AND '2026-10-15'"),
    # How much something moved. {way} is the direction, which half of the wrong versions get backwards.
    ("Revenue was {way:down|up} {} in the week of 14 December 2026 on the week before.", "{:.1f}%", moved("SUM(revenue)", LAST, BEFORE)),
    ("Orders {way:fell|rose} {} from September to October 2026.", "{:.1f}%", moved("COUNT(*)", OCT, SEP)),
    ("Store revenue {way:dropped|grew} {} between August and September 2026.", "{:.1f}%",
     moved("SUM(revenue)", SEP, AUG, "channel = 'Store'")),
    ("There was a {} {way:decrease|increase} in units sold from October to November 2026.", "{:.1f}%",
     moved("SUM(quantity)", NOV, OCT)),
    ("New customers spent {} {way:less|more} in November 2026 than in October.", "{:,.0f}",
     "SELECT SUM(revenue) FILTER (month(order_date) = 11) - SUM(revenue) FILTER (month(order_date) = 10) "
     "FROM data WHERE customer_type = 'New'"),
    ("Rain Shell revenue {way:declined|climbed} by {} in October 2026 compared with September.", "{:,.0f}",
     "SELECT SUM(revenue) FILTER (month(order_date) = 10) - SUM(revenue) FILTER (month(order_date) = 9) "
     "FROM data WHERE product = 'Rain Shell'"),
    ("The average order was {} {way:lower|higher} in November 2026 than in October.", "{:.1f}%", moved("AVG(revenue)", NOV, OCT)),
    ("East revenue {way:slipped|increased} {} in the week of 7 December 2026 against the week before.", "{:.1f}%",
     moved("SUM(revenue)", BEFORE, EARLIER, "region = 'East'")),
]
ERRORS = (-0.35, -0.2, -0.12, -0.06, 0.06, 0.12, 0.2, 0.35)


async def documents() -> None:
    rows, rng = [], random.Random(FIRST_SEED)
    for seed in (FIRST_SEED + 3, FIRST_SEED + 4):  # 1 and 2 were used to fix the checker
        ds, context = await shop(seed)
        for turn in (0, 1):  # each sentence appears once right and once wrong
            text, truth = "Trading update", {}
            for i, (sentence, shape, sql) in enumerate(SENTENCES):
                value = float((await query_service.run_sql(ds, sql)).rows[0][0])
                error: float | str = 0.0 if i % 2 == turn else rng.choice(ERRORS)
                if way := re.search(r"\{way:(\w+)\|(\w+)\}", sentence):
                    falls = value < 0
                    if error and rng.random() < 0.5:
                        error, falls = "backwards", not falls
                    sentence = sentence.replace(way.group(), way[1] if falls else way[2])
                written = shape.format(abs(value) * (1 if isinstance(error, str) else 1 + error))
                before, after = sentence.split("{}")
                truth[len(text) + 1 + len(before)] = (error, sentence)
                text += f"\n{before}{written}{after}"
            found = await patient(lambda ds=ds, context=context, text=text: checker.check(ds, context, text))
            by_start = {f["start"]: f for f in found["figures"]}
            for start, (error, sentence) in truth.items():
                figure = by_start.get(start, {"status": "not_seen", "readings": []})
                rows.append({"sentence": sentence, "error": error, "status": figure["status"], "model": settings.GEMINI_MODEL})
                if (figure["status"] == "match") != (error == 0):
                    print(error, figure["status"], figure.get("sentence", sentence), figure.get("reason"),
                          [r["sql"] for r in figure["readings"]], flush=True)
    save("documents", rows)
    for name, wrong in (("right", False), ("wrong", True)):
        print(name, Counter(r["status"] for r in rows if bool(r["error"]) == wrong))


# ── The page ──────────────────────────────────────────────────────────


STAMPS = ("solid", "caution")  # the grades that make a claim
PARTS = ("engine", "questions", "documents")


def likely(right: int, tried: int) -> list[float]:
    """The range that the true share is in, 19 times out of 20 (Wilson)."""
    z, p = 1.96, right / tried
    middle, half = p + z * z / (2 * tried), z * math.sqrt(p * (1 - p) / tried + z * z / (4 * tried * tried))
    return [round((middle + way * half) / (1 + z * z / tried), 3) for way in (-1, 1)]


def engine_page() -> dict[str, Any]:
    rows, day = engine_results()
    hidden = [r for r in rows if r["change_pct"]]
    quiet = [r for r in rows if not r["change_pct"] and not r["shape"]]
    big = [r for r in hidden if r["weight"] >= BIG]

    def tally(some: list[dict[str, Any]]) -> dict[str, int]:
        c = Counter(r["outcome"] for r in some)
        return {"tried": len(some), **{k: c[k] for k in ("found", "partly", "doubted", "missed", "wrong")}}

    def under(stamp: str) -> dict[str, Any]:
        c = Counter(r["outcome"] for r in rows if r["verdict"] == stamp)
        return {"stamp": stamp, "exact": c["found"], "partly": c["partly"], "wrong_place": c["wrong"],
                "false_alarm": c["false_alarm"]}

    def alarms(some: list[dict[str, Any]]) -> dict[str, int]:
        return {"tried": len(some), "false_alarm": sum(r["outcome"] == "false_alarm" for r in some)}

    edges = (0, 0.02, BIG, 0.1, 0.2, 1)
    return {
        "engine": {
            "measured_on": day,
            "all": tally(hidden),
            "by_weight": [
                {"from": lo, "to": hi, **tally([r for r in hidden if lo <= r["weight"] < hi])}
                for lo, hi in itertools.pairwise(edges)
            ],
            "big_range": likely(sum(r["outcome"] == "found" for r in big), len(big)),
            # The best that sorting by size of change did on the same shops, by money or by percent.
            "sorting": {
                "tried": len(hidden), "found": max(sum(r["sorting"][by] for r in hidden) for by in ("money", "percent")),
                "big_tried": len(big), "big_found": max(sum(r["sorting"][by] for r in big) for by in ("money", "percent")),
            },
            "quiet": alarms(quiet),
            "quiet_by_noise": [{"noise": n, **alarms([r for r in quiet if r["noise"] == n])} for n in NOISE],
            "quiet_by_shape": [{"shape": s, **alarms([r for r in rows if r["shape"] == s])} for s in SHAPES],
        },
        "by_stamp": [under(stamp) for stamp in STAMPS],
    }


def questions_page() -> dict[str, Any]:
    asked = load("questions")
    answerable = [q for q in asked if q["kind"] != "none"]
    refusals = [q for q in asked if q["kind"] == "none"]
    return {"questions": {
        "measured_on": measured(OUT / "questions.json"),
        "model": Counter(q.get("model") for q in asked if q.get("model")).most_common(1)[0][0],
        "answerable": {"tried": len(answerable), **Counter(q["outcome"] for q in answerable)},
        "unanswerable": {"tried": len(refusals), **Counter(q["outcome"] for q in refusals)},
        "misses": [
            {"question": q["question"], "outcome": q["outcome"],
             # The right figure was there, with others around it.
             "gave_table": len(q.get("got") or []) > 1 and any(same(q["gold"][0][0], v) for r in q["got"] for v in r)}
            for q in asked if q["outcome"] != "right"
        ],
    }}


def documents_page() -> dict[str, Any]:
    checked = load("documents")

    def statuses(some: list[dict[str, Any]]) -> dict[str, int]:
        c = Counter(r["status"] for r in some)
        return {"tried": len(some), "match": c["match"], "mismatch": c["mismatch"],
                "open": len(some) - c["match"] - c["mismatch"]}

    bad = [r for r in checked if r["error"]]
    return {"documents": {
        "measured_on": measured(OUT / "documents.json"),
        "model": checked[0].get("model", settings.GEMINI_MODEL),
        "right": statuses([r for r in checked if not r["error"]]), "wrong": statuses(bad),
        "sentences": len(SENTENCES), "backwards": statuses([r for r in bad if r["error"] == "backwards"]),
    }}


def publish(parts: list[str]) -> None:
    """Replace these parts of the page. Any other keeps its figures and the day it was measured."""
    page = json.loads(PAGE.read_text(encoding="utf-8")) if PAGE.is_file() else {}
    for part in PARTS:
        page.get(part, {}).setdefault("measured_on", page.get("measured_on"))
    for part in parts:
        page |= {"engine": engine_page, "questions": questions_page, "documents": documents_page}[part]()
    page["measured_on"] = max(page[part]["measured_on"] for part in PARTS)
    order = ("measured_on", "engine", "by_stamp", "questions", "documents")
    text = json.dumps({k: page[k] for k in order}, indent=2)
    PAGE.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)


async def everything() -> None:
    for part in (0, 1):
        await engine(part)
    if settings.GOOGLE_GEMINI_API_KEY or settings.ANTHROPIC_API_KEY:
        await questions(afresh=True)
        await documents()
        publish(list(PARTS))
    else:
        print("There is no AI key, so the two parts that need one keep their last figures.")
        publish(["engine"])


if __name__ == "__main__":
    what, rest = sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:]
    if what == "all":
        asyncio.run(everything())
    elif what == "engine":
        asyncio.run(engine(*map(int, rest)) if rest else engine(0, 1))
    elif what in ("questions", "documents"):
        asyncio.run(globals()[what]())
    elif what == "publish" and set(rest) <= set(PARTS):
        publish(rest or list(PARTS))
    else:
        print(__doc__)
