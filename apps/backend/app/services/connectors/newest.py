"""Which rows to keep when a table is larger than we load: the newest ones."""
from __future__ import annotations

from app.services.profile import _TIME_ORDER

_DATE_TYPES = ("date", "timestamp", "datetime")


def newest_column(columns: list[tuple[str, str]]) -> str | None:
    """The date column that best says when a record happened, from (name, type) pairs."""
    dates = [n for n, kind in columns if kind.lower().startswith(_DATE_TYPES)]
    if not dates:
        return None
    return min(dates, key=lambda n: next(
        (i for i, t in enumerate(_TIME_ORDER) if t in n.lower()), len(_TIME_ORDER)
    ))
