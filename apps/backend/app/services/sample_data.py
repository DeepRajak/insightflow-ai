"""A made-up shop to explore before connecting real data.

The numbers are generated, not taken from any business. One change is planted in
the latest full week so there is something to find: Trail Pack nearly stops
selling in the West. The same seed gives the same shop on the same day.
"""
from __future__ import annotations

import io
import random
from dataclasses import dataclass
from datetime import date, timedelta

import polars as pl

NAME = "Sample outdoor shop"
FILE_NAME = "sample-shop.parquet"
_WEEKS = 32
REGIONS = {"West": 1.35, "North": 1.0, "South": 0.85, "East": 0.7}
PRODUCTS = {"Trail Pack": (129.0, 3.0), "Rain Shell": (89.0, 3.2), "Camp Mug": (18.0, 5.0), "Wool Socks": (14.0, 6.0)}
_CHANNELS = ["Online", "Online", "Online", "Store", "Store", "Partner"]


@dataclass(frozen=True)
class Change:
    """Something that happens in the latest full week. None means every region, or every product."""

    region: str | None = "West"
    product: str | None = "Trail Pack"
    times: float = 0.12  # orders are multiplied by this

    def touches(self, region: str, product: str) -> bool:
        return self.region in (None, region) and self.product in (None, product)


PLANTED = Change()


def is_sample(file_path: str | None) -> bool:
    """The stored file says so. It outlives a rename, and goes when someone uploads their own file instead."""
    return bool(file_path) and file_path.endswith(f"/{FILE_NAME}")


def parquet(today: date) -> bytes:
    """The shop as the file that is stored and loaded."""
    buffer = io.BytesIO()
    build(today).write_parquet(buffer)
    return buffer.getvalue()


def build(today: date, *, change: Change | None = PLANTED, seed: int = 20, noise: float = 0.14) -> pl.DataFrame:
    """`noise` is how far a day's orders wander from usual, 0.14 for up to 14% either way."""
    rng = random.Random(seed)
    this_monday = today - timedelta(days=today.weekday())
    start, changed = this_monday - timedelta(weeks=_WEEKS), this_monday - timedelta(weeks=1)
    rows: list[tuple[object, ...]] = []
    for offset in range((today - start).days):
        day = start + timedelta(days=offset)
        weekend = 1.25 if day.weekday() >= 5 else 1.0
        for region, size in REGIONS.items():
            for product, (price, usual) in PRODUCTS.items():
                orders = usual * size * weekend * rng.uniform(1 - noise, 1 + noise)
                if change and day >= changed and change.touches(region, product):
                    orders *= change.times
                for _ in range(int(orders + rng.random())):
                    quantity = rng.choice([1, 1, 1, 1, 2])
                    discount = rng.choice([0, 0, 0, 0, 10])
                    rows.append((
                        f"SO-{len(rows) + 10001}", day, region, rng.choice(_CHANNELS), product,
                        rng.choice(["New", "Returning", "Returning"]), quantity, discount,
                        round(price * quantity * (1 - discount / 100), 2),
                    ))
    return pl.DataFrame(rows, orient="row", schema=[
        "order_id", "order_date", "region", "channel", "product",
        "customer_type", "quantity", "discount_pct", "revenue",
    ])
