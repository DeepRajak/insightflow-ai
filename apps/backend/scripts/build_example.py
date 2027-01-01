"""Write the investigations that anyone can read without an account.

    python scripts/build_example.py            # /example, a made-up shop
    python scripts/build_example.py chicago    # /example/chicago, downloads public data

The days are fixed. The engine is the real one: every query in the files was run, and no AI is
involved, so the pages say the same thing every time.
"""
from __future__ import annotations

import asyncio
import io
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import run_local  # noqa: E402  sets the environment so no cloud service is touched

# isort: split

import httpx  # noqa: E402
import polars as pl  # noqa: E402
from measure_accuracy import TODAY  # noqa: E402

from app.services import planted, sample_data  # noqa: E402

LIB = run_local.BACKEND.parent / "frontend" / "lib"

# Rides a day at each station of the Chicago "L", from the city's open data.
RIDES = "https://data.cityofchicago.org/resource/5neh-572f.csv"
STOPS = "https://data.cityofchicago.org/resource/8pix-ypme.csv"
SINCE, UNTIL = date(2012, 1, 1), date(2013, 5, 26)
DAY_TYPES = {"W": "Weekday", "A": "Saturday", "U": "Sunday or holiday"}
LINES = {"red": "Red", "blue": "Blue", "g": "Green", "brn": "Brown", "p": "Purple", "pexp": "Purple", "y": "Yellow",
         "pnk": "Pink", "o": "Orange"}


def chicago() -> pl.DataFrame:
    def get(url: str, **params: object) -> pl.DataFrame:
        reply = httpx.get(url, params={f"${k}": v for k, v in params.items()}, timeout=120)
        reply.raise_for_status()
        return pl.read_csv(io.BytesIO(reply.content), infer_schema_length=10_000)

    rides = get(RIDES, where=f"date between '{SINCE}' and '{UNTIL}'", order="date,station_id", limit=200_000)
    lines: dict[int, set[str]] = {}
    for stop in get(STOPS, limit=2000).iter_rows(named=True):
        lines.setdefault(stop["map_id"], set()).update(n for k, n in LINES.items() if str(stop.get(k)).lower() == "true")
    # A station on two lines has one figure for both, so it cannot be put under either.
    line = {s: f"{next(iter(on))} only" if len(on) == 1 else "Several lines" for s, on in lines.items()}
    return rides.select(
        pl.col("date").str.slice(0, 10).str.to_date(),
        pl.col("stationname").alias("station"),
        pl.col("station_id").replace_strict(line, default="Not listed today", return_dtype=pl.Utf8).alias("line"),
        pl.col("daytype").replace_strict(DAY_TYPES, return_dtype=pl.Utf8).alias("day_type"),
        pl.col("rides").cast(pl.Int64),
    )


def save(name: str, dataset: str, result: dict[str, object], day: date) -> None:
    page = {
        "title": result["story"]["headline"], "dataset_name": dataset, "result": result,  # type: ignore[index]
        "completed_at": datetime(day.year, day.month, day.day, 8, 0, tzinfo=UTC).isoformat(), "include_receipts": True,
    }
    path = LIB / name
    path.write_text(json.dumps(page, default=str, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(f"{page['title']}\n{path.stat().st_size / 1024:.0f} KB")


async def build(which: str) -> None:
    if which == "chicago":
        rides = chicago()
        print(f"{len(rides):,} rows, {rides['station'].n_unique()} stations")
        save("chicago-investigation.json", "Chicago 'L' rides by station and day", await planted.look_into(rides, shop=False), UNTIL)
    else:
        save("example-investigation.json", sample_data.NAME, await planted.investigate(TODAY, sample_data.PLANTED, seed=20), TODAY)


if __name__ == "__main__":
    asyncio.run(build(sys.argv[1] if len(sys.argv) > 1 else "shop"))
