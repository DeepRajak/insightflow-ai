"""A made-up shop with one planted change, so tests know the right answer.

Thirty full weeks from Monday 5 January 2026, plus two days of a 31st week.
In week 30 "Gadget Pro" almost stops selling in the West. Nothing else moves
by more than a little noise.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

import polars as pl

START = date(2026, 1, 5)
WEEKS = 30
LAST_WEEK = START + timedelta(weeks=WEEKS - 1)
REGIONS = ["West", "North", "South", "East"]
PRODUCTS = {"Gadget Pro": 90.0, "Widget": 25.0, "Cable": 8.0}


def shop_frame(*, planted: bool = True, extra_days: int = 2) -> pl.DataFrame:
    rng = random.Random(7)
    rows, n = [], 0
    for offset in range(WEEKS * 7 + extra_days):
        day = START + timedelta(days=offset)
        for region in REGIONS:
            for product, price in PRODUCTS.items():
                units = 10 + rng.randint(-1, 1)
                if planted and day >= LAST_WEEK and region == "West" and product == "Gadget Pro":
                    units = 1
                for _ in range(units):
                    n += 1
                    rows.append((f"O{n:06d}", day, region, product, 1, price))
    return pl.DataFrame(
        rows,
        schema=["order_id", "order_date", "region", "product", "quantity", "revenue"],
        orient="row",
    )
