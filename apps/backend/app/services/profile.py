"""Work out what a table is about: its measures, dimensions and calendar.

Deterministic, so monitoring and investigations behave the same every time and
keep working when no AI provider is available.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

from app.services.cleaning_service import is_identifier_name

Grain = Literal["day", "week", "month"]

_RATE_WORDS = re.compile(
    r"(^|_)(price|rate|pct|percent|percentage|ratio|score|rating|age|avg|average|mean|median|"
    r"margin_pct|temperature|temp|latency|duration|discount|conversion|cpc|cpm|ctr|roas|height|weight|"
    r"lat|latitude|lon|lng|longitude|"
    # Levels: what there is on a day, and not what came in. Thirty daily balances do not add up to a month.
    r"mrr|arr|balance|stock|inventory|headcount|on_hand|followers|subscribers)($|_)"
)
_MONEY_WORDS = re.compile(
    r"(^|_)(revenue|sales|amount|price|cost|costs|profit|spend|spent|income|mrr|arr|gmv|fee|fees|"
    r"budget|salary|payment|paid|refund|refunds|balance|margin|total_price|subtotal|tax)($|_)"
)
_CURRENCY_COLUMN = re.compile(r"(^|_)(currency|ccy|currency_code)($|_)")
_CALENDAR_PART = re.compile(r"^(year|month|day|week|quarter|hour|weekday|day_of_week|fiscal_year)$")
_PRIMARY_ORDER = [
    "revenue", "net_revenue", "sales", "gmv", "mrr", "arr", "amount", "total_amount", "total",
    "profit", "income", "spend", "cost", "orders", "quantity", "units", "signups", "sessions", "visits",
]
_TIME_ORDER = ["order_date", "date", "created_at", "timestamp", "invoice_date", "transaction_date", "day"]

_SUM = re.compile(r'^SUM\(\s*"?([\w ]+?)"?\s*\)$', re.IGNORECASE)
_AVG = re.compile(r'^AVG\(\s*"?([\w ]+?)"?\s*\)$', re.IGNORECASE)
_DISTINCT = re.compile(r'^COUNT\(\s*DISTINCT\s+"?([\w ]+?)"?\s*\)$', re.IGNORECASE)
_COUNT = re.compile(r"^COUNT\(\s*(\*|1)\s*\)$", re.IGNORECASE)
_RATIO = re.compile(
    r"^(?:(?P<before>[\d.]+)\s*\*\s*)?(?P<num>(?:SUM|COUNT)\([^()]*\))\s*(?:\*\s*(?P<middle>[\d.]+)\s*)?/\s*"
    r"(?:NULLIF\(\s*)?(?P<den>(?:SUM|COUNT)\([^()]*\))(?:\s*,\s*0\s*\))?(?:\s*\*\s*(?P<after>[\d.]+))?$",
    re.IGNORECASE,
)


def quote(name: str) -> str:
    """Quote an identifier for DuckDB."""
    return '"' + name.replace('"', '""') + '"'


def lit(value: Any) -> str:
    """Render a value as a SQL literal, so evidence queries run as shown."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (date, datetime)):
        return f"DATE '{value:%Y-%m-%d}'"
    return "'" + str(value).replace("'", "''") + "'"


@dataclass(frozen=True)
class Measure:
    """A number worth tracking.

    kind "sum" adds up across segments. "ratio" is numerator over denominator
    (averages included). "distinct" can be split by segment but not added up.
    """

    key: str
    label: str
    kind: Literal["sum", "ratio", "distinct"]
    numerator: str
    denominator: str | None = None
    format: Literal["currency", "percent", "number"] = "number"
    column: str | None = None
    scale: float = 1.0  # applied to a finished ratio, such as 100 for a percentage

    @property
    def adds_up(self) -> bool:
        """One customer can buy in two regions, so distinct counts do not add up across segments."""
        return "DISTINCT" not in f"{self.numerator} {self.denominator or ''}".upper()

    def ratio(self, numerator: str, denominator: str) -> str:
        times = f"{self.scale:g} * " if self.scale != 1 else ""
        return f"{times}{numerator} / NULLIF({denominator}, 0)"

    @property
    def expression(self) -> str:
        return self.ratio(self.numerator, self.denominator) if self.denominator else self.numerator


@dataclass
class Profile:
    time_columns: list[str] = field(default_factory=list)
    measures: list[Measure] = field(default_factory=list)
    dimensions: list[str] = field(default_factory=list)
    currency: str = ""
    skipped: list[tuple[str, int]] = field(default_factory=list)  # columns with too many values to compare
    mixed: dict[str, str] = field(default_factory=dict)  # a column of amounts in several currencies, and which

    def mixed_currency(self, measure: Measure) -> str:
        """The currencies that were added together in this measure, in words. Empty when there is one."""
        if measure.column in self.mixed:
            return self.mixed[measure.column]
        return self.mixed.get("", "") if measure.format == "currency" else ""

    def measure(self, key: str | None) -> Measure | None:
        if not key:
            return self.measures[0] if self.measures else None
        wanted = key.strip().lower()
        for m in self.measures:
            if wanted in (m.key.lower(), m.label.lower()):
                return m
        return None

    def fmt(self, value: float | None, measure: Measure | None = None, *, signed: bool = False) -> str:
        return format_value(
            value, measure.format if measure else "number", self.currency, signed=signed
        )


def format_value(
    value: float | None, kind: str = "number", currency: str = "", *, signed: bool = False
) -> str:
    if value is None:
        return "no value"
    sign = "-" if value < 0 else ("+" if signed and value > 0 else "")
    v = abs(value)
    if kind == "percent":
        return f"{sign}{v:.1f}%"
    text = f"{v:,.0f}" if v >= 1000 or float(v).is_integer() else f"{v:,.2f}"
    return f"{sign}{currency if kind == 'currency' else ''}{text}"


def humanise(name: str) -> str:
    text = re.sub(r"_(pct|percent|percentage)$", " %", name).replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def measure_from_expression(name: str, expression: str, fmt: str | None = None) -> Measure | None:
    """Turn a semantic-layer measure into something we can decompose."""
    expr = expression.strip().rstrip(";").strip()
    kind = "currency" if fmt == "currency" else "percent" if fmt == "percent" else "number"
    label = humanise(name)
    if m := _SUM.match(expr):
        return Measure(name, label, "sum", f"SUM({quote(m[1])})", None, kind, m[1])  # type: ignore[arg-type]
    if m := _AVG.match(expr):
        q = quote(m[1])
        return Measure(name, label, "ratio", f"SUM({q})", f"COUNT({q})", kind, m[1])  # type: ignore[arg-type]
    if m := _DISTINCT.match(expr):
        return Measure(name, label, "distinct", f"COUNT(DISTINCT {quote(m[1])})", None, "number", m[1])
    if _COUNT.match(expr):
        return Measure(name, label, "sum", "COUNT(*)", None, "number", None)
    if m := _RATIO.match(expr):
        given = [float(m[k]) for k in ("before", "middle", "after") if m[k]]
        scale = math.prod(given)
        # A total over a total is a fraction. Shown as a percentage it needs the 100.
        if kind == "percent" and not given and m["num"][:3].upper() == m["den"][:3].upper():
            scale = 100.0
        return Measure(name, label, "ratio", m["num"], m["den"], kind, scale=scale)  # type: ignore[arg-type]
    return None


def mentions(text: str, columns: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(c)}\b", text, re.IGNORECASE) for c in columns)


def build_profile(dataset: Any, metrics: list[Any] | None = None) -> Profile:
    """Read the stored column statistics and semantic layer into a Profile."""
    eda = dataset.eda_report or {}
    columns: list[dict[str, Any]] = eda.get("columns") or (dataset.schema_info or {}).get("columns", [])
    # Findings are written up, sent out and shared, so private columns take no part in them.
    marks = getattr(dataset, "sensitive_columns", None) or {}
    hidden = [name for name, mark in marks.items() if mark.get("hidden")]
    known = {c["name"] for c in columns}
    columns = [c for c in columns if c["name"] not in hidden]
    row_count = eda.get("row_count") or dataset.row_count or 0
    currencies = (dataset.cleaning_report or {}).get("currency") or {}
    symbols = set(currencies.values())
    profile = Profile(currency=symbols.pop() if len(symbols) == 1 else "")

    for column, signs in ((dataset.cleaning_report or {}).get("mixed_currency") or {}).items():
        profile.mixed[column] = " and ".join(signs)

    times: list[tuple[int, float, str]] = []
    auto: list[Measure] = []
    dims: list[tuple[int, str]] = []
    for c in columns:
        name, kind = c["name"], c.get("type")
        unique = c.get("unique_count") or 0
        if kind == "datetime":
            if unique >= 2:
                rank = next((i for i, t in enumerate(_TIME_ORDER) if t in name), len(_TIME_ORDER))
                times.append((rank, c.get("null_pct") or 0.0, name))
        elif kind == "numeric" and not is_identifier_name(name) and not _CALENDAR_PART.match(name):
            fmt = "currency" if _MONEY_WORDS.search(name) else "number"
            q = quote(name)
            if _RATE_WORDS.search(name):
                auto.append(Measure(name, f"Average {humanise(name).lower()}", "ratio",
                                    f"SUM({q})", f"COUNT({q})", fmt, name))  # type: ignore[arg-type]
            else:
                auto.append(Measure(name, humanise(name), "sum", f"SUM({q})", None, fmt, name))  # type: ignore[arg-type]
        elif (
            kind in ("categorical", "boolean")
            and 2 <= unique <= max(50, min(200, row_count // 20))
            and unique < max(3, 0.8 * row_count)
        ):
            dims.append((unique, name))
            if unique > 1 and kind == "categorical" and _CURRENCY_COLUMN.search(name):
                profile.mixed[""] = f"{unique} currencies"
        elif kind == "categorical" and 50 < unique < 0.5 * row_count and not is_identifier_name(name):
            profile.skipped.append((name, unique))

    def rank(m: Measure) -> tuple[int, int]:
        order = next((i for i, w in enumerate(_PRIMARY_ORDER) if m.key == w), None)
        if order is None:
            order = next((i + 50 for i, w in enumerate(_PRIMARY_ORDER) if w in m.key.split("_")), 100)
        return (order, 0 if m.kind == "sum" else 1)

    chosen: dict[str, Measure] = {m.key: m for m in sorted(auto, key=rank)}

    def same(a: Measure, b: Measure) -> bool:
        return (a.kind, a.numerator, a.denominator, a.scale) == (b.kind, b.numerator, b.denominator, b.scale)

    for metric in metrics or []:
        if metric.kind != "measure":
            continue
        m = measure_from_expression(metric.name, metric.expression, metric.format)
        if not m:
            # The team defines this name in a way we cannot split. Saying nothing about it is
            # better than reporting the plain column under their label.
            chosen.pop(metric.name, None)
            continue
        if hidden and m.kind != "distinct" and mentions(metric.expression, hidden):
            continue  # a total or average of a private column. Counting its values is fine.
        if m.column and (m.column not in known or m.kind != "distinct" and is_identifier_name(m.column)):
            continue
        twin = next((c for c in chosen.values() if same(c, m)), None)
        if twin and (twin.key == m.key or m.key not in chosen):
            continue
        if twin:
            del chosen[twin.key]
        chosen[m.key] = m  # the team's definition wins over the one guessed from the column
    chosen.setdefault("row_count", Measure("row_count", "Number of records", "sum", "COUNT(*)"))

    # Averages nobody asked for, such as a mean discount, go after the totals.
    defined = {m.name for m in metrics or []}
    profile.measures = sorted(
        chosen.values(),
        key=lambda m: m.kind == "ratio" and m.key not in defined and rank(m)[0] == 100,
    )
    profile.time_columns = [t[2] for t in sorted(times)]
    profile.dimensions = [d[1] for d in sorted(dims)]
    return profile


# ── Calendar helpers ──────────────────────────────────────────────────


def period_start(d: date, grain: Grain) -> date:
    if grain == "week":
        return d - timedelta(days=d.weekday())
    if grain == "month":
        return d.replace(day=1)
    return d


def shift(d: date, grain: Grain, n: int) -> date:
    if grain == "day":
        return d + timedelta(days=n)
    if grain == "week":
        return d + timedelta(weeks=n)
    index = d.year * 12 + (d.month - 1) + n
    return date(index // 12, index % 12 + 1, 1)


def choose_grain(first: date, last: date, gap: float = 1) -> Grain:
    """Weeks for two years of daily data: they are all as long as each other, and months are not.

    `gap` is the usual number of days between two days with data.
    """
    span = (last - first).days
    if span >= (731 if gap <= 2 else 240):
        return "month"
    if span >= 42:
        return "week"
    return "day"


def period_label(start: date, grain: Grain) -> str:
    if grain == "month":
        return f"{start:%B %Y}"
    day = f"{start.day} {start:%b %Y}"
    return f"week of {day}" if grain == "week" else day
